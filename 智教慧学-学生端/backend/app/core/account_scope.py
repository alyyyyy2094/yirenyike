"""请求级账号范围与 ORM 防线；公共教材只读，私人资源默认拒绝跨账号访问。

AM-10：应用级默认依赖。除显式公开路径（登录/注册、健康检查、指标、服务间
回调）外，所有路由先建立 actor 上下文，再由 ORM 过滤器和写入口拒绝跨账号
读写；新路由不再需要逐个挂 `dependencies=protected` 才受保护。
"""
import inspect
from contextvars import ContextVar

from fastapi import Depends, HTTPException, Request
from sqlalchemy import event, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, with_loader_criteria
from app.core.database import get_db
from app.core.deps import get_current_user, security_scheme_strict
from app.core.ownership import OwnedResource

actor_id: ContextVar[int | None] = ContextVar('account_actor', default=None)

# 只允许这些路径绕过学生 JWT；新增公开路径必须同时更新测试和文档。
PUBLIC_PATHS = frozenset({
    "/", "/health", "/ready", "/metrics", "/openapi.json",
    "/docs", "/docs/oauth2-redirect", "/redoc", "/favicon.ico",
})
PUBLIC_PREFIXES = (
    "/api/auth/register",       # 学生注册
    "/api/auth/login",          # 学生登录
    "/api/learning/assistant/mcp",  # 云委托 JWT，由 delegated_scope 自行校验
    "/api/internal/learning-memory/maintenance",  # 服务令牌运维入口
    "/api/internal/agentarts/workbench",  # AgentArts 正式任务桥；由 verify_service_token 校验
    "/api/agentarts/sessions",  # AgentArts 高代码会话；由 verify_service_token 校验
)


def is_public_path(path: str) -> bool:
    """公开路径必须显式登记；未登记的 API 路径默认按受保护处理。"""
    return path in PUBLIC_PATHS or any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES)


async def account_scope(request: Request, db: AsyncSession = Depends(get_db)):
    """建立当前请求的 actor 上下文；未登记公开的路由一律要求学生身份。"""
    if request.method == "OPTIONS" or is_public_path(request.url.path):
        yield
        return
    if actor_id.get() is not None:
        # 兼容既有的按路由依赖和测试内显式 actor；不重复认证。
        yield
        return

    override = request.app.dependency_overrides.get(get_current_user)
    override_generator = None
    if override is not None:
        # 测试常用 `def current_user(request)` 按请求头切换账号；无参 override 也兼容。
        try:
            parameters = inspect.signature(override).parameters.values()
            required = [
                item for item in parameters
                if item.default is inspect.Parameter.empty
                and item.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
        except (TypeError, ValueError):
            required = []
        overridden = override(request) if len(required) == 1 else override()
        if inspect.isasyncgen(overridden):
            override_generator = overridden
            try:
                user = await anext(overridden)
            except StopAsyncIteration:
                user = {}
        elif inspect.isawaitable(overridden):
            user = await overridden
        else:
            user = overridden
    else:
        credentials = await security_scheme_strict(request)
        user = await get_current_user(credentials=credentials, db=db)

    token = actor_id.set(user['id'])
    try:
        yield
    finally:
        if override_generator is not None:
            await override_generator.aclose()
        actor_id.reset(token)


def service_headers() -> dict[str, str]:
    from app.core.config import settings
    from app.core.observability import request_id_headers, trace_headers
    headers = {'X-Service-Token': settings.AI_SERVICE_TOKEN}
    if actor_id.get() is not None:
        headers['X-Student-ID'] = str(actor_id.get())
    headers.update(request_id_headers())
    headers.update(trace_headers())
    return headers


def visible(model, uid: int):
    return or_(model.owner_id == uid, model.is_public.is_(True))


_filter_cache: tuple[int, tuple, tuple] | None = None


def _account_filter_models():
    """按 mapper 数量缓存分类结果；模型全部导入后不再每次查询遍历全部 mapper。"""
    global _filter_cache
    from app.core.database import Base
    mappers = list(Base.registry.mappers)
    if _filter_cache is not None and _filter_cache[0] == len(mappers):
        return _filter_cache[1], _filter_cache[2]
    owned, student = [], []
    for mapper in mappers:
        model = mapper.class_
        if issubclass(model, OwnedResource):
            owned.append(model)
        elif hasattr(model, 'stu_id'):
            student.append(model)
    _filter_cache = (len(mappers), tuple(owned), tuple(student))
    return _filter_cache[1], _filter_cache[2]


def install_account_filters():
    """覆盖ORM读、聚合、别名及批量更新；无请求的离线迁移保持显式管理员语义。"""
    from app.models.exam import ExamPaper, ExamQuestion

    @event.listens_for(Session, 'do_orm_execute')
    def scope_query(state):
        uid = actor_id.get()
        if uid is None:
            return
        if state.is_select:
            owned_models, student_models = _account_filter_models()
            for model in owned_models:
                state.statement = state.statement.options(with_loader_criteria(model, visible(model, uid), include_aliases=True))
            for model in student_models:
                state.statement = state.statement.options(with_loader_criteria(model, model.stu_id == uid, include_aliases=True))
            paper_ids = select(ExamPaper.id).where(visible(ExamPaper, uid))
            state.statement = state.statement.options(with_loader_criteria(ExamQuestion, ExamQuestion.paper_id.in_(paper_ids), include_aliases=True))
        elif state.is_update or state.is_delete:
            model = state.bind_arguments.get('mapper')
            if model and issubclass(model.class_, OwnedResource):
                state.statement = state.statement.where(model.class_.owner_id == uid, model.class_.is_public.is_(False))
            elif model and hasattr(model.class_, 'stu_id'):
                state.statement = state.statement.where(model.class_.stu_id == uid)
            elif model and model.class_ is ExamQuestion:
                state.statement = state.statement.where(ExamQuestion.paper_id.in_(select(ExamPaper.id).where(ExamPaper.owner_id == uid, ExamPaper.is_public.is_(False))))

    @event.listens_for(Session, 'before_flush')
    def scope_writes(session, context, instances):
        uid = actor_id.get()
        if uid is None:
            return
        for obj in set(session.new) | set(session.dirty) | set(session.deleted):
            if isinstance(obj, ExamQuestion):
                owner = session.connection().execute(
                    select(ExamPaper.owner_id).where(ExamPaper.id == obj.paper_id)
                ).scalar_one_or_none()
                if owner != uid:
                    raise HTTPException(403, '不能改写其他账号的试卷题目')
        for obj in session.new:
            if isinstance(obj, OwnedResource):
                obj.owner_id, obj.is_public = uid, False
            elif hasattr(obj, 'stu_id') and obj.stu_id != uid:
                raise HTTPException(403, '不能写入其他账号的学习数据')
        for obj in set(session.dirty) | set(session.deleted):
            if hasattr(obj, 'stu_id') and obj.stu_id != uid:
                raise HTTPException(403, '不能修改其他账号的学习数据')
            if isinstance(obj, OwnedResource):
                from sqlalchemy import inspect
                key = inspect(obj).identity
                if not key:
                    continue
                table = obj.__table__
                row = session.connection().execute(select(table.c.owner_id, table.c.is_public).where(list(table.primary_key)[0] == key[0])).first()
                if not row or row.owner_id != uid or row.is_public or obj.owner_id != uid or obj.is_public:
                    raise HTTPException(403, '共享内容只读，或资源不属于当前账号')


async def require_graph(db, graph_id=None, graph_name=None, *, write=False):
    from app.models.kg_graph import KgGraph
    query = select(KgGraph)
    if graph_id is not None:
        query = query.where(KgGraph.id == graph_id)
    elif graph_name:
        query = query.where(KgGraph.graph_name == graph_name)
    else:
        query = query.where(KgGraph.status == 'completed').order_by(KgGraph.is_public, KgGraph.id)
    if write:
        query = query.where(KgGraph.owner_id == actor_id.get(), KgGraph.is_public.is_(False))
    row = (await db.scalars(query)).first()
    if row is None:
        raise HTTPException(404, '图谱不存在或当前账号无权访问；共享图谱只读')
    return row

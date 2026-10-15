"""请求级账号范围与ORM防线；公共教材只读，私人资源默认拒绝跨账号访问。"""
from contextvars import ContextVar

from fastapi import Depends, HTTPException
from sqlalchemy import event, or_, select
from sqlalchemy.orm import Session, with_loader_criteria
from app.core.deps import get_current_user
from app.core.ownership import OwnedResource

actor_id: ContextVar[int | None] = ContextVar('account_actor', default=None)


async def account_scope(user=Depends(get_current_user)):
    token = actor_id.set(user['id'])
    try:
        yield
    finally:
        actor_id.reset(token)


def service_headers() -> dict[str, str]:
    from app.core.config import settings
    headers = {'X-Service-Token': settings.AI_SERVICE_TOKEN}
    if actor_id.get() is not None:
        headers['X-Student-ID'] = str(actor_id.get())
    return headers


def visible(model, uid: int):
    return or_(model.owner_id == uid, model.is_public.is_(True))


def install_account_filters():
    """覆盖ORM读、聚合、别名及批量更新；无请求的离线迁移保持显式管理员语义。"""
    from app.core.database import Base
    from app.models.exam import ExamPaper, ExamQuestion
    from app.models.plan import LearningPlan, PlanItem

    @event.listens_for(Session, 'do_orm_execute')
    def scope_query(state):
        uid = actor_id.get()
        if uid is None:
            return
        if state.is_select:
            for mapper in Base.registry.mappers:
                model = mapper.class_
                if issubclass(model, OwnedResource):
                    state.statement = state.statement.options(with_loader_criteria(model, visible(model, uid), include_aliases=True))
                elif hasattr(model, 'stu_id'):
                    state.statement = state.statement.options(with_loader_criteria(model, model.stu_id == uid, include_aliases=True))
            paper_ids = select(ExamPaper.id).where(visible(ExamPaper, uid))
            state.statement = state.statement.options(with_loader_criteria(ExamQuestion, ExamQuestion.paper_id.in_(paper_ids), include_aliases=True))
            plan_ids = select(LearningPlan.id).where(LearningPlan.stu_id == uid)
            state.statement = state.statement.options(with_loader_criteria(PlanItem, PlanItem.plan_id.in_(plan_ids), include_aliases=True))
        elif state.is_update or state.is_delete:
            model = state.bind_arguments.get('mapper')
            if model and issubclass(model.class_, OwnedResource):
                state.statement = state.statement.where(model.class_.owner_id == uid, model.class_.is_public.is_(False))
            elif model and hasattr(model.class_, 'stu_id'):
                state.statement = state.statement.where(model.class_.stu_id == uid)
            elif model and model.class_ is ExamQuestion:
                state.statement = state.statement.where(ExamQuestion.paper_id.in_(select(ExamPaper.id).where(ExamPaper.owner_id == uid, ExamPaper.is_public.is_(False))))
            elif model and model.class_ is PlanItem:
                state.statement = state.statement.where(PlanItem.plan_id.in_(select(LearningPlan.id).where(LearningPlan.stu_id == uid)))

    @event.listens_for(Session, 'before_flush')
    def scope_writes(session, context, instances):
        uid = actor_id.get()
        if uid is None:
            return
        for obj in set(session.new) | set(session.dirty) | set(session.deleted):
            if isinstance(obj, (ExamQuestion, PlanItem)):
                parent = ExamPaper if isinstance(obj, ExamQuestion) else LearningPlan
                parent_id = obj.paper_id if isinstance(obj, ExamQuestion) else obj.plan_id
                column = parent.owner_id if parent is ExamPaper else parent.stu_id
                owner = session.connection().execute(select(column).where(parent.id == parent_id)).scalar_one_or_none()
                if owner != uid:
                    raise HTTPException(403, '不能改写其他账号的试卷题目或计划项')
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

"""知识图谱网关 — 代理转发到 ai/ 服务的 KG 模块

职责：
  1. POST /build          — 接收文件，创建 KgGraph 元数据，转发到 AI 引擎
  2. GET  /build/status    — 查询构建状态，完成时自动更新 PostgreSQL 统计
  3. GET  /build/result    — 获取构建结果
  4. GET  /graph/data      — 代理查询图数据
  5. GET  /graph/search    — 代理搜索节点
  6. POST /graph/node      — 创建节点
  7. PUT  /graph/node/{id} — 更新节点
  8. DELETE /graph/node/{id} — 删除节点
  9. POST /graph/edge      — 创建边
 10. PUT  /graph/edge      — 更新边
 11. DELETE /graph/edge    — 删除边
"""

import os
import tempfile

import httpx
import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select

from app.core.config import settings
from app.schemas.learning_gateway_out import DynamicJSON, GraphNodeStates, KgBuildQuality
from app.core.database import async_session, get_db
from app.core.deps import get_current_user
from app.core.upload import read_text_if_text, save_upload_to_temp
from app.models.source_document import SourceDocument
from app.services.kg_graph_service import KgGraphService
from app.services.mastery_service import MasteryService
from app.services.graph_snapshot import GraphUnavailable
from app.core.account_scope import require_graph
from app.core.unit_of_work import commit_or_flush
from app.services.account_access import remember_task, require_task

import logging

logger = logging.getLogger(__name__)

router = APIRouter()

KG_UPLOAD_DIR = os.path.join(tempfile.gettempdir(), "kg_uploads")
# 临时目录可能被系统清理，使用前确保存在（缺失时 mkstemp 直接抛 FileNotFoundError）
os.makedirs(KG_UPLOAD_DIR, exist_ok=True)

# KG 构建支持的输入类型（与 AI 引擎 kg_pipeline 的格式白名单保持一致）
KG_UPLOAD_ALLOWED_SUFFIXES = {".pdf", ".md", ".txt", ".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".webp"}
# 上传策略与 OCR、试卷入口共用配置。
KG_UPLOAD_MAX_BYTES = settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024


from app.services.ai_client import ai_headers as _ai_headers


async def _proxy(
    request: Request,
    method: str,
    path: str,
    extra_params: dict | None = None,
    exclude_params: set | None = None,
):
    """通用代理转发（exclude_params：仅 backend 本地消费、不透传给 ai 的参数）"""
    params = dict(request.query_params)
    graph_body = None
    if path.startswith('/kg/graph/'):
        requested_name = params.get('graph_name')
        if method in ('POST', 'PUT'):
            try:
                graph_body = await request.json()
            except ValueError:
                raise HTTPException(422, '图谱编辑请求必须是JSON对象')
            if not isinstance(graph_body, dict):
                raise HTTPException(422, '图谱编辑请求必须是JSON对象')
            requested_name = graph_body.get('graph_name') or requested_name
        async with async_session() as db:
            graph = await require_graph(db, graph_name=requested_name, write=method != 'GET')
            params['graph_name'] = graph.graph_name
            if graph_body is not None:
                graph_body['graph_name'] = graph.graph_name
    if exclude_params:
        for key in exclude_params:
            params.pop(key, None)
    if extra_params:
        params.update(extra_params)
    kwargs: dict = {"headers": _ai_headers(), "params": params, "timeout": 60.0}
    if method in ("POST", "PUT"):
        # 请求体原样透传（字节 + 原 Content-Type）：非法 JSON 交给上游报错，不静默丢内容；
        # 空请求体（如裸 POST 确认）则不带 body
        raw_body = await request.body()
        if raw_body:
            headers = dict(_ai_headers())
            content_type = request.headers.get("content-type")
            if content_type:
                headers["Content-Type"] = content_type
            kwargs["headers"] = headers
            kwargs["content"] = raw_body
        if graph_body is not None:
            kwargs.pop('content', None)
            kwargs['json'] = graph_body

    async with httpx.AsyncClient(trust_env=False, ) as client:
        response = await client.request(method, f"{settings.AI_SERVICE_URL}{path}", **kwargs)
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        return response.json()


# ---------------------------------------------------------------------------
# POST /build — 接收文件，创建图谱元数据，转发到 AI 引擎
# ---------------------------------------------------------------------------

@router.post("/build")
async def start_kg_build(
    file: UploadFile = File(...),
    course_id: int | None = Form(None),
    scope: str = Form("material"),
    current_user: dict = Depends(get_current_user),
):
    """提交知识图谱构建任务 — 创建元数据记录后转发到 AI 引擎

    流程：
      1. 保存上传文件到临时目录
      2. 创建 KgGraph 元数据记录（status=pending），绑定 course_id（学科）与 scope（分级）
      3. 将 kg_graph_id 映射存入 Redis（供 status 轮询使用）
      4. 转发到 AI 引擎 /kg/build，携带 graph_name
      5. 返回 task_id + kg_graph_id 给前端
    """
    # 客户端文件名不可信：仅用于扩展名白名单校验与落库展示；
    # 磁盘文件名由 mkstemp 在上传目录内原子创建，杜绝路径穿越与同名覆盖竞态（改善项 5）
    original_name = file.filename or "upload"
    safe_suffix = os.path.splitext(original_name)[1].lower()
    if safe_suffix not in KG_UPLOAD_ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {safe_suffix or '(无扩展名)'}")
    # 分块落盘：先看 UploadFile.size，再逐块读取，不在内存中整块持有大文件。
    scope_normalized = scope if scope in ("base", "material") else "material"
    file_path = await save_upload_to_temp(
        file, KG_UPLOAD_DIR, prefix="kg_", suffix=safe_suffix, max_bytes=KG_UPLOAD_MAX_BYTES,
    )

    # 创建图谱元数据记录
    kg_service = KgGraphService()
    async with async_session() as db:
        kg_record = await kg_service.create_graph(
            original_filename=file.filename or "upload",
            file_path=file_path,
            db=db,
            course_id=course_id,
            scope=scope_normalized,
        )

    # 转发到 AI 引擎，携带 graph_name
    async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
        response = await client.post(
            f"{settings.AI_SERVICE_URL}/kg/build",
            headers=_ai_headers(),
            json={
                "file_path": file_path,
                "graph_name": kg_record.graph_name,
                "kg_graph_id": kg_record.id,
            },
        )
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        result = response.json()

    task_id = result.get("task_id", "")

    # 将 task_id -> kg_graph_id 映射存入 Redis（供轮询时使用，24h 过期）
    await remember_task('kg_build', task_id, kg_record.id)
    if task_id:
        r = aioredis.from_url(settings.REDIS_URL)
        try:
            await r.set(f"kg:task_map:{task_id}", str(kg_record.id), ex=86400)
            # 反向映射：kg_graph_id -> task_id（供 list_graphs 对账使用）
            await r.set(f"kg:graph_task:{kg_record.id}", task_id, ex=86400)
        finally:
            await r.aclose()

    result["kg_graph_id"] = kg_record.id
    return result


# ---------------------------------------------------------------------------
# GET /build/status/{task_id} — 查询构建状态，完成时更新 PostgreSQL
# ---------------------------------------------------------------------------

@router.get("/build/status/{task_id}", response_model=DynamicJSON)
async def get_build_status(task_id: str, request: Request):
    """查询构建任务状态，完成或失败时自动更新 PostgreSQL 统计

    流程：
      1. 代理转发到 AI 引擎获取状态
      2. 如果状态为 completed/failed，从 Redis 取 kg_graph_id
      3. 更新 KgGraph 的 node_count / edge_count / chunk_count / status
    """
    await require_task('kg_build', task_id)
    result = await _proxy(request, "GET", f"/kg/build/status/{task_id}")

    # 如果任务已完成或失败，更新 PostgreSQL 统计
    status = result.get("status")
    if status in ("completed", "failed"):
        # 从 Redis 获取 kg_graph_id
        r = aioredis.from_url(settings.REDIS_URL)
        try:
            kg_graph_id_raw = await r.get(f"kg:task_map:{task_id}")
        finally:
            await r.aclose()

        kg_graph_id = int(kg_graph_id_raw) if kg_graph_id_raw else None

        if kg_graph_id:
            async with async_session() as db:
                kg_service = KgGraphService()
                if status == "completed":
                    # 获取构建结果
                    result_data = await _proxy(request, "GET", f"/kg/build/result/{task_id}")
                    node_count = result_data.get("nodes", 0)
                    edge_count = result_data.get("edges", 0)
                    chunk_count = result_data.get("chunks", 0)
                    await kg_service.update_graph_stats(
                        graph_id=kg_graph_id,
                        node_count=node_count,
                        edge_count=edge_count,
                        chunk_count=chunk_count,
                        status="completed",
                        db=db,
                    )
                    # 质量报告落库（改善项 5）：失败 chunk/剪枝/孤立点/章节覆盖率/耗时
                    # + 依赖边体检（2026-10-12 立项，ai 侧共享体检核产出，失败时无此键安静跳过）
                    quality_keys = ("chunks", "failed_chunks", "nodes", "edges",
                                    "pruned_nodes", "isolated_removed", "chapter_coverage",
                                    "elapsed_seconds", "dependency_audit", "integrity_audit")
                    quality_report = {k: result_data[k] for k in quality_keys if result_data.get(k) is not None}
                    if quality_report:
                        await kg_service.save_quality_report(kg_graph_id, quality_report, db)
                else:
                    await kg_service.update_graph_stats(
                        graph_id=kg_graph_id,
                        node_count=0,
                        edge_count=0,
                        chunk_count=0,
                        status="failed",
                        db=db,
                    )

    return result


# ---------------------------------------------------------------------------
# GET /build/quality/{kg_graph_id} — 构建质量报告（改善项 5）
# ---------------------------------------------------------------------------

@router.get("/build/quality/{kg_graph_id}", response_model=KgBuildQuality)
async def get_build_quality(kg_graph_id: int):
    """获取图谱的构建质量报告（失败 chunk 数/剪枝删除数/孤立点数/章节覆盖率/耗时）

    旧版本（011 迁移之前）构建的图谱未采集质量数据，返回 404 明牌。
    """
    async with async_session() as db:
        record = await KgGraphService().get_graph_by_id(kg_graph_id, db)
        if record is None:
            raise HTTPException(status_code=404, detail="图谱不存在")
        if record.quality_report is None:
            raise HTTPException(status_code=404, detail="暂无质量报告（该图谱构建于质量采集上线之前）")
        return {
            "graph_id": kg_graph_id,
            "graph_name": record.graph_name,
            "status": record.status,
            "quality_report": record.quality_report,
        }


# ---------------------------------------------------------------------------
# GET /build/result/{task_id} — 获取构建结果
# ---------------------------------------------------------------------------

@router.get("/build/result/{task_id}", response_model=DynamicJSON)
async def get_build_result(task_id: str, request: Request):
    """获取构建结果"""
    await require_task('kg_build', task_id)
    return await _proxy(request, "GET", f"/kg/build/result/{task_id}")


# ---------------------------------------------------------------------------
# GET /graph/data — 代理查询图数据（透传 graph_name；with_mastery=true 时合入掌握度）
# ---------------------------------------------------------------------------

async def _get_course_id_by_graph_name(graph_name: str, db) -> int | None:
    """图名 → 绑定该图的课程 ID（courses.kg_id 反向定位），无绑定返回 None"""
    from sqlalchemy import select
    from app.models.course import Course
    from app.models.kg_graph import KgGraph

    result = await db.execute(
        select(Course.course_id).where(
            Course.kg_id == select(KgGraph.id).where(KgGraph.graph_name == graph_name).scalar_subquery()
        )
    )
    return result.scalar_one_or_none()


def _flatten_hierarchy_mastery(hierarchy: dict) -> dict[str, float | None]:
    """把 MasteryService 层级树摊平为 节点名 → 掌握度(0~1 | None=未学)

    - 知识点：answered_count > 0 才有值（区分"未学"与"学过得 0 分"）；
    - 章节/小节：process（子级已做比例）> 0 视为已接触，值为子级平均度。
    - 未进入章树的真实知识点：复用层级服务的unassigned_knowledge_points。
    """
    flat: dict[str, float | None] = {}

    def _walk(node: dict) -> None:
        name = node.get("name", "")
        learned = float(node.get("process") or 0.0) > 0
        ratio = round(float(node.get("degree") or 0.0) / 5, 2)
        flat[name] = ratio if learned else None
        for section in node.get("sections", []):
            _walk(section)
        for kp in node.get("knowledge_points", []):
            answered = int(kp.get("answered_count") or 0)
            kp_ratio = round(float(kp.get("degree") or 0.0) / 5, 2)
            flat[kp.get("name", "")] = kp_ratio if answered > 0 else None

    for chapter in hierarchy.get("chapters", []):
        _walk(chapter)
    for point in hierarchy.get("unassigned_knowledge_points", []):
        flat[point.get("name", "")] = (round(float(point.get("degree") or 0.0) / 5, 2)
            if int(point.get("answered_count") or 0) > 0 else None)
    return flat


def _flatten_hierarchy_evidence(hierarchy: dict) -> dict[str, dict[str, int]]:
    """知识点 → 作答/正确次数；章节和小节不借用子级证据。"""
    flat: dict[str, dict[str, int]] = {}
    for chapter in hierarchy.get("chapters", []):
        stack = [chapter]
        while stack:
            node = stack.pop()
            stack.extend(node.get("sections", []))
            for point in node.get("knowledge_points", []):
                name = point.get("name", "")
                answered = int(point.get("answered_count") or 0)
                if name and answered > 0:
                    flat[name] = {
                        "answered_count": answered,
                        "correct_count": int(point.get("correct_count") or 0),
                    }
    for point in hierarchy.get("unassigned_knowledge_points", []):
        name = point.get("name", "")
        answered = int(point.get("answered_count") or 0)
        if name and answered > 0:
            flat[name] = {
                "answered_count": answered,
                "correct_count": int(point.get("correct_count") or 0),
            }
    return flat


def _flatten_hierarchy_confidence(hierarchy: dict) -> dict[str, str | None]:
    """把 MasteryService 层级树摊平为 节点名 → 证据量分档（none/low/medium/high）。

    只有知识点带有效置信；章节/小节是按子级聚合的展示值，不用于解锁，
    因此不返回置信度。图接口用它给技能树解锁门禁提供第二道条件。
    """
    flat: dict[str, str | None] = {}

    def _walk(node: dict) -> None:
        flat[node.get("name", "")] = None
        for section in node.get("sections", []):
            _walk(section)
        for kp in node.get("knowledge_points", []):
            flat[kp.get("name", "")] = kp.get("confidence") or "none"

    for chapter in hierarchy.get("chapters", []):
        _walk(chapter)
    for point in hierarchy.get("unassigned_knowledge_points", []):
        flat[point.get("name", "")] = point.get("confidence") or "none"
    return flat


async def _get_kg_id_by_graph_name(graph_name: str, db) -> int | None:
    """图名 → kg_graphs.id（个人学习状态按图归属过滤，防同名跨图混算）"""
    from app.models.kg_graph import KgGraph

    result = await db.execute(select(KgGraph.id).where(KgGraph.graph_name == graph_name))
    return result.scalar()


def _grouped_name_counts(rows) -> dict[str, int]:
    """(节点名, 计数) 行 → {节点名: 计数}；空名丢弃（未挂知识点的条目不上图）"""
    out: dict[str, int] = {}
    for name, count in rows:
        if name:
            out[name] = int(count)
    return out


async def _personal_state_counts(stu_id: int, kg_id: int | None, db) -> dict[str, dict[str, int]]:
    """按节点名汇总本人"学习状态"计数（图谱节点多状态角标的数据源）。

    - 卡点：未解决（status=open）；错题共性：active；到期复习：due_date ≤ 现在。
    - 同名跨图不混算：卡点/共性带 kg_id 时只统计本图或未标图（旧数据）的条目；
      复习项表无图列，只能按名字统计（边界见技术文档）。
    - 只读聚合，不改账本、不影响判分/排序/掌握度；无记录返回空字典。
    """
    from datetime import datetime, timezone

    from sqlalchemy import func, or_

    from app.models.consolidation import ReviewItem
    from app.models.mistake_pattern import MistakePattern
    from app.models.stuck_point import StuckPoint

    def graph_scope(model):
        if kg_id is None:
            return []
        return [or_(model.kg_id.is_(None), model.kg_id == kg_id)]

    stuck_rows = (await db.execute(
        select(StuckPoint.kg_node_name, func.count())
        .where(StuckPoint.stu_id == stu_id, StuckPoint.status == "open",
               StuckPoint.kg_node_name.isnot(None), *graph_scope(StuckPoint))
        .group_by(StuckPoint.kg_node_name)
    )).all()
    mistake_rows = (await db.execute(
        select(MistakePattern.kg_node_name, func.count())
        .where(MistakePattern.stu_id == stu_id, MistakePattern.status == "active",
               MistakePattern.kg_node_name.isnot(None), *graph_scope(MistakePattern))
        .group_by(MistakePattern.kg_node_name)
    )).all()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    due_rows = (await db.execute(
        select(ReviewItem.kg_node_name, func.count())
        .where(ReviewItem.stu_id == stu_id, ReviewItem.due_date <= now,
               ReviewItem.kg_node_name.isnot(None))
        .group_by(ReviewItem.kg_node_name)
    )).all()
    return {
        "stuck_open": _grouped_name_counts(stuck_rows),
        "mistake_active": _grouped_name_counts(mistake_rows),
        "review_due": _grouped_name_counts(due_rows),
    }


def _apply_state_counts(nodes: list[dict], counts: dict[str, dict[str, int]]) -> None:
    """把状态计数按节点名合入图数据；只挂 >0 的字段（字段在=有该状态）。"""
    for node in nodes:
        name = node.get("name", "")
        for field, mapping in counts.items():
            value = mapping.get(name, 0)
            if value:
                node[field] = value


# 单个知识点一次展开的条目上限（明细列表用；数量仍以 with_states 的计数为准）
STATE_LIST_LIMIT = 50


async def _personal_state_details(
    stu_id: int, kg_id: int | None, node_name: str, db, *, node_uid: str | None = None,
) -> dict:
    """按节点取本人三类学习状态的**条目明细**（图谱节点详情展开用）。

    与 `_personal_state_counts` 同口径：卡点 open / 共性 active / 复习到期；
    传入 node_uid 时卡点/共性严格 UID 优先、旧数据无 UID 才按唯一名字回退；
    复习项表无 UID 列按名统计。只读，不改账本。
    """
    from datetime import datetime, timezone

    from app.models.consolidation import ReviewItem
    from app.models.mistake_pattern import MistakePattern
    from app.models.question import Question
    from app.models.stuck_point import StuckPoint
    from app.services.kg_identity import identity_clause

    def graph_scope(model):
        if kg_id is None:
            return []
        return [or_(model.kg_id.is_(None), model.kg_id == kg_id)]

    stuck_rows = (await db.execute(
        select(StuckPoint).where(
            StuckPoint.stu_id == stu_id, StuckPoint.status == "open",
            identity_clause(StuckPoint, node_name, node_uid), *graph_scope(StuckPoint))
        .order_by(StuckPoint.created_at.desc(), StuckPoint.id.desc())
        .limit(STATE_LIST_LIMIT)
    )).scalars().all()
    mistake_rows = (await db.execute(
        select(MistakePattern).where(
            MistakePattern.stu_id == stu_id, MistakePattern.status == "active",
            identity_clause(MistakePattern, node_name, node_uid), *graph_scope(MistakePattern))
        .order_by(MistakePattern.created_at.desc(), MistakePattern.id.desc())
        .limit(STATE_LIST_LIMIT)
    )).scalars().all()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    review_rows = (await db.execute(
        select(ReviewItem).where(
            ReviewItem.stu_id == stu_id, ReviewItem.due_date <= now,
            ReviewItem.kg_node_name == node_name)
        .order_by(ReviewItem.due_date.asc(), ReviewItem.id.asc())
        .limit(STATE_LIST_LIMIT)
    )).scalars().all()

    qids = [r.question_id for r in review_rows if r.target_type == "question" and r.question_id]
    stems: dict[int, str] = {}
    if qids:
        for qid, desc in (await db.execute(
                select(Question.question_id, Question.question_description)
                .where(Question.question_id.in_(qids)))).all():
            stems[qid] = desc

    return {
        "node_name": node_name,
        "stuck_points": [
            {"id": r.id, "description": r.description, "evidence": r.evidence or "",
             "source": r.source, "created_at": r.created_at}
            for r in stuck_rows
        ],
        "mistake_patterns": [
            {"id": r.id, "description": r.description, "suggestion": r.suggestion or "",
             "question_type": r.question_type, "source": r.source}
            for r in mistake_rows
        ],
        "review_items": [
            {"id": r.id, "target_type": r.target_type, "question_id": r.question_id,
             "question_stem": stems.get(r.question_id) if r.target_type == "question" else None,
             "card_meta": r.card_meta if r.target_type == "card" else None,
             "due_date": r.due_date, "overdue_days": max(0, (now - r.due_date).days)}
            for r in review_rows
        ],
    }


@router.get("/graph/data")
async def get_graph_data(
    request: Request,
    with_mastery: bool = Query(False, description="按当前学生合入节点掌握度（0~1；null=未学过）"),
    with_states: bool = Query(False, description="按当前学生合入学习状态角标计数（未解决卡点/活跃共性/到期复习）"),
    with_personal: bool = Query(False, description="按当前学生合入个人资料挂接与 UID 优先错题统计"),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """获取知识图谱全量数据。

    with_mastery=true（方向一：图谱按掌握度染色）时，在代理返回的基础上按节点名
    合入当前学生的掌握度：复用 MasteryService 层级聚合（知识点=直查值，
    章/节=子级平均），并附 ``mastery_confidence``（none/low/medium/high）供技能树
    解锁门禁使用；图未绑定课程或层级构建失败时安静降级为原样返回（冷启动纪律）。

    with_states=true（图谱节点多状态角标）时合入本人未解决卡点数 stuck_open、
    活跃错题共性数 mistake_active、到期复习数 review_due（仅 >0 才挂，只读聚合）。
    with_personal=true 时额外合入已确认个人资料数 personal_attachment_count 与
    UID 优先的错题计数 wrong_count（仅本人、失败降级 personal_status=unavailable）。
    """
    data = await _proxy(request, "GET", "/kg/graph/data",
                        exclude_params={"with_mastery", "with_states", "with_personal"})
    if not (with_mastery or with_states or with_personal):
        return data

    graph_name = request.query_params.get("graph_name")
    if not graph_name:
        return data

    if with_states:
        try:
            kg_id = await _get_kg_id_by_graph_name(graph_name, db)
            counts = await _personal_state_counts(current_user.get("id"), kg_id, db)
            _apply_state_counts(data.get("nodes", []), counts)
        except Exception:
            logger.warning("graph personal state counts failed graph_name=%s", graph_name, exc_info=True)

    if with_personal:
        try:
            from app.services.personal_state_service import PersonalStateService

            kg_id = await _get_kg_id_by_graph_name(graph_name, db)
            course_id = await _get_course_id_by_graph_name(graph_name, db)
            if course_id is None:
                data["personal_status"] = "unavailable"
            else:
                service = PersonalStateService()
                stats = await service.wrong_node_stats(
                    db, current_user.get("id"), course_id, graph_data=data, kg_id=kg_id,
                )
                attachment_counts = await service.attachment_counts(
                    db, current_user.get("id"), course_id,
                )
                for node in data.get("nodes") or []:
                    uid = str(node.get("uid") or "").strip()
                    if not uid:
                        continue
                    if attachment_counts.get(uid, 0):
                        node["personal_attachment_count"] = attachment_counts[uid]
                    stat = stats.get(uid)
                    if stat:
                        node["wrong_count"] = int(stat.get("wrong_count") or 0)
                        node["mistake_active"] = int(stat.get("mistake_active") or 0)
                        node["stuck_open"] = int(stat.get("stuck_open") or 0)
                    elif with_states:
                        node.pop("wrong_count", None)
                data["personal_status"] = "ok"
        except Exception:
            logger.warning("graph personal states failed graph_name=%s", graph_name, exc_info=True)
            data["personal_status"] = "unavailable"

    if not with_mastery:
        return data

    course_id = await _get_course_id_by_graph_name(graph_name, db)
    if course_id is None:
        return data
    try:
        hierarchy = await MasteryService().get_mastery_hierarchy(
            current_user.get("id"), course_id, db, graph_data=data
        )
    except GraphUnavailable:
        # 图谱服务暂时不可用：不静默丢弃，也不假装"全未学"。
        # 保持节点原样（mastery 缺省），并用顶层标记让前端提示"掌握度暂不可用"。
        logger.warning(
            "graph mastery unavailable graph_name=%s course_id=%s", graph_name, course_id,
            exc_info=True,
        )
        data["mastery_status"] = "unavailable"
        return data
    except Exception:
        logger.warning(
            "graph mastery aggregation failed graph_name=%s course_id=%s", graph_name, course_id,
            exc_info=True,
        )
        data["mastery_status"] = "unavailable"
        return data

    mastery_map = _flatten_hierarchy_mastery(hierarchy)
    confidence_map = _flatten_hierarchy_confidence(hierarchy)
    for node in data.get("nodes", []):
        name = node.get("name", "")
        node["mastery"] = mastery_map.get(name)
        node["mastery_confidence"] = confidence_map.get(name)
    return data


# ---------------------------------------------------------------------------
# GET /graph/node-states — 单个知识点的学习状态明细（个人，非代理）
# ---------------------------------------------------------------------------

@router.get("/graph/node-states", response_model=GraphNodeStates)
async def get_graph_node_states(
    node_name: str = Query(..., min_length=1, description="知识点名（图谱节点规范名）"),
    node_uid: str | None = Query(None, min_length=1, description="稳定节点 UID（优先）"),
    graph_name: str | None = Query(None, min_length=1, description="图谱名（用于按图过滤同名条目，可省）"),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """节点学习状态明细：未解决卡点（描述/证据）、活跃错题共性（误区/补救）、到期复习（题干/概念卡）。

    与 `with_states` 同口径、严格学生登录；只读聚合，不进账本、不影响判分与排序。
    传入 node_uid 时 UID 优先，旧数据无 UID 才按唯一名字回退。
    """
    kg_id = await _get_kg_id_by_graph_name(graph_name, db) if graph_name else None
    return await _personal_state_details(
        current_user.get("id"), kg_id, node_name, db, node_uid=node_uid,
    )


@router.get("/graph/personal-states")
async def get_personal_states(
    node_uid: str | None = Query(None, min_length=1),
    node_name: str | None = Query(None, min_length=1),
    course_id: int | None = Query(None),
    graph_name: str | None = Query(None, min_length=1),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """节点详情：本人已确认资料片段 + UID 优先错题/卡点统计（只读且仅本人）。"""
    from app.models.course import Course
    from app.services.course_scope import load_scope
    from app.services.personal_state_service import PersonalStateService

    if not node_uid and not node_name:
        raise HTTPException(status_code=422, detail="需要 node_uid 或 node_name")
    resolved_course = course_id
    if resolved_course is None and graph_name:
        kg_id = await _get_kg_id_by_graph_name(graph_name, db)
        if kg_id is not None:
            resolved_course = (await db.execute(
                select(Course.course_id).where(Course.kg_id == kg_id)
            )).scalar_one_or_none()
    if resolved_course is None:
        raise HTTPException(status_code=404, detail="图谱未绑定课程，无法读取个人状态")
    graph_data = None
    try:
        _, graph_data, _ = await load_scope(db, resolved_course)
    except Exception:
        graph_data = None
    try:
        return await PersonalStateService().node_personal_states(
            db, current_user.get("id"), resolved_course,
            node_uid=node_uid, node_name=node_name, graph_data=graph_data,
        )
    except Exception as exc:  # noqa: BLE001 — 图暂不可用不阻断详情，显式降级
        logger.warning("graph personal-states failed course=%s", resolved_course, exc_info=True)
        return {
            "status": "unavailable",
            "node_uid": node_uid,
            "node_name": node_name,
            "attachments": [],
            "wrong_count": 0,
            "mistake_active": 0,
            "stuck_open": 0,
            "last_wrong_at": None,
            "detail": str(exc)[:120],
        }


# ---------------------------------------------------------------------------
# GET /graph/search — 代理搜索节点（透传 graph_name）
# ---------------------------------------------------------------------------

@router.get("/graph/search")
async def search_graph_nodes(request: Request):
    """搜索知识图谱节点"""
    return await _proxy(request, "GET", "/kg/graph/search")


# ---------------------------------------------------------------------------
# GET /graph/neighbors — 代理查询节点 1-hop 关联子图（知识点双击视图用）
# ---------------------------------------------------------------------------

@router.get("/graph/neighbors")
async def get_graph_neighbors(
    request: Request,
    course_id: int | None = None,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """无课程参数时保留知识地图原协议。有课程时只给本人可见的一跳节点补学情。"""
    data = await _proxy(request, "GET", "/kg/graph/neighbors", exclude_params={"course_id"})
    if course_id is None:
        return data
    graph_name = request.query_params.get("graph_name")
    if not graph_name or await _get_course_id_by_graph_name(graph_name, db) != course_id:
        raise HTTPException(404, "课程未绑定该图谱")
    try:
        # 必须使用完整课程层级计算掌握度，不把局部邻接图当作整本教材。
        hierarchy = await MasteryService().get_mastery_hierarchy(current_user["id"], course_id, db)
        mastery = _flatten_hierarchy_mastery(hierarchy)
        confidence = _flatten_hierarchy_confidence(hierarchy)
        evidence = _flatten_hierarchy_evidence(hierarchy)
        for node in data.get("nodes", []):
            node["mastery"] = mastery.get(node["name"])
            node["mastery_confidence"] = confidence.get(node["name"])
            if counts := evidence.get(node["name"]):
                node["answered_count"] = counts["answered_count"]
                node["correct_count"] = counts["correct_count"]
    except Exception:
        logger.warning("课程邻居学情暂不可用 course_id=%s", course_id, exc_info=True)
        data["mastery_status"] = "unavailable"
    return data


# ---------------------------------------------------------------------------
# 节点/边 CRUD — 代理转发到 AI 引擎
# ---------------------------------------------------------------------------

@router.post("/graph/node")
async def create_node(request: Request, current_user: dict = Depends(get_current_user)):
    """创建节点 — 代理到 AI 引擎"""
    return await _proxy(request, "POST", "/kg/graph/node")


@router.put("/graph/node/{node_id}")
async def update_node(node_id: str, request: Request, current_user: dict = Depends(get_current_user)):
    """更新节点 — 代理到 AI 引擎"""
    return await _proxy(request, "PUT", f"/kg/graph/node/{node_id}")


@router.delete("/graph/node/{node_id}")
async def delete_node(node_id: str, request: Request, current_user: dict = Depends(get_current_user)):
    """删除节点 — 代理到 AI 引擎"""
    return await _proxy(request, "DELETE", f"/kg/graph/node/{node_id}")


@router.post("/graph/edge")
async def create_edge(request: Request, current_user: dict = Depends(get_current_user)):
    """创建边 — 代理到 AI 引擎"""
    return await _proxy(request, "POST", "/kg/graph/edge")


@router.put("/graph/edge")
async def update_edge(request: Request, current_user: dict = Depends(get_current_user)):
    """更新边 — 代理到 AI 引擎"""
    return await _proxy(request, "PUT", "/kg/graph/edge")


@router.delete("/graph/edge")
async def delete_edge(request: Request, current_user: dict = Depends(get_current_user)):
    """删除边 — 代理到 AI 引擎"""
    return await _proxy(request, "DELETE", "/kg/graph/edge")


# ---------------------------------------------------------------------------
# 追加合并（改善项 1）——笔记/讲义并入基准图，合并预览确认制
# ---------------------------------------------------------------------------


class MergeTextBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = "粘贴笔记.md"
    content: str
    target_graph_id: int | None = None


MAX_PERSONAL_TEXT_CHARS = 20000


async def _resolve_merge_target(db, current_user: dict, target_graph_id: int | None):
    kg_service = KgGraphService()
    target = None
    user_id = current_user.get("id")
    if target_graph_id is not None:
        target = await kg_service.get_graph_by_id(target_graph_id, db)
        if target is None:
            raise HTTPException(status_code=404, detail=f"目标图谱 {target_graph_id} 不存在")
        if target.owner_id != user_id or target.is_public:
            raise HTTPException(status_code=404, detail="目标图谱不存在或不属于当前账号；共享图谱只读")
    else:
        graphs = await kg_service.list_graphs(db, owner_id=user_id, private_only=True)
        completed = [g for g in graphs if g.status == "completed"]
        material = [g for g in completed if g.scope == "material"]
        target = (material or completed)[0] if completed else None
    if target is None:
        raise HTTPException(404, "没有可写的个人图谱，请先构建个人图谱")
    if target.status != "completed":
        raise HTTPException(409, "目标个人图谱尚未构建完成，不能合并资料")
    target = await require_graph(db, graph_id=target.id, write=True)
    return target


async def _archive_source_document(
    db, current_user: dict, target_id: int, original_name: str, text_content: str | None,
) -> None:
    user_id = current_user.get("id")
    existing = (await db.execute(
        select(SourceDocument).where(
            SourceDocument.kg_graph_id == target_id,
            SourceDocument.filename == original_name,
            SourceDocument.owner_id == user_id,
        )
    )).scalar_one_or_none()
    if existing is not None:
        existing.content = text_content
    else:
        db.add(SourceDocument(
            owner_id=user_id, is_public=False, kg_graph_id=target_id,
            filename=original_name, content=text_content,
        ))
    await commit_or_flush(db)


async def _start_merge_job(
    *, file_path: str, original_name: str, text_content: str | None,
    target_graph_id: int | None, current_user: dict,
):
    async with async_session() as db:
        target = await _resolve_merge_target(db, current_user, target_graph_id)
        target_id = target.id
        target_name = target.graph_name
    try:
        async with async_session() as db:
            await _archive_source_document(
                db, current_user, target_id, original_name, text_content,
            )
    except Exception as exc:
        logger.warning(f"资料原文存档失败（合并不受影响）: {exc}")

    async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
        response = await client.post(
            f"{settings.AI_SERVICE_URL}/kg/merge/upload",
            headers=_ai_headers(),
            json={
                "file_path": file_path,
                "graph_name": target_name,
                "kg_graph_id": target_id,
                "source_name": original_name,
            },
        )
        if response.status_code >= 400:
            detail = response.text
            try:
                detail = response.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=response.status_code, detail=detail)
        result = response.json()

    task_id = result.get("task_id", "")
    if task_id:
        await remember_task('kg_merge', task_id, target_id)
        r = aioredis.from_url(settings.REDIS_URL)
        try:
            await r.set(f"kg:task_map:{task_id}", str(target_id), ex=86400)
            await r.set(f"kg:graph_task:{target_id}", task_id, ex=86400)
            await r.set(f"kg:task_source:{task_id}", original_name, ex=86400)
        finally:
            await r.aclose()

    result["kg_graph_id"] = target_id
    result["target_graph_name"] = target_name
    return result


@router.post("/merge/upload")
async def start_kg_merge(
    file: UploadFile = File(...),
    target_graph_id: int | None = Form(None),
    current_user: dict = Depends(get_current_user),
):
    """上传笔记/讲义 → 追加合并进本人私有图（抽取后出预览，用户确认才落库）"""
    original_name = file.filename or "upload"
    safe_suffix = os.path.splitext(original_name)[1].lower()
    if safe_suffix not in KG_UPLOAD_ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {safe_suffix or '(无扩展名)'}")

    file_path = await save_upload_to_temp(
        file, KG_UPLOAD_DIR, prefix="kg_", suffix=safe_suffix, max_bytes=KG_UPLOAD_MAX_BYTES,
    )
    text_content = read_text_if_text(file_path, safe_suffix)
    return await _start_merge_job(
        file_path=file_path, original_name=original_name, text_content=text_content,
        target_graph_id=target_graph_id, current_user=current_user,
    )


@router.post("/merge/upload-text")
async def start_kg_merge_text(
    body: MergeTextBody,
    current_user: dict = Depends(get_current_user),
):
    """粘贴文字/Markdown 作为个人资料 → 与文件上传共用同一入库/预览确认流程。"""
    content = body.content or ""
    if not content.strip():
        raise HTTPException(status_code=422, detail="粘贴内容不能为空")
    if len(content) > MAX_PERSONAL_TEXT_CHARS:
        raise HTTPException(status_code=422, detail=f"粘贴内容不能超过 {MAX_PERSONAL_TEXT_CHARS} 字")
    original_name = (body.filename or "粘贴笔记.md").strip() or "粘贴笔记.md"
    safe_suffix = os.path.splitext(original_name)[1].lower()
    if safe_suffix not in {".md", ".txt"}:
        original_name = f"{original_name}.md"
        safe_suffix = ".md"
    fd, file_path = tempfile.mkstemp(prefix="kg_text_", suffix=safe_suffix, dir=KG_UPLOAD_DIR)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
    return await _start_merge_job(
        file_path=file_path, original_name=original_name, text_content=content,
        target_graph_id=body.target_graph_id, current_user=current_user,
    )


@router.get("/merge/preview/{task_id}", response_model=DynamicJSON)
async def get_merge_preview(task_id: str, request: Request):
    """合并预览/进度查询 — 代理到 AI 引擎"""
    await require_task('kg_merge', task_id)
    return await _proxy(request, "GET", f"/kg/merge/preview/{task_id}")


@router.post("/merge/confirm/{task_id}")
async def confirm_kg_merge(task_id: str, request: Request):
    """确认合并落库，回写全图总数，并尝试为最近一份资料生成挂接建议。"""
    await require_task('kg_merge', task_id)
    result = await _proxy(request, "POST", f"/kg/merge/confirm/{task_id}")

    r = aioredis.from_url(settings.REDIS_URL)
    try:
        kg_graph_id_raw = await r.get(f"kg:task_map:{task_id}")
        source_name_raw = await r.get(f"kg:task_source:{task_id}")
    finally:
        await r.aclose()

    if result.get("status") == "completed" and kg_graph_id_raw:
        kg_graph_id = int(kg_graph_id_raw)
        from app.core.account_scope import actor_id
        actor = actor_id.get()
        async with async_session() as db:
            kg_service = KgGraphService()
            existing = await kg_service.get_graph_by_id(kg_graph_id, db)
            await kg_service.update_graph_stats(
                graph_id=kg_graph_id,
                node_count=result.get("total_nodes", 0),
                edge_count=result.get("total_edges", 0),
                chunk_count=existing.chunk_count if existing else 0,
                status="completed",
                db=db,
            )
            if actor is not None:
                try:
                    from app.services.personal_attach_service import suggest_for_material
                    query = select(SourceDocument).where(
                        SourceDocument.kg_graph_id == kg_graph_id,
                        SourceDocument.owner_id == actor,
                    )
                    if source_name_raw:
                        query = query.where(SourceDocument.filename == str(source_name_raw))
                    material = (await db.execute(
                        query.order_by(SourceDocument.created_at.desc(), SourceDocument.id.desc())
                    )).scalars().first()
                    if material is not None:
                        result["attachment_suggestions"] = len(await suggest_for_material(db, actor, material.id))
                except Exception:
                    logger.warning("merge attachment suggest failed task=%s", task_id, exc_info=True)
    return result


@router.post("/merge/discard/{task_id}")
async def discard_kg_merge(task_id: str, request: Request):
    """放弃合并（不落库任何内容）"""
    await require_task('kg_merge', task_id)
    return await _proxy(request, "POST", f"/kg/merge/discard/{task_id}")


# ---------------------------------------------------------------------------
# 同名异义节点拆分（改善项 6 延伸）——分析按章聚类，确认制拆分
# ---------------------------------------------------------------------------

@router.post("/split/analyze")
async def analyze_node_split(request: Request, current_user: dict = Depends(get_current_user)):
    """同名异义分析：节点关联边按对端顶层章聚成语境簇（规则可复算），产出拆分计划待人工裁决"""
    body = await request.json()
    async with async_session() as db:
        graph = await require_graph(db, graph_name=body.get('graph_name'), write=True)
    result = await _proxy(request, "POST", "/kg/split/analyze")
    await remember_task('kg_split', result.get('task_id'), graph.id)
    return result


@router.post("/split/confirm/{task_id}")
async def confirm_node_split(task_id: str, request: Request, current_user: dict = Depends(get_current_user)):
    """确认拆分：单事务新建拆分节点并重定向裁决簇的边（题目/掌握度按名保留在原名节点）"""
    task = await require_task('kg_split', task_id)
    result = await _proxy(request, "POST", f"/kg/split/confirm/{task_id}")
    # 拆分改了 AGE 内容但未必改统计；显式 bump 版本，避免图快照继续命中旧图。
    async with async_session() as db:
        await KgGraphService().touch_graph(task.target_graph_id, db)
    return result

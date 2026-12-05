"""图谱版本迁移（改善项 7）：基准图重建后学习记录不清零

plan：ai 侧三级配对（名字/别名/向量）产出 old→new 映射（缓存 Redis，1 小时内确认）；
confirm：用户裁决后单事务改写业务表——掌握度/题目的名字+kg_node_uid+kg_id、做题记录/
卡点/试卷的图身份、课程换绑，并把基准图角色交给新图（新图 scope=base、旧图降 material）。

安全说明：全部改写走 SQLAlchemy ORM 的 update()/where()/values() 构造（参数化执行，
无字符串拼接）；Mimosa 静态扫描对 update() 表达式存在已知误报（同 mistake_service
db.scalars 案例）。
"""

from app.core.account_scope import service_headers
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

import redis.asyncio as aioredis

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.unit_of_work import commit_or_flush
from app.models.consolidation import StuckPoint
from app.models.exam import ExamPaper
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.models.course import Course
from app.services.kg_graph_service import KgGraphService

router = APIRouter()
logger = logging.getLogger(__name__)

# 与 ai/app/kg_pipeline/migration.py 的 MIGRATION_CACHE_PREFIX 保持一致
MIGRATION_CACHE_PREFIX = "kg:migration:"


class MigrationPlanRequest(BaseModel):
    old_graph_id: int
    new_graph_id: int


class MigrationConfirmItem(BaseModel):
    old_name: str
    new_name: str


class MigrationConfirmRequest(BaseModel):
    confirmed: list[MigrationConfirmItem] = Field(..., description="用户裁决执行的映射对（未确认的不迁移）")


async def _load_cached_plan(task_id: str) -> dict:
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        raw = await r.get(f"{MIGRATION_CACHE_PREFIX}{task_id}")
    finally:
        await r.aclose()
    if raw is None:
        raise HTTPException(status_code=404, detail="迁移映射不存在或已过期（有效期 1 小时），请重新生成预览")
    import json as _json
    return _json.loads(raw)


async def _drop_cached_plan(task_id: str) -> None:
    """消费成功后的迁移缓存，防止同一 task 重复确认执行"""
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        await r.delete(f"{MIGRATION_CACHE_PREFIX}{task_id}")
    finally:
        await r.aclose()


@router.post("/migration/plan")
async def migration_plan(req: MigrationPlanRequest,
                         user: dict = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    """生成版本迁移配对预览（确认制，不落库）"""
    kg_service = KgGraphService()
    from app.core.account_scope import require_graph
    old_graph = await require_graph(db, graph_id=req.old_graph_id, write=True)
    new_graph = await require_graph(db, graph_id=req.new_graph_id, write=True)
    if not old_graph or not new_graph:
        raise HTTPException(status_code=404, detail="源图或目标图不存在")
    if req.old_graph_id == req.new_graph_id:
        raise HTTPException(status_code=400, detail="源图与目标图不能相同")
    if old_graph.scope != "base":
        raise HTTPException(status_code=400, detail="版本迁移只针对基准图（源图需为 base）")
    if old_graph.status != "completed" or new_graph.status != "completed":
        raise HTTPException(status_code=400, detail="两张图都必须处于已完成状态")

    async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
        resp = await client.post(
            f"{settings.AI_SERVICE_URL}/kg/migration/plan",
            headers=service_headers(),
            json={"old_graph_name": old_graph.graph_name, "new_graph_name": new_graph.graph_name},
        )
        if resp.status_code >= 400:
            detail = resp.text
            try:
                detail = resp.json().get("detail", detail)
            except Exception:
                pass
            raise HTTPException(status_code=resp.status_code, detail=detail)
        result = resp.json()
        from app.services.account_access import remember_task
        await remember_task('kg_migration', result.get('task_id'), old_graph.id)
        return result


@router.post("/migration/confirm/{task_id}")
async def migration_confirm(task_id: str, req: MigrationConfirmRequest,
                            user: dict = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    """执行版本迁移：按用户裁决的映射对改写学习记录，并把基准图角色交给新图"""
    from app.services.account_access import require_task
    await require_task('kg_migration', task_id)
    plan = await _load_cached_plan(task_id)
    mapping_by_old = {m["old_name"]: m for m in plan.get("mappings", [])}
    confirmed = []
    for item in req.confirmed:
        m = mapping_by_old.get(item.old_name)
        if m is None:
            raise HTTPException(status_code=400, detail=f"映射对不存在于预览缓存：{item.old_name}")
        if item.new_name != m.get("new_name") or any(p["old_name"] == item.old_name for p in confirmed):
            raise HTTPException(status_code=400, detail="确认映射与预览不一致或重复")
        if not m.get("new_uid"):
            raise HTTPException(status_code=400, detail=f"目标节点缺少稳定 uid：{item.new_name}")
        confirmed.append(m)
    if not confirmed:
        raise HTTPException(status_code=400, detail="未选择任何映射对")

    graphs = (await db.execute(
        select(KgGraph).where(KgGraph.graph_name.in_([plan["old_graph_name"], plan["new_graph_name"]]))
    )).scalars().all()
    old_graph = next((g for g in graphs if g.graph_name == plan["old_graph_name"]), None)
    new_graph = next((g for g in graphs if g.graph_name == plan["new_graph_name"]), None)
    if not old_graph or not new_graph:
        raise HTTPException(status_code=404, detail="源图或目标图不存在")
    old_id, new_id = old_graph.id, new_graph.id
    from app.core.account_scope import require_graph
    await require_graph(db, graph_id=old_id, write=True)
    await require_graph(db, graph_id=new_id, write=True)
    if old_id == new_id or old_graph.scope != "base" or any(g.status != "completed" for g in (old_graph, new_graph)):
        raise HTTPException(status_code=409, detail="图谱状态已变化，请重新生成迁移预览")

    # 名字是账本主键：先检查全部目标键，拒绝合并覆盖、交换名字等冲突。
    renames = {m["old_name"]: m["new_name"] for m in confirmed}
    affected_courses = select(StudentKnowledgeMastery.course_id).where(StudentKnowledgeMastery.kg_id == old_id)
    rows = (await db.execute(select(StudentKnowledgeMastery).where(
        StudentKnowledgeMastery.course_id.in_(affected_courses)))).scalars().all()
    existing = {(r.stu_id, r.course_id, r.kg_node_name) for r in rows}
    targets = set()
    for row in rows:
        if row.kg_id != old_id or row.kg_node_name not in renames:
            continue
        key = (row.stu_id, row.course_id, renames[row.kg_node_name])
        if key in targets or (key[2] != row.kg_node_name and key in existing):
            raise HTTPException(status_code=409, detail="目标知识点已有学习账本，迁移名字冲突，请重新裁决")
        targets.add(key)
    bound = (await db.execute(select(Course).where(Course.kg_id == new_id))).scalars().all()
    if bound:
        raise HTTPException(status_code=409, detail="目标图已绑定课程，不能覆盖课程身份")

    # 单事务：配对节点（按名字定位行，换 uid 与图身份）→ 整表图身份换绑 → 基准图角色交接
    migrated_mastery = migrated_questions = 0
    for m in confirmed:
        res = await db.execute(update(StudentKnowledgeMastery)
                               .where(StudentKnowledgeMastery.kg_id == old_id,
                                      StudentKnowledgeMastery.kg_node_name == m["old_name"])
                               .values(kg_node_name=m["new_name"], kg_node_uid=m["new_uid"], kg_id=new_id))
        migrated_mastery += res.rowcount or 0
        res = await db.execute(update(Question)
                               .where(Question.kg_id == old_id,
                                      Question.kg_node_name == m["old_name"])
                               .values(kg_node_name=m["new_name"], kg_node_uid=m["new_uid"], kg_id=new_id))
        migrated_questions += res.rowcount or 0
        await db.execute(update(ExerciseRecord).where(ExerciseRecord.kg_id == old_id,
            ExerciseRecord.kg_node_name == m["old_name"]).values(
                kg_id=new_id, kg_node_name=m["new_name"], kg_node_uid=m["new_uid"]))
        # 卡点只迁移用户确认的名字映射，双写目标名字与UID，不把旧UID冒充为新图锚点。
        await db.execute(update(StuckPoint).where(StuckPoint.kg_id == old_id,
            StuckPoint.kg_node_name == m["old_name"]).values(
                kg_id=new_id, kg_node_name=m["new_name"], kg_node_uid=m["new_uid"]))

    # 未配对知识点的掌握度记录同样随课程换绑图身份（uid 保留旧值，后续做题渐进补齐）——
    # 学习历史不清零：留在旧图身份意味着画像注入永久失明
    await db.execute(update(StudentKnowledgeMastery).where(StudentKnowledgeMastery.kg_id == old_id).values(kg_id=new_id))
    await db.execute(update(ExerciseRecord).where(ExerciseRecord.kg_id == old_id).values(kg_id=new_id))
    # 未确认的卡点留在旧图供历史查看，后续不能按新图推断关联。
    await db.execute(update(ExamPaper).where(ExamPaper.kg_graph_id == old_id).values(kg_graph_id=new_id))
    await db.execute(update(Course).where(Course.kg_id == old_id).values(kg_id=new_id))
    old_graph.scope = "material"
    new_graph.scope = "base"
    await commit_or_flush(db)
    # 确认成功后消费缓存：重复确认返回 404，不再产生第二个迁移任务。
    # 账本已提交，缓存清理失败只记日志，不能让客户端误以为迁移失败。
    try:
        await _drop_cached_plan(task_id)
    except Exception as e:
        logger.warning(f"[KG Migration] confirm cache cleanup failed (task={task_id}): {e}")

    logger.info(
        f"[KG Migration] confirm task={task_id}: pairs={len(confirmed)} "
        f"mastery={migrated_mastery} questions={migrated_questions}, "
        f"base moved {old_graph.graph_name} -> {new_graph.graph_name}"
    )
    return {
        "status": "completed",
        "pairs_executed": len(confirmed),
        "mastery_migrated": migrated_mastery,
        "questions_migrated": migrated_questions,
        "records_remapped": True,
        "base_graph": new_graph.graph_name,
    }

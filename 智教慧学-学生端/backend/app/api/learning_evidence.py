# -*- coding: utf-8 -*-
"""P7/A701 学情证据快照接口：事实、观察假设和未知分区。"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_evidence import EvidenceSnapshot
from app.schemas.learning_evidence_out import (MemoryAnchorRegistry, MemoryCoverage, MemoryNodeList)
from app.schemas.learning_insight_out import LearningMemoryRead
from app.schemas.learning_method_out import DiagnosticTopicList, MicroTopicCatalog
from app.schemas.learning_weakness import WeaknessProfile
from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService
from app.services.learning_micro_topic_drills import public_micro_topic_drills
from app.services.learning_micro_topic_graph_links import public_graph_links
from app.services.learning_micro_topics import public_micro_topics
from app.services.learning_weakness_profile import LearningWeaknessProfileService

router = APIRouter()


@router.get("/learning/evidence/snapshot", response_model=EvidenceSnapshot)
async def read_evidence_snapshot(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程证据快照；只读，不创建第二个掌握度或复习队列。"""
    return await LearningEvidenceSnapshotService().build(db, user["id"], course_id)


@router.get("/learning/learning-memory", response_model=LearningMemoryRead)
async def read_learning_memory(
    course_id: int = Query(gt=0, lt=2**63),
    limit: int = Query(default=20, ge=1, le=50),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程 L1/L2/L3 只读学习记忆；不返回答案，不写掌握度。"""
    from app.services.learning_memory import LearningMemoryService
    return await LearningMemoryService().build(db, user["id"], course_id, limit=limit)


@router.get("/learning/micro-topics", response_model=MicroTopicCatalog)
async def list_micro_topics(
    course_id: int | None = Query(default=None, gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """微知识点试点目录、练习/验证投影与只读图谱关联；不创建任务或图谱节点。"""
    topics = public_micro_topics()
    graph_links, graph_link_status = await public_graph_links(db, course_id)
    for topic in topics:
        topic["graph_links"] = graph_links.get(topic["id"], [])
    return {
        "topics": topics,
        "drills": public_micro_topic_drills(),
        "graph_link_status": graph_link_status,
        "note": "drills 复用现有审核题、选项误区和验证规则；graph_links 只读关联现有图谱节点，不是第二套题库或图谱。",
    }


@router.get("/learning/evidence/diagnostic-topics", response_model=DiagnosticTopicList)
async def list_diagnostic_topics(user=Depends(get_current_user)):
    from app.services.learning_skill_diagnostics import course_topics, topic_diagnostics

    return {"topics": course_topics() + topic_diagnostics()}


@router.get("/learning/weakness-profile", response_model=WeaknessProfile)
async def read_weakness_profile(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程只读弱点画像；不写掌握度，不创建任务。"""
    return await LearningWeaknessProfileService().build(db, user["id"], course_id)


class MemoryNodeCreate(BaseModel):
    course_id: int = Field(gt=0)
    node_type: str = Field(pattern="^(evidence|fact|abstract)$")
    claim: str = Field(min_length=1, max_length=2000)
    source_ref: str = Field(default="self", max_length=160)
    confidence: str = Field(default="low", pattern="^(low|medium|high)$")
    anchor_level: str | None = Field(default=None, pattern="^(course|section|method|checkpoint|micro_topic|node)$")
    section_uid: str | None = Field(default=None, max_length=160)
    method: str | None = Field(default=None, max_length=40)
    detail_key: str | None = Field(default=None, max_length=120)
    node_uid: str | None = Field(default=None, max_length=160)
    evidence_refs: list[str] = Field(default_factory=list, max_length=20)


class MemoryNodeSupersede(BaseModel):
    claim: str = Field(min_length=1, max_length=2000)
    confidence: str = Field(default="low", pattern="^(low|medium|high)$")
    source_ref: str = Field(default="correction", max_length=160)
    evidence_refs: list[str] | None = Field(default=None, max_length=20)


@router.get("/learning/memory-anchors", response_model=MemoryAnchorRegistry)
async def list_memory_anchors(user=Depends(get_current_user)):
    """检查点记忆锚点注册表；只读，用于前端和工具对齐 detail_key。"""
    from app.services.learning_memory_anchors import public_registry
    return public_registry()


@router.get("/learning/memory-coverage", response_model=MemoryCoverage)
async def learning_memory_coverage(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """已登记检查点的有效记忆覆盖率；只读，不推断未记录为不会。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    return await LearningMemoryLifecycleService().coverage(db, user["id"], course_id)


@router.get("/learning/memory-nodes", response_model=MemoryNodeList)
async def list_memory_nodes(
    course_id: int = Query(gt=0, lt=2**63),
    status: str | None = Query(default=None, pattern="^(active|superseded|deleted)$"),
    section_uid: str | None = Query(default=None, max_length=160),
    method: str | None = Query(default=None, max_length=40),
    detail_key: str | None = Query(default=None, max_length=120),
    node_uid: str | None = Query(default=None, max_length=160),
    anchor_level: str | None = Query(default=None, pattern="^(course|section|method|checkpoint|micro_topic|node)$"),
    node_type: str | None = Query(default=None, pattern="^(evidence|fact|abstract)$"),
    limit: int = Query(default=50, ge=1, le=200),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """Trace Memory 生命周期节点；只读。可按检查点坐标过滤。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    items = await LearningMemoryLifecycleService().list_nodes(
        db, user["id"], course_id, status=status, limit=limit,
        section_uid=section_uid, method=method, detail_key=detail_key,
        node_uid=node_uid, anchor_level=anchor_level, node_type=node_type,
    )
    return {"course_id": course_id, "items": items, "total": len(items)}


async def _ensure_memory_section(db, course_id: int, section_uid: str | None) -> None:
    """写入前核对小节归属；读路径不加载整图，避免高频工具调用变重。"""
    if not section_uid:
        return
    from app.services.learning_workspace_sections import course_index
    index = await course_index(db, course_id)
    if not any(str(node.get("uid") or "") == section_uid for node in index.sections.values()):
        raise HTTPException(status_code=422, detail="section_uid 不属于当前课程可见小节")


@router.post("/learning/memory-nodes")
async def create_memory_node(
    data: MemoryNodeCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """记录一条可纠正的记忆节点；不写掌握度、不改变判分。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    try:
        await _ensure_memory_section(db, data.course_id, data.section_uid)
        return await LearningMemoryLifecycleService().create(
            db, user["id"], data.course_id, node_type=data.node_type,
            claim=data.claim, source_ref=data.source_ref, confidence=data.confidence,
            anchor_level=data.anchor_level, section_uid=data.section_uid,
            method=data.method, detail_key=data.detail_key, node_uid=data.node_uid,
            evidence_refs=data.evidence_refs,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/learning/memory-nodes/{node_id}/supersede")
async def supersede_memory_node(
    node_id: str,
    data: MemoryNodeSupersede,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """用新断言替代旧节点，旧节点保留时效并标 superseded。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    try:
        return await LearningMemoryLifecycleService().supersede(
            db, user["id"], node_id, claim=data.claim,
            confidence=data.confidence, source_ref=data.source_ref,
            evidence_refs=data.evidence_refs,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.delete("/learning/memory-nodes/{node_id}")
async def delete_memory_node(
    node_id: str,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """软删除记忆节点；原始学习账本不受影响。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    try:
        return await LearningMemoryLifecycleService().delete(db, user["id"], node_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

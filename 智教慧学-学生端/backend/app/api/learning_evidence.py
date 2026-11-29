# -*- coding: utf-8 -*-
"""P7/A701 学情证据快照接口：事实、观察假设和未知分区。"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_weakness import WeaknessProfile
from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService
from app.services.learning_micro_topics import public_micro_topics
from app.services.learning_weakness_profile import LearningWeaknessProfileService

router = APIRouter()


@router.get("/learning/evidence/snapshot")
async def read_evidence_snapshot(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程证据快照；只读，不创建第二个掌握度或复习队列。"""
    return await LearningEvidenceSnapshotService().build(db, user["id"], course_id)


@router.get("/learning/learning-memory")
async def read_learning_memory(
    course_id: int = Query(gt=0, lt=2**63),
    limit: int = Query(default=20, ge=1, le=50),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程 L1/L2/L3 只读学习记忆；不返回答案，不写掌握度。"""
    from app.services.learning_memory import LearningMemoryService
    return await LearningMemoryService().build(db, user["id"], course_id, limit=limit)


@router.get("/learning/micro-topics")
async def list_micro_topics(user=Depends(get_current_user)):
    """微知识点试点目录；只返回教材/验证就绪情况，不创建任务。"""
    return {"topics": public_micro_topics()}


@router.get("/learning/evidence/diagnostic-topics")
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


class MemoryNodeSupersede(BaseModel):
    claim: str = Field(min_length=1, max_length=2000)
    confidence: str = Field(default="low", pattern="^(low|medium|high)$")
    source_ref: str = Field(default="correction", max_length=160)


@router.get("/learning/memory-nodes")
async def list_memory_nodes(
    course_id: int = Query(gt=0, lt=2**63),
    status: str | None = Query(default=None, pattern="^(active|superseded|deleted)$"),
    limit: int = Query(default=50, ge=1, le=200),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """Trace Memory 生命周期节点；只读。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    items = await LearningMemoryLifecycleService().list_nodes(
        db, user["id"], course_id, status=status, limit=limit,
    )
    return {"course_id": course_id, "items": items, "total": len(items)}


@router.post("/learning/memory-nodes")
async def create_memory_node(
    data: MemoryNodeCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """记录一条可纠正的记忆节点；不写掌握度、不改变判分。"""
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
    try:
        return await LearningMemoryLifecycleService().create(
            db, user["id"], data.course_id, node_type=data.node_type,
            claim=data.claim, source_ref=data.source_ref, confidence=data.confidence,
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
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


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

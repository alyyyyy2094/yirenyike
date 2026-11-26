# -*- coding: utf-8 -*-
"""P7/A701 学情证据快照接口：事实、观察假设和未知分区。"""
from fastapi import APIRouter, Depends, Query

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


@router.get("/learning/weakness-profile", response_model=WeaknessProfile)
async def read_weakness_profile(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程只读弱点画像；不写掌握度，不创建任务。"""
    return await LearningWeaknessProfileService().build(db, user["id"], course_id)

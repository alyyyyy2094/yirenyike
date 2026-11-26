"""个性化学习只读接口：学生卡与学习主线。"""
from fastapi import APIRouter, Depends, Query

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_personalization import LearnerStateSnapshot, LearningSpine
from app.services.learning_learner_state import LearningLearnerStateService
from app.services.learning_spine import LearningSpineService

router = APIRouter()


@router.get("/learning/learner-state", response_model=LearnerStateSnapshot)
async def read_learner_state(
    course_id: int = Query(gt=0, lt=2**63),
    window_days: int = Query(default=30, ge=1, le=365),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程学生卡：只读投影，不写掌握度、不创建任务。"""
    return await LearningLearnerStateService().build(
        db, user["id"], course_id, window_days=window_days,
    )


@router.get("/learning/learning-spine", response_model=LearningSpine)
async def read_learning_spine(
    course_id: int = Query(gt=0, lt=2**63),
    window_days: int = Query(default=30, ge=1, le=365),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人课程学习主线：目标 → 路线 → 当前任务 → 下一步；只读。"""
    return await LearningSpineService().build(
        db, user["id"], course_id, window_days=window_days,
    )

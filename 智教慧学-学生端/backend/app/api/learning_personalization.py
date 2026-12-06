"""个性化学习接口：学生卡、学习主线和弱点异议。"""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_insight_out import (StrategyAttemptList, StrategyAttribution,
                                               StrategyLongTermAttribution)
from app.schemas.learning_personalization import (
    LearnerStateSnapshot,
    LearningSpine,
    ReflectionCreate,
    ReflectionList,
    ReflectionOut,
    WeaknessContestCreate,
    WeaknessContestList,
    WeaknessContestOut,
)
from app.services.learning_learner_state import LearningLearnerStateService
from app.services.learning_reflection import LearningReflectionService
from app.services.learning_spine import LearningSpineService
from app.services.learning_strategy_attempts import LearningStrategyAttemptService
from app.services.learning_weakness_contest import LearningWeaknessContestService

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


@router.get("/learning/strategy-attempts", response_model=StrategyAttemptList)
async def read_strategy_attempts(
    course_id: int = Query(gt=0, lt=2**63),
    anchor_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人教学策略尝试历史；只读，不写掌握度。"""
    rows = await LearningStrategyAttemptService().list(
        db, user["id"], course_id, anchor_id=anchor_id, limit=limit,
    )
    return {"course_id": course_id, "items": rows, "total": len(rows)}


@router.get("/learning/strategy-attribution", response_model=StrategyAttribution)
async def read_strategy_attribution(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """策略使用与结果汇总；不把相关性写成教学因果。"""
    return await LearningStrategyAttemptService().report(db, user["id"], course_id)


@router.get("/learning/strategy-attribution/long-term", response_model=StrategyLongTermAttribution)
async def read_strategy_long_term_attribution(
    course_id: int = Query(gt=0, lt=2**63),
    window_days: int = Query(default=30, ge=1, le=180),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """策略尝试后的同课程作答与复习流水；只做关联，不做因果结论。"""
    return await LearningStrategyAttemptService().long_term_report(
        db, user["id"], course_id, window_days=window_days,
    )


@router.post("/learning/weakness-contests", response_model=WeaknessContestOut)
async def create_weakness_contest(
    data: WeaknessContestCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """对弱点画像提出异议；只记录并安排核验，不直接改证据。"""
    try:
        return await LearningWeaknessContestService().create(db, user["id"], data)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/learning/weakness-contests", response_model=WeaknessContestList)
async def list_weakness_contests(
    course_id: int = Query(gt=0, lt=2**63),
    limit: int = Query(default=50, ge=1, le=100),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人弱点异议历史；只读，不改变画像。"""
    return await LearningWeaknessContestService().list(db, user["id"], course_id, limit=limit)


@router.patch("/learning/weakness-contests/{contest_id}", response_model=WeaknessContestOut)
async def resolve_weakness_contest(
    contest_id: int,
    status: str = Query(pattern="^(verified|upheld|rejected)$"),
    resolution: str = Query(default="", max_length=40),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """处理异议：只改异议状态，证据仍由原验证/复习账本决定。"""
    try:
        return await LearningWeaknessContestService().resolve(
            db, user["id"], contest_id, status=status, resolution=resolution,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/learning/reflections", response_model=ReflectionOut)
async def create_reflection(
    data: ReflectionCreate,
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """记录任务前/中/后反思并返回确定性反馈；不写掌握度。"""
    return await LearningReflectionService().create(db, user["id"], data)


@router.get("/learning/reflections", response_model=ReflectionList)
async def list_reflections(
    course_id: int = Query(gt=0, lt=2**63),
    run_id: str | None = Query(default=None, max_length=64),
    phase: str | None = Query(default=None, pattern="^(before|during|after)$"),
    limit: int = Query(default=20, ge=1, le=50),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    """本人反思记录；只读，可按任务和阶段筛选。"""
    items = await LearningReflectionService().list(
        db, user["id"], course_id, run_id=run_id, phase=phase, limit=limit,
    )
    return {"course_id": course_id, "items": items, "total": len(items)}

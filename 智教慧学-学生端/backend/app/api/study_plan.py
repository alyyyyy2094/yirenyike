"""课程学情、学习路线与导航接口；计划只读证据并提供导航，不创建任务。"""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_course_status import (
    CourseStatus, CourseStatusRequest, NavigationRequest, NavigationResponse,
    StudyPlanDraftRequest, StudyPlanHistoryResponse, StudyPlanListResponse,
    StudyPlanRead, StudyPlanRevisionProposal, StudyStatusExplainRequest, StudyStatusExplanation,
)
from app.schemas.learning_route_verification import (
    RouteVerificationHint, RouteVerificationHintRequest, RouteVerificationIssueRequest,
    RouteVerificationQuestion, RouteVerificationResult, RouteVerificationSubmitRequest,
)
from app.services.learning_course_status_service import (
    LearningCourseStatusService, LearningStudyPlanService,
    build_explanation_payload,
)
from app.services.learning_plan_revision_service import LearningPlanRevisionService
from app.services.learning_route_verification import LearningRouteVerificationService

router = APIRouter()


@router.post("/courses/status", response_model=CourseStatus)
async def course_status(data: CourseStatusRequest, user=Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """整课学情：按本人证据分类，带采集时间、来源与少量引用；零模型。"""
    return await LearningCourseStatusService().status(db, user["id"], data)


@router.post("/courses/status/explain", response_model=StudyStatusExplanation)
async def explain_course_status(data: StudyStatusExplainRequest,
                                user=Depends(get_current_user),
                                db: AsyncSession = Depends(get_db)):
    """让模型只解释已有学情证据；失败返回 503，不写回评级或掌握度。"""
    status = await LearningCourseStatusService().status(db, user["id"], data)
    payload = build_explanation_payload(status)
    headers = {
        "X-Service-Token": settings.AI_SERVICE_TOKEN,
        "X-Student-ID": str(user["id"]),
    }
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=45.0) as client:
            response = await client.post(
                f"{settings.AI_SERVICE_URL}/analysis/study-status/explain",
                json=payload, headers=headers,
            )
            if response.status_code != 200 or len(response.content) > 20_000:
                raise ValueError("AI 解释响应不可用")
            body = response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "AI 解释暂不可用，请保留规则结论") from None
    explanation = str(body.get("explanation") or "").strip()
    if not explanation:
        raise HTTPException(503, "AI 解释暂不可用，请稍后重试")
    return StudyStatusExplanation(
        explanation=explanation[:4000],
        model=str(body.get("model") or ""),
        read_only=True,
    )


@router.post("/navigation/resolve", response_model=NavigationResponse)
async def resolve_navigation(data: NavigationRequest, user=Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    """章节/小节导航：只返回身份、建议与已匹配任务，不创建任务、不自动换节。"""
    return await LearningCourseStatusService().navigation(db, user["id"], data)


@router.post("/study-plans/draft", response_model=StudyPlanRead)
async def create_study_plan_draft(data: StudyPlanDraftRequest, user=Depends(get_current_user),
                                  db: AsyncSession = Depends(get_db)):
    """按当前学情生成确定性路线草案；保存草案，不创建学习任务。"""
    return await LearningStudyPlanService().draft(db, user["id"], data)


@router.post("/study-plans/{plan_id}/confirm", response_model=StudyPlanRead)
async def confirm_study_plan(plan_id: int, user=Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    """确认草案为当前路线；旧 active 版本保留为 superseded。"""
    return await LearningStudyPlanService().confirm(db, user["id"], plan_id)


@router.get("/study-plans/current", response_model=StudyPlanListResponse)
async def current_study_plan(course_id: int = Query(gt=0, lt=2**63),
                             user=Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    """读取当前已确认路线及最新草案；按现证据重算进展，不写任务。"""
    return await LearningStudyPlanService().current(db, user["id"], int(course_id))


@router.get("/study-plans/history", response_model=StudyPlanHistoryResponse)
async def study_plan_history(course_id: int = Query(gt=0, lt=2**63),
                             limit: int = Query(default=20, ge=1, le=50),
                             user=Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    """路线版本历史与相邻版本差异；只读，不改变当前路线。"""
    return await LearningStudyPlanService().history(db, user["id"], int(course_id), limit)


@router.get("/study-plans/revision-proposal", response_model=StudyPlanRevisionProposal)
async def study_plan_revision_proposal(course_id: int = Query(gt=0, lt=2**63),
                                       user=Depends(get_current_user),
                                       db: AsyncSession = Depends(get_db)):
    """按当前学情提议路线修订；只读，不建任务、不改计划。"""
    return await LearningPlanRevisionService().propose(db, user["id"], int(course_id))


@router.post("/study-plans/{plan_id}/verification", response_model=RouteVerificationQuestion)
async def issue_study_plan_verification(plan_id: int, data: RouteVerificationIssueRequest,
                                         user=Depends(get_current_user),
                                         db: AsyncSession = Depends(get_db)):
    """「我会了，先考我」：为路线步骤挑一道未见短题，不判分、不写掌握度。"""
    return await LearningRouteVerificationService().issue(db, user["id"], plan_id, data)


@router.post(
    "/study-plans/{plan_id}/verification/{verification_id}/hint",
    response_model=RouteVerificationHint,
)
async def hint_study_plan_verification(plan_id: int, verification_id: str,
                                        data: RouteVerificationHintRequest,
                                        user=Depends(get_current_user),
                                        db: AsyncSession = Depends(get_db)):
    """取一次提示；使用后本次不能算独立通过。"""
    return await LearningRouteVerificationService().hint(
        db, user["id"], plan_id, verification_id, data,
    )


@router.post(
    "/study-plans/{plan_id}/verification/{verification_id}/submit",
    response_model=RouteVerificationResult,
)
async def submit_study_plan_verification(plan_id: int, verification_id: str,
                                          data: RouteVerificationSubmitRequest,
                                          user=Depends(get_current_user),
                                          db: AsyncSession = Depends(get_db)):
    """提交短题；独立通过只追加一种题形证据，达到原标准才生成调整草案。"""
    return await LearningRouteVerificationService().submit(
        db, user["id"], plan_id, verification_id, data,
    )


@router.get("/study-plans/{plan_id}", response_model=StudyPlanRead)
async def read_study_plan(plan_id: int, user=Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """读取本人指定路线版本；只读、零模型。"""
    return await LearningStudyPlanService().read(db, user["id"], plan_id)


@router.post("/study-plans/{plan_id}/archive", response_model=StudyPlanRead)
async def archive_study_plan(plan_id: int, user=Depends(get_current_user),
                             db: AsyncSession = Depends(get_db)):
    """归档旧草案；当前使用中的路线需先确认新草案。"""
    return await LearningStudyPlanService().archive(db, user["id"], plan_id)


@router.post("/study-plans/{plan_id}/end", response_model=StudyPlanRead)
async def end_study_plan(plan_id: int, user=Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    """结束当前使用中的路线；版本保留在历史中。"""
    return await LearningStudyPlanService().end(db, user["id"], plan_id)

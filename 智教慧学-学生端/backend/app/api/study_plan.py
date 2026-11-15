"""课程学情、学习路线与导航接口；计划只读证据并提供导航，不创建任务。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_course_status import (
    CourseStatus, CourseStatusRequest, NavigationRequest, NavigationResponse,
    StudyPlanDraftRequest, StudyPlanListResponse, StudyPlanRead,
)
from app.services.learning_course_status_service import (
    LearningCourseStatusService, LearningStudyPlanService,
)

router = APIRouter()


@router.post("/courses/status", response_model=CourseStatus)
async def course_status(data: CourseStatusRequest, user=Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """整课学情：按本人证据分类，带采集时间、来源与少量引用；零模型。"""
    return await LearningCourseStatusService().status(db, user["id"], data)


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

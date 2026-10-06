"""学习管理路由"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user_optional, get_current_user
from app.schemas.learning import (
    MasteryBatchRequest, MasteryBatchResponse,
    StudentCourseMasteryCreate, StudentCourseMasteryResponse,
    StudentKnowledgeMasteryCreate, StudentKnowledgeMasteryResponse,
)
from app.services.learning_service import LearningService
from app.services.mastery_service import MasteryService

router = APIRouter()


@router.get("/progress")
async def get_learning_progress(
    current_user: dict = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    stu_id = current_user.get("id")
    service = LearningService()
    course_mastery = await service.get_student_course_mastery(stu_id, db)
    knowledge_mastery = await service.get_student_knowledge_mastery(stu_id, db)
    return {"course_mastery": course_mastery, "knowledge_mastery": knowledge_mastery}


@router.get("/dashboard-progress")
async def get_dashboard_progress(
    current_user: dict = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    """
    Return course_process for each course of the current student.
    Format: { course_id: course_process, ... }
    course_process is null-safe, returns 0.
    """
    stu_id = current_user.get("id")
    service = LearningService()
    course_masteries = await service.get_student_course_mastery(stu_id, db)
    return {str(m.course_id): m.course_process if m.course_process is not None else 0.0 for m in course_masteries}


@router.post("/mastery/course", response_model=StudentCourseMasteryResponse)
async def set_course_mastery(
    data: StudentCourseMasteryCreate,
    current_user: dict = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    stu_id = current_user.get("id")
    service = LearningService()
    return await service.set_course_mastery(stu_id, data, db)


@router.post("/mastery/knowledge", response_model=StudentKnowledgeMasteryResponse)
async def set_knowledge_mastery(
    data: StudentKnowledgeMasteryCreate,
    current_user: dict = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    stu_id = current_user.get("id")
    service = LearningService()
    return await service.set_knowledge_mastery(stu_id, data, db)


@router.get("/mastery/hierarchy")
async def get_mastery_hierarchy(
    course_id: int = Query(..., description="学科 ID"),
    current_user: dict = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
):
    """获取某学科下学生的掌握度层级树（学科→章节→小节→知识点）。

    掌握度由做题记录自动聚合：
    - 知识点掌握度：做题时更新（客观题 5/0 分，主观题按得分映射，加权平均）
    - 小节掌握度 = 该小节下所有知识点掌握度的平均值
    - 章节掌握度 = 该章节下所有小节掌握度的平均值
    - 学科掌握度 = 该学科下所有知识点掌握度的平均值
    """
    stu_id = current_user.get("id")
    service = MasteryService()
    return await service.get_mastery_hierarchy(stu_id, course_id, db)


@router.post("/mastery/batch", response_model=MasteryBatchResponse)
async def get_mastery_batch(
    data: MasteryBatchRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """批量查询节点掌握度：{节点名: 掌握度 0~1} + 做题次数（P0 轻量通道）。

    - 仅返回**有做题记录**的节点：未传 node_names 时返回该课程全部有记录节点，
      传入时按名单过滤，空列表返回空结果；零作答的手工设置行不算已评估；
    - "未学过"（无记录）与"学过得 0 分"靠是否出现在 masteries 中区分——
      图谱染色的灰档、AI 读者画像的"未接触"标注都依赖这一区分；
    - 只查表不做层级聚合，章节/小节聚合值走 /mastery/hierarchy。
    - 必须登录，只读取登录学生；node_states 额外透出 UID、答对次数及档位。
    """
    stu_id = current_user.get("id")
    service = MasteryService()
    return await service.get_mastery_batch(stu_id, data.course_id, data.node_names, db)

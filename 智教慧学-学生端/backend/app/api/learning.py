"""学习管理路由"""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning import (
    MasteryBatchRequest, MasteryBatchResponse,
)
from app.schemas.learning_evidence_out import LearningProgress, MasteryEvidence
from app.schemas.learning_gateway_out import DynamicJSON
from app.schemas.learning_receipt_out import LearningReceiptRead
from app.services.learning_service import LearningService
from app.services.mastery_service import MasteryService
from app.services.graph_snapshot import GraphUnavailable
from app.services.learning_receipt_service import LearningReceiptService
from app.schemas.learning_run import RunBody
from app.schemas.learning_process import (
    ProcessEventBatchRequest,
    ProcessEventBatchResponse,
    ProcessSummaryResponse,
)
from app.services.learning_process_service import LearningProcessService

router = APIRouter()
ReceiptPath = Annotated[str, Path(min_length=8, max_length=100, pattern=r"^[a-zA-Z0-9._:-]+$")]


@router.get("/receipts/{request_id}", response_model=LearningReceiptRead)
async def get_learning_receipt(request_id: ReceiptPath, response: Response,
                               user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    return await LearningReceiptService().read(db, user["id"], request_id)


@router.post("/receipts/{request_id}/recover")
async def recover_learning_receipt(request_id: ReceiptPath, response: Response, data: RunBody,
                                   user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    return await LearningReceiptService().recover(db, user["id"], request_id)


@router.get("/mastery/evidence", response_model=MasteryEvidence)
async def mastery_evidence(response: Response, course_id: int = Query(gt=0, lt=2**63),
                           node_uid: str = Query(min_length=1, max_length=160), limit: int = Query(20, ge=1, le=50),
                           user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services.mastery_evidence import read_mastery_evidence
    response.headers["Cache-Control"] = "private, no-store"
    return await read_mastery_evidence(db, user["id"], course_id, node_uid, limit)


@router.get("/progress", response_model=LearningProgress)
async def get_learning_progress(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stu_id = current_user.get("id")
    service = LearningService()
    course_mastery = await service.get_student_course_mastery(stu_id, db)
    knowledge_mastery = await service.get_student_knowledge_mastery(stu_id, db)
    return {"course_mastery": course_mastery, "knowledge_mastery": knowledge_mastery}


@router.get("/dashboard-progress", response_model=dict[str, float])
async def get_dashboard_progress(
    current_user: dict = Depends(get_current_user),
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


@router.get("/mastery/hierarchy", response_model=DynamicJSON)
async def get_mastery_hierarchy(
    course_id: int = Query(..., description="学科 ID"),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """获取某学科下学生的掌握度层级树（学科→章节→小节→知识点）。

    掌握度由做题记录自动聚合：
    - 知识点掌握度：做题时更新（客观题 5/0 分，主观题按得分映射，加权平均）
    - 小节/章节掌握度 = 子树内唯一知识点（含虚拟叶章）的平均值
    - 学科掌握度 = 所有章子树与未挂接知识点的唯一学习单元平均值
    - unassigned_knowledge_points保留未进入章树的唯一知识点，不伪造章或包含边
    - 多父挂接保留展示，汇总按名字去重；未学单元计0
    """
    stu_id = current_user.get("id")
    service = MasteryService()
    try:
        return await service.get_mastery_hierarchy(stu_id, course_id, db)
    except GraphUnavailable:
        # 图谱服务不可用时返回 503（可重试），而不是把故障渲染成 0 掌握度。
        raise HTTPException(status_code=503, detail="知识图谱服务暂不可用，掌握度暂不可计算，请稍后重试")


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


@router.post("/process-events", response_model=ProcessEventBatchResponse)
async def submit_process_events(
    data: ProcessEventBatchRequest,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """学习过程事件批量上报：白名单校验、client_event_id 幂等；失败安静丢弃。"""
    return await LearningProcessService().submit_events(current_user["id"], db, data.events)


@router.get("/process-summary", response_model=ProcessSummaryResponse)
async def get_process_summary(
    course_id: int | None = Query(default=None, gt=0, lt=2**63),
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """本人过程事件只读汇总：只返回计数与最近时间，不返回原话/payload。"""
    return await LearningProcessService().summary(current_user["id"], db, course_id)

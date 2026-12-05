"""结构操作交互题路由 — 过程性知识载体（M1 栈/队列 + M2 链表 + M3 树遍历/账本闭环）。

全部严格学生认证（get_current_user）。判分为纯规则状态机（operation_service，
零 LLM）：提交时后端对全操作序列复算，结果以后端为准。账本闭环（M3）：
做对按客观题口径入掌握度；错步只产出卡点候选返回前端，确认制——学生点
「记入」才走既有 POST /stuck-points 落库。AI 只做题源：generate 出草稿
（backend 校验器把关，不合格明牌淘汰），ingest 确认制落库（服务端二次校验）。
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.schemas.learning_receipt import ReceiptKey, WriteReceiptOut, require_write_receipt
from app.services.learning_receipt_service import LearningReceiptService
from app.services.operation_service import OperationService

router = APIRouter()


class OperationQuestionOut(BaseModel):
    id: int
    course_id: Optional[int] = None
    structure_type: str
    title: str
    # 题面陈述（模拟执行型：明示完整操作序列/目标，照题面执行零猜测）
    description: Optional[str] = None
    initial_state: dict
    # 随题下发（前端即时反馈必需；单人自用无防作弊需求，拍板记录四）
    expected_ops: list[dict]
    values_pool: list[str]
    hint: Optional[str] = None
    difficulty: int
    kg_node_name: Optional[str] = None


class OperationListResponse(BaseModel):
    questions: list[OperationQuestionOut]


class OperationStatusResponse(BaseModel):
    total: int
    right: int
    wrong: int
    untouched: int
    per_question: dict[str, str]


class OperationSubmitRequest(BaseModel):
    actions: list[dict] = Field(min_length=1, max_length=200,
                                description="全量点击序列（含错步重试），按点击时序")


class OperationStepResult(BaseModel):
    step_idx: int
    expected: dict
    ok: bool
    attempts: int
    error: Optional[str] = None


class StuckCandidateOut(BaseModel):
    kg_id: Optional[int] = None
    kg_node_uid: Optional[str] = None
    """错步卡点候选（确认制）：前端点「记入」才走 POST /stuck-points 落库。"""
    kg_node_name: Optional[str] = None
    description: str
    evidence: Optional[str] = None
    source: Literal["operation"] = "operation"


class OperationSubmitResponse(BaseModel):
    record_id: int
    is_correct: bool
    perfect: bool
    first_wrong_idx: Optional[int] = None
    steps: list[OperationStepResult]
    overflow_actions: list[str] = []
    final_state: dict
    mastery_recorded: bool = False
    stuck_candidates: list[StuckCandidateOut] = []
    receipt: WriteReceiptOut | None = None


class OperationDraftOut(BaseModel):
    """AI 出题草稿（不入库；确认制由前端勾选 + ingest 二次校验承载）。"""
    title: str
    # 题面陈述（模拟执行型：明示完整操作序列/目标，消除"猜下一步"歧义）
    description: Optional[str] = None
    structure_type: str
    initial_state: dict
    expected_ops: list[dict]
    values_pool: Optional[list[str]] = None
    hint: Optional[str] = None
    difficulty: int = 2
    kg_node_name: Optional[str] = None


class OperationGenerateRequest(BaseModel):
    structure_type: Literal["linked_list", "tree_traversal"]
    count: int = Field(default=3, ge=1, le=5)


class OperationGenerateResponse(BaseModel):
    drafts: list[OperationDraftOut]
    skipped: int = 0
    invalid_reasons: list[str] = []


class OperationIngestRequest(BaseModel):
    drafts: list[dict] = Field(min_length=1, max_length=10,
                               description="勾选确认的草稿（服务端再过一遍校验器）")


class OperationIngestResponse(BaseModel):
    inserted: int
    ids: list[int] = []
    skipped: int = 0


@router.get("/questions", response_model=OperationListResponse)
async def list_questions(user: dict = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    return {"questions": await OperationService().list_questions(db)}


@router.get("/status", response_model=OperationStatusResponse)
async def status(user: dict = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return await OperationService().status(user["id"], db)


@router.post("/questions/{question_id}/submit", response_model=OperationSubmitResponse, response_model_exclude_unset=True)
async def submit(question_id: int, data: OperationSubmitRequest,
                 user: dict = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db), request_id: ReceiptKey = None):
    request_id = require_write_receipt(request_id)
    try:
        if request_id is not None:
            async def execute(session):
                result = await OperationService().submit(
                    user["id"], question_id, data.actions, session, commit=False)
                effects = dict(answer_saved="success", grading="success",
                               mastery="success" if result["mastery_recorded"] else "not_applicable",
                               review="not_applicable", plan="not_applicable", task_progress="not_applicable")
                return result, effects

            outcome = await LearningReceiptService().atomic(
                db, user["id"], request_id, "operation", dict(question_id=question_id, actions=data.actions), execute)
            return {**outcome["result"], "receipt": outcome["receipt"]}
        return await OperationService().submit(user["id"], question_id, data.actions, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/questions/generate", response_model=OperationGenerateResponse)
async def generate_questions(data: OperationGenerateRequest,
                             user: dict = Depends(get_current_user)):
    """AI 出题草稿（确认制第一步：草稿不入库；LLM 生成约需 1~2 分钟，前端明牌）。"""
    try:
        return await OperationService().generate_drafts(data.structure_type, data.count)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/questions/ingest", response_model=OperationIngestResponse)
async def ingest_questions(data: OperationIngestRequest,
                           user: dict = Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    """草稿确认入库（确认制第二步：服务端再过校验器，防直灌坏题）。"""
    try:
        return await OperationService().ingest_drafts(data.drafts, db)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

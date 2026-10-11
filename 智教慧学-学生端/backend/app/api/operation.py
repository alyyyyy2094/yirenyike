"""结构操作交互题路由 — 过程性知识载体 M1（栈/队列）。

全部严格学生认证（get_current_user）。判分为纯规则状态机（operation_service，
零 LLM）：提交时后端对全操作序列复算，结果以后端为准。M1 不做掌握度入账
与卡点落库（M3 范围），submit 只复算 + 落 operation_records。
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.services.operation_service import OperationService

router = APIRouter()


class OperationQuestionOut(BaseModel):
    id: int
    course_id: Optional[int] = None
    structure_type: str
    title: str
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


class OperationSubmitResponse(BaseModel):
    record_id: int
    is_correct: bool
    perfect: bool
    first_wrong_idx: Optional[int] = None
    steps: list[OperationStepResult]
    overflow_actions: list[str] = []
    final_state: dict


@router.get("/questions", response_model=OperationListResponse)
async def list_questions(user: dict = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    return {"questions": await OperationService().list_questions(db)}


@router.get("/status", response_model=OperationStatusResponse)
async def status(user: dict = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    return await OperationService().status(user["id"], db)


@router.post("/questions/{question_id}/submit", response_model=OperationSubmitResponse)
async def submit(question_id: int, data: OperationSubmitRequest,
                 user: dict = Depends(get_current_user),
                 db: AsyncSession = Depends(get_db)):
    try:
        return await OperationService().submit(user["id"], question_id, data.actions, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

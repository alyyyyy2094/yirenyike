"""结构操作题 AI 出题端点 — LLM 产草稿（确认制语义与硬校验由 backend 承载）

无状态：不落库不缓存，失败安静降级空列表（调用方明牌"生成失败可重试"）。
消费者：backend POST /operation/questions/generate（转发后逐题过状态机校验器）。
"""
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.question_gen.operation_generator import generate_operation_questions

router = APIRouter()


class OperationGenRequest(BaseModel):
    structure_type: Literal["linked_list", "tree_traversal"]
    count: int = Field(default=3, ge=1, le=5, description="目标题数（backend 校验淘汰后可能少于该值）")


@router.post("/generate")
async def generate_operation_drafts(data: OperationGenRequest):
    drafts = await generate_operation_questions(data.structure_type, data.count)
    return {"drafts": drafts}

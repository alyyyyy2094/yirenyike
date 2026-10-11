"""共用 AI 出题端点 — 内容 → 题目草稿（确认制语义由 backend/前端承载）

无状态：不落库不缓存，失败安静降级空列表（调用方明牌"生成失败可重试"）。
消费者：视频笔记出题（首个）、题库覆盖缺口补题（后续共用）。
"""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.question_gen.generator import generate_questions

router = APIRouter()


class QuestionGenRequest(BaseModel):
    content: str = Field(min_length=50, max_length=50000, description="教材/笔记切片等学习内容")
    count: int = Field(default=5, ge=1, le=8, description="目标题数（净化淘汰后可能少于该值）")


@router.post("/generate")
async def generate_question_drafts(data: QuestionGenRequest):
    questions = await generate_questions(data.content, data.count)
    return {"questions": questions}

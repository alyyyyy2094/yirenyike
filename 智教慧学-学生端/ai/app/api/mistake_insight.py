"""错题共性误区归纳路由 —— 当前错题明细 → 按知识点的共性误区与补救建议

软证据纪律：只产出展示层文本，不落库、不进掌握度账本。
"""

import logging

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agent.mistake_insight_agent import analyze_mistake_insight

logger = logging.getLogger(__name__)

router = APIRouter()


class WrongQuestionDetail(BaseModel):
    node_name: str = Field(default="", description="知识点名（未关联为空串）")
    question_type: str = Field(default="unknown")
    question_description: str = Field(default="", description="题干（网关已截断）")
    stu_answer: str = Field(default="", description="学生最后一次作答（网关已截断）")
    question_answer: str = Field(default="", description="标准答案（网关已截断）")


class MistakeInsightRequest(BaseModel):
    wrong_questions: list[WrongQuestionDetail] = Field(..., description="当前错题明细")


@router.post("/mistake_insight")
async def mistake_insight(req: MistakeInsightRequest):
    """按知识点归纳当前错题的共性误区与补救建议"""
    insights = await analyze_mistake_insight([q.model_dump() for q in req.wrong_questions])
    return {"insights": insights}

"""卡点提炼路由 —— 做题问答会话 → 候选卡点（确认制：候选不落库，用户确认后走 /api/stuck-points 入库）"""

import logging

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agent.stuck_extract_agent import extract_stuck_points

logger = logging.getLogger(__name__)

router = APIRouter()


class StuckTurn(BaseModel):
    role: str = Field(..., description="user | assistant")
    content: str


class StuckExtractRequest(BaseModel):
    question_context: str = Field(default="", description="题目上下文（题干/选项/作答与判分状态）")
    chat_history: list[StuckTurn] = Field(..., description="题目问答对话")
    existing_points: list[str] = Field(default_factory=list, description="该知识点已有未解决卡点（防重复提炼）")


@router.post("/stuck_extract")
async def stuck_extract(req: StuckExtractRequest):
    """从做题问答会话提炼候选卡点

    只产出候选（description/evidence），不落库——确认制，入库由用户在
    前端确认后调用 backend POST /api/stuck-points 完成。
    """
    points = await extract_stuck_points(
        req.question_context,
        [turn.model_dump() for turn in req.chat_history],
        req.existing_points,
    )
    return {"stuck_points": points}

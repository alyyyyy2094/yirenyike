"""卡点归并路由 —— 同知识点多条 open 卡点 → 归并建议（确认制：不落库）"""

import logging

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agent.stuck_distill_agent import distill_stuck_points

logger = logging.getLogger(__name__)

router = APIRouter()


class StuckCard(BaseModel):
    description: str
    evidence: str = ""


class StuckDistillGroup(BaseModel):
    kg_node_name: str
    cards: list[StuckCard] = Field(..., min_length=2, description="同知识点 ≥2 条的卡点组")


class StuckDistillRequest(BaseModel):
    groups: list[StuckDistillGroup]


@router.post("/stuck_distill")
async def stuck_distill(req: StuckDistillRequest):
    """归并同知识点多条卡点——只产出归并建议，用户确认后由 backend 执行（旧条目 resolved + 新建归并条目）"""
    merged = await distill_stuck_points([g.model_dump() for g in req.groups])
    return {"merged": merged}

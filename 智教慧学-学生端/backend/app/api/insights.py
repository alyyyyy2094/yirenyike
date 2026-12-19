"""学习洞察路由 — 学习日历 / 周报 / 学习时长埋点（纵向触达 + time-on-task）。

全部严格学生认证（get_current_user），身份来自登录、不接受指定其他学生。
纯只读聚合零 LLM；时长口径见 insights_service/study_time 模型注释与立项拍板记录
（页面可见时长近似；服务端 clamp ≤3600s；非法项安静跳过）。
"""
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user
from app.services.insights_service import InsightsService

router = APIRouter()


class CalendarDay(BaseModel):
    date: str
    answered: int
    correct: int
    minutes: int


class LearningCalendarResponse(BaseModel):
    start_date: str
    today: str
    days: list[CalendarDay]
    streak: int


class WeekStats(BaseModel):
    answered: int
    correct: int
    mastered_nodes: int
    stuck_resolved: int
    review_done: int
    minutes: int


class WeeklyReportResponse(BaseModel):
    week_start: str
    this_week: WeekStats
    last_week: WeekStats


class TimeLogItem(BaseModel):
    scene: str = Field(description="practice/review/knowledge（白名单外安静跳过）")
    duration_seconds: int = Field(ge=0, le=3600, description="服务端第二闸：单段 clamp ≤3600s")
    started_at: datetime
    ended_at: datetime
    meta: Optional[dict] = None
    question_id: Optional[int] = None
    effective_seconds: Optional[int] = None
    effective_capped: bool = False


class TimeLogBatchRequest(BaseModel):
    logs: list[TimeLogItem] = Field(min_length=1, max_length=50)


@router.get("/learning/calendar", response_model=LearningCalendarResponse)
async def learning_calendar(weeks: int = Query(default=26, ge=1, le=53),
                            user: dict = Depends(get_current_user),
                            db: AsyncSession = Depends(get_db)):
    return await InsightsService().calendar(user["id"], db, weeks)


@router.get("/learning/weekly", response_model=WeeklyReportResponse)
async def learning_weekly(offset: int = Query(default=0, ge=0, le=52),
                          user: dict = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    return await InsightsService().weekly(user["id"], db, offset)


@router.post("/learning/time-log")
async def submit_time_log(data: TimeLogBatchRequest,
                          user: dict = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """学习时长批量上报（合批 + 页面卸载 keepalive 两通道）。

    非法项（scene 白名单外等）安静跳过不报错——上报是非关键路径，
    客户端失败也安静丢弃，两端都不让它影响学习主链路。
    """
    recorded = await InsightsService().record_time(user["id"], db, [item.model_dump() for item in data.logs])
    return {"recorded": recorded}

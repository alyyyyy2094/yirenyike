"""学习洞察路由 — 学习日历 / 周报（纵向触达）。

全部严格学生认证（get_current_user），身份来自登录、不接受指定其他学生。
纯只读聚合零 LLM；口径见 insights_service 模块注释与立项拍板记录。
"""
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


class WeeklyReportResponse(BaseModel):
    week_start: str
    this_week: WeekStats
    last_week: WeekStats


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

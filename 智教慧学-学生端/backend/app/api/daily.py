"""每日触达路由 — 每日画像 / 每日一题（STATUS 已知问题 1 收口）

- GET /api/daily/today：严格学生认证，当日行缺失时惰性生成（幂等）；
- POST /api/internal/daily/refresh：ai 定时任务预热入口，共享服务令牌校验，
  非学生 token，不暴露任何学生数据。
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, verify_service_token
from app.schemas.learning_gateway_out import DailyToday
from app.services.daily_service import DailyService

router = APIRouter()


@router.get("/daily/today", response_model=DailyToday)
async def get_daily_today(
    user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """当日画像快照 + 每日一题（含实时做题状态）"""
    return await DailyService().get_today(int(user["id"]), db)


@router.post("/internal/daily/refresh")
async def refresh_daily(
    _: None = Depends(verify_service_token),
    db: AsyncSession = Depends(get_db),
):
    """定时任务预热：为全部学生生成当日画像与每日一题（幂等，可重复调用）"""
    return await DailyService().refresh_all(db)

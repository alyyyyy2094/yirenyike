"""每日触达路由 — 每日画像 / 每日一题（STATUS 已知问题 1 收口）

- GET /api/daily/today：严格学生认证，当日行缺失时惰性生成（幂等）；
- POST /api/internal/daily/refresh：ai 定时任务预热入口，共享服务令牌校验，
  非学生 token，不暴露任何学生数据。
"""
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.services.daily_service import DailyService

router = APIRouter()


async def verify_service_token(x_service_token: str = Header(default="")):
    """服务间认证：与 ai 侧 SERVICE_TOKEN 共享密钥（backend → ai 同款反向）"""
    if x_service_token != settings.SERVICE_TOKEN:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的服务令牌")


@router.get("/daily/today")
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

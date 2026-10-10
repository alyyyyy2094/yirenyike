"""每日用户画像更新任务 — 每日触达定时任务（STATUS 已知问题 1 收口）

计算与存储都在 backend（掌握度账本/题库在其 PG）：本任务只做预热触发，
HTTP 调 backend 内部刷新端点（共享服务令牌）；当日行缺失时 backend 的
GET /api/daily/today 也会惰性生成，本机凌晨不开机不穿帮。
"""

import logging

import httpx

from app.config import settings
from app.tasks.registry import scheduled_task

logger = logging.getLogger(__name__)


async def trigger_backend_refresh(task_name: str) -> None:
    """调 backend 内部刷新端点（幂等）；失败告警不抛栈（次日定时重试 + 惰性兜底）"""
    if not settings.BACKEND_URL:
        logger.warning("[DailyDigest] %s 跳过：BACKEND_URL 未配置", task_name)
        return
    try:
        # trust_env=False：绕过系统代理对 localhost 的劫持（与 LLM 客户端治本同款）
        async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
            resp = await client.post(
                f"{settings.BACKEND_URL.rstrip('/')}/api/internal/daily/refresh",
                headers={"X-Service-Token": settings.SERVICE_TOKEN},
            )
            resp.raise_for_status()
            logger.info("[DailyDigest] %s 刷新完成: %s", task_name, resp.text)
    except Exception:
        logger.exception("[DailyDigest] %s 刷新失败（不影响惰性兜底）", task_name)


@scheduled_task("daily_profile", trigger="cron", hour=4, minute=0)
async def update_student_profiles():
    """每天凌晨 4:00 预热生成当日画像快照与每日一题（backend ensure_today 幂等）"""
    await trigger_backend_refresh("daily_profile")

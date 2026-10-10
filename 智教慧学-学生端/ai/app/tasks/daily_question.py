"""每日一题生成任务 — 每日触达定时任务（STATUS 已知问题 1 收口）

与 daily_profile 共用 backend 内部刷新端点（ensure_today 幂等，画像与
一题一并生成）；错开 30 分钟只为时序清晰，先画像后一题不构成依赖。
"""

from app.tasks.daily_profile import trigger_backend_refresh
from app.tasks.registry import scheduled_task


@scheduled_task("daily_question", trigger="cron", hour=4, minute=30)
async def generate_daily_questions():
    """每天凌晨 4:30 预热生成每日一题（backend ensure_today 幂等）"""
    await trigger_backend_refresh("daily_question")

"""学习记忆保留清理计划定时任务。

只调用 backend 生成只读计划并记录告警；不自动删除记忆。
候选超过 0 时写 warning，维护者复核计划后签发审批令牌再执行。
"""
import logging

import httpx

from app.config import settings
from app.tasks.registry import scheduled_task

logger = logging.getLogger(__name__)


@scheduled_task("learning_memory_maintenance", trigger="cron", hour=3, minute=30)
async def plan_learning_memory_cleanup() -> None:
    if not settings.LEARNING_MEMORY_MAINTENANCE_ENABLED:
        logger.info("[LearningMemoryMaintenance] 已关闭，跳过")
        return
    if not settings.BACKEND_URL or not settings.SERVICE_TOKEN:
        logger.warning("[LearningMemoryMaintenance] 跳过：BACKEND_URL 或 SERVICE_TOKEN 未配置")
        return
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=30) as client:
            response = await client.post(
                f"{settings.BACKEND_URL.rstrip('/')}/api/internal/learning-memory/maintenance/plan",
                headers={"X-Service-Token": settings.SERVICE_TOKEN},
                json={},
            )
            response.raise_for_status()
            plan = response.json()
        summary = plan.get("summary") or {}
        logger.info(
            "[LearningMemoryMaintenance] 计划 %s 生成：total=%s soft_delete=%s purge=%s expires=%s",
            plan.get("plan_id"), summary.get("total"), summary.get("soft_delete"),
            summary.get("purge"), plan.get("expires_at"),
        )
        if summary.get("total"):
            logger.warning(
                "[LearningMemoryMaintenance] 有 %s 条 evidence 进入清理候选，需维护者审批后执行",
                summary["total"],
            )
    except Exception:
        logger.exception("[LearningMemoryMaintenance] 生成计划失败；不自动清理，等待下次重试")

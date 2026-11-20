"""教学运行时 P3 后台恢复扫描。

每轮用独立数据库会话领取 `accepted` 或租约过期的 `running` 回合；多进程/多实例
依靠 `learning_workspace_contexts` 与 `learning_turns` 的租约字段互斥。
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from app.core.config import settings
from app.core.database import async_session
from app.services.teaching_runtime.p4 import build_teaching_runtime

logger = logging.getLogger(__name__)


async def recovery_forever() -> None:
    while True:
        try:
            async with async_session() as db:
                recovered = await build_teaching_runtime(db).recover_once(limit=10)
            if recovered:
                logger.info("teaching_runtime_recovered turns=%s", ",".join(recovered))
        except asyncio.CancelledError:
            raise
        except Exception:  # 单轮失败不能杀死恢复循环
            logger.exception("teaching_runtime_recovery_failed")
        await asyncio.sleep(settings.TEACHING_RUNTIME_WORKER_INTERVAL_SECONDS)


async def start_recovery_task() -> asyncio.Task | None:
    if not settings.TEACHING_RUNTIME_WORKER_ENABLED:
        return None
    return asyncio.create_task(recovery_forever(), name="teaching-runtime-recovery")


async def stop_recovery_task(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task

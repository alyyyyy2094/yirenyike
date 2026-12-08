"""教学运行时 P3 后台恢复扫描。

每轮用独立数据库会话领取 `accepted` 或租约过期的 `running` 回合；多进程/多实例
依靠 `learning_workspace_contexts` 与 `learning_turns` 的租约字段互斥。

P8 起按回合受理时记录的 `_runtime_version` 选择运行时，避免灰度切换后
后台恢复把手里的 P3 回合误交给 P4/P5 图。
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from app.core.config import settings
from app.core.database import async_session
from app.models.teaching_runtime import LearningTurn
from app.services.teaching_runtime.factory import build_teaching_runtime
from app.services.teaching_runtime.rollout import VERSION_P3, runtime_version_for_turn

logger = logging.getLogger(__name__)


async def _recover_once() -> list[str]:
    async with async_session() as db:
        turn_ids = await build_teaching_runtime(db, runtime_version=VERSION_P3).recoverable_turns(limit=10)
    recovered: list[str] = []
    for turn_id in turn_ids:
        async with async_session() as db:
            turn = await db.get(LearningTurn, turn_id)
            if turn is None:
                continue
            version = runtime_version_for_turn(turn)
            result = await build_teaching_runtime(db, runtime_version=version).run_turn(turn_id)
            if result is not None:
                recovered.append(turn_id)
    return recovered


async def recovery_forever() -> None:
    while True:
        try:
            recovered = await _recover_once()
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

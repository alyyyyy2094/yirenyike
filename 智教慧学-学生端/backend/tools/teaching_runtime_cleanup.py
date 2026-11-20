"""教学运行时 P3 保留策略清理工具。

只清理 `learning_events`/`learning_turns`/`learning_executions` 的过期运行数据，
不触碰正式学习账本。建议由部署侧定时任务调用，先在隔离库演练。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import async_session
from app.services.teaching_runtime.p3.runtime import TeachingRuntime


async def main() -> None:
    parser = argparse.ArgumentParser(description="清理教学运行时过期事件与已删除回合")
    parser.add_argument("--event-retention-days", type=int, default=None)
    parser.add_argument("--turn-retention-days", type=int, default=None)
    args = parser.parse_args()
    async with async_session() as db:
        result = await TeachingRuntime(db).cleanup(
            event_retention_days=args.event_retention_days,
            turn_retention_days=args.turn_retention_days,
        )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())

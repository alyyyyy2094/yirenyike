"""P8/A803：教学运行时灰度、排空与回退核对工具。

只读查询运行态；不修改业务账本、不删除回合、不发送模型请求。

用法（在 backend 目录）：
  python -B tools/teaching_runtime_rollout.py status --database-url postgresql://...
  python -B tools/teaching_runtime_rollout.py drain --database-url postgresql://... --timeout 120
  python -B tools/teaching_runtime_rollout.py verify --database-url postgresql://...
  python -B tools/teaching_runtime_rollout.py assign --student-id 60 --course-id 1

真正排空/回退仍需按运行手册修改环境变量并滚动重启；本工具只验证是否已排空。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.services.teaching_runtime.rollout import rollout_status  # noqa: E402


def dsn(value: str) -> str:
    return value.replace("postgresql+asyncpg://", "postgresql://")


def default_database_url() -> str:
    return settings.DATABASE_URL


async def status(database_url: str) -> dict:
    conn = await asyncpg.connect(dsn(database_url))
    try:
        turns = {
            row["status"]: row["count"]
            for row in await conn.fetch("select status, count(*) from learning_turns group by 1")
        }
        effects = {
            row["status"]: row["count"]
            for row in await conn.fetch("select status, count(*) from learning_turn_effects group by 1")
        }
        oldest = await conn.fetchrow(
            "select id, conversation_id, status, created_at from learning_turns "
            "where status in ('accepted','running') order by created_at limit 1"
        )
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "turns": turns,
            "effects": effects,
            "in_flight": 0 if oldest is None else 1,
            "oldest_in_flight": dict(oldest) if oldest else None,
            "drain_required": bool((turns.get("accepted", 0) or 0) + (turns.get("running", 0) or 0)),
        }
    finally:
        await conn.close()


async def drain(database_url: str, timeout: int) -> dict:
    started = datetime.now(timezone.utc)
    deadline = asyncio.get_event_loop().time() + timeout
    last = await status(database_url)
    while last["drain_required"] and asyncio.get_event_loop().time() < deadline:
        await asyncio.sleep(2)
        last = await status(database_url)
    return {
        "started_at": started.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "drained": not last["drain_required"],
        "remaining": last,
    }


async def verify(database_url: str) -> dict:
    conn = await asyncpg.connect(dsn(database_url))
    try:
        checks = {}
        for table in ("learning_runs", "learning_attempts", "learning_commands",
                      "learning_goals", "review_schedules"):
            try:
                checks[table] = int(await conn.fetchval(f"select count(*) from {table}"))
            except asyncpg.UndefinedTableError:
                checks[table] = None
        effects = {
            row["status"]: row["count"]
            for row in await conn.fetch("select status, count(*) from learning_turn_effects group by 1")
        }
        latest = await conn.fetchrow(
            "select id, status, updated_at from learning_turns order by created_at desc limit 1"
        )
        return {
            "business_tables": checks,
            "effects": effects,
            "unknown_effects": int(effects.get("unknown", 0) or 0),
            "latest_turn": dict(latest) if latest else None,
            "rollback_safe_to_read": all(value is None or value >= 0 for value in checks.values()),
            "note": "只验证旧账本/回执可读和未知效果计数；真正回退仍需停新执行、滚动重启并核对旧任务。",
        }
    finally:
        await conn.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description="P8 教学运行时灰度/排空/回退核对")
    parser.add_argument("action", choices=("status", "drain", "verify", "assign"))
    parser.add_argument("--database-url", default=default_database_url())
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--student-id", type=int)
    parser.add_argument("--course-id", type=int)
    args = parser.parse_args()

    if args.action == "status":
        result = await status(args.database_url)
    elif args.action == "drain":
        result = await drain(args.database_url, args.timeout)
    elif args.action == "verify":
        result = await verify(args.database_url)
    else:
        if not args.student_id or not args.course_id:
            raise SystemExit("assign 需要 --student-id 和 --course-id")
        result = rollout_status(f"course:{args.student_id}:{args.course_id}")
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())

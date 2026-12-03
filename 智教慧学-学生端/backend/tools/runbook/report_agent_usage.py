"""Agent 调用量与 token 只读报表。

不换算美元费用，不修改预算或学习账本。示例（backend 目录）：
  .venv/Scripts/python.exe tools/runbook/report_agent_usage.py --days 7
  .venv/Scripts/python.exe tools/runbook/report_agent_usage.py --days 30 --student-id 66 \
      --json-out ../tmp/agent-usage.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select

from app.core.database import async_session, engine
from app.models.learning_run import LearningAgentCall
from app.services.learning_agent_usage import summarize_usage


async def _load(args) -> list[dict]:
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=args.days)
    query = select(LearningAgentCall).where(LearningAgentCall.started_at >= since)
    if args.student_id is not None:
        query = query.where(LearningAgentCall.stu_id == args.student_id)
    if args.role:
        query = query.where(LearningAgentCall.role == args.role)
    async with async_session() as db:
        rows = (await db.execute(query)).scalars().all()
    return [
        {
            "started_at": row.started_at,
            "role": row.role,
            "status": row.status,
            "usage": row.usage,
        }
        for row in rows
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent 调用量与 token 只读报表")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--student-id", type=int, default=None)
    parser.add_argument("--role", choices=("planning", "diagnosis", "tutoring"), default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days 必须大于 0")

    engine.echo = False
    report = summarize_usage(asyncio.run(_load(args)), days=args.days)
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    print(text)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

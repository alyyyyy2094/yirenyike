"""从既有记录幂等回填五格能力状态（EP-3）。

只读已有 ExerciseRecord / OperationRecord / ReviewGradeLog；能按 UID 推出来的补齐，
缺 UID 或推不出的留空，不猜不编；重复运行结果一致。

示例（backend 目录）：
  .venv/Scripts/python.exe tools/runbook/backfill_ability_mastery.py --dry-run
  .venv/Scripts/python.exe tools/runbook/backfill_ability_mastery.py --apply
  .venv/Scripts/python.exe tools/runbook/backfill_ability_mastery.py --apply --student-id 66 --course-id 1
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.core.database import async_session, engine
from app.services.ability_mastery_service import AbilityMasteryService

engine.echo = False


async def run(args) -> dict:
    async with async_session() as db:
        report = await AbilityMasteryService().backfill_from_records(
            db, stu_id=args.student_id, course_id=args.course_id, dry_run=not args.apply,
        )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="实际写入；默认只读 dry-run")
    parser.add_argument("--dry-run", action="store_true", help="只读模拟（默认）")
    parser.add_argument("--student-id", type=int, default=None)
    parser.add_argument("--course-id", type=int, default=None)
    parser.add_argument("--json", type=Path, help="输出报告 JSON 路径")
    args = parser.parse_args()
    if args.dry_run:
        args.apply = False
    report = asyncio.run(run(args))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

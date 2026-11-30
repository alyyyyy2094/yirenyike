"""学习记忆保留策略清理（默认 dry-run，必须显式 --apply --yes）。

只处理：
- active evidence 超过保留天数 → 软删除；
- 同一检查点 evidence 超过保留条数 → 保留最新 N 条，其余软删除；
- 已软删除的 evidence 超过保留天数 → 物理清理。

永不自动清理 fact/abstract（包括已删除的 fact/abstract）。正式学习账本、掌握度、弱点、复习不受影响。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import async_session, engine
from app.services.learning_memory_quality import (
    DELETED_RETENTION_DAYS,
    EVIDENCE_RETENTION_DAYS,
    MAX_EVIDENCE_PER_ANCHOR,
    LearningMemoryQualityService,
)

for _logger in ("sqlalchemy.engine", "sqlalchemy.engine.Engine"):
    logging.getLogger(_logger).setLevel(logging.WARNING)
engine.echo = False


async def main() -> int:
    parser = argparse.ArgumentParser(description="学习记忆保留策略清理（默认 dry-run）")
    parser.add_argument("--student-id", type=int, required=True)
    parser.add_argument("--course-id", type=int, required=True)
    parser.add_argument("--evidence-retention-days", type=int, default=EVIDENCE_RETENTION_DAYS)
    parser.add_argument("--max-evidence-per-anchor", type=int, default=MAX_EVIDENCE_PER_ANCHOR)
    parser.add_argument("--deleted-retention-days", type=int, default=DELETED_RETENTION_DAYS)
    parser.add_argument("--apply", action="store_true", help="执行清理；默认只输出候选")
    parser.add_argument("--yes", action="store_true", help="与 --apply 一起确认执行")
    args = parser.parse_args()
    if args.apply and not args.yes:
        parser.error("--apply 必须同时传入 --yes；默认 dry-run")

    async with async_session() as db:
        service = LearningMemoryQualityService()
        candidates = await service.candidates(
            db, args.student_id, args.course_id,
            evidence_retention_days=args.evidence_retention_days,
            max_evidence_per_anchor=args.max_evidence_per_anchor,
            deleted_retention_days=args.deleted_retention_days,
        )
        soft_ids = [item["id"] for item in candidates["soft_delete"]]
        purge_ids = [item["id"] for item in candidates["purge"]]
        applied = None
        if args.apply:
            applied = await service.apply_cleanup(
                db, student=args.student_id, course_id=args.course_id,
                soft_delete_ids=soft_ids, purge_ids=purge_ids,
            )
    result = {
        "student_id": args.student_id,
        "course_id": args.course_id,
        "dry_run": not args.apply,
        "candidates": {
            "old_evidence": candidates["old_evidence"],
            "excess_evidence": candidates["excess_evidence"],
            "deleted_purge": candidates["deleted_purge"],
        },
        "soft_delete_ids": soft_ids[:20],
        "purge_ids": purge_ids[:20],
        "applied": applied,
        "note": candidates["note"],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""学习记忆质量审计（只读）：结构问题、交叉核对、保留候选和人工抽检包。

示例（backend 目录）：
  .venv/Scripts/python.exe tools/audits/audit_learning_memory.py --student-id 66 --course-id 1
  .venv/Scripts/python.exe tools/audits/audit_learning_memory.py --student-id 66 --course-id 1 \
      --json-out ../tmp/memory-quality.json --sample-csv ../tmp/memory-sample.csv

只读：不写记忆、不改掌握度/复习/弱点。人工抽检结果由维护者填写 CSV 的
review_status/reviewer_notes 两列，工具不自动判定教学质量。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.database import async_session, engine
from app.services.learning_memory_quality import (
    DELETED_RETENTION_DAYS,
    EVIDENCE_RETENTION_DAYS,
    MAX_EVIDENCE_PER_ANCHOR,
    SAMPLE_SEED,
    SAMPLE_SIZE,
    LearningMemoryQualityService,
)

for _logger in ("sqlalchemy.engine", "sqlalchemy.engine.Engine"):
    logging.getLogger(_logger).setLevel(logging.WARNING)
engine.echo = False


def _write_sample_csv(path: Path, samples: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "id", "section_uid", "method", "detail_key", "anchor_label", "node_type",
        "confidence", "status", "claim", "evidence_refs", "created_at", "updated_at",
        "review_status", "reviewer_notes",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in samples:
            row = {key: item.get(key) for key in fields if key in item}
            row["evidence_refs"] = "; ".join(item.get("evidence_refs") or [])
            row["review_status"] = ""
            row["reviewer_notes"] = ""
            writer.writerow(row)


async def main() -> int:
    parser = argparse.ArgumentParser(description="学习记忆质量审计（只读）")
    parser.add_argument("--student-id", type=int, required=True)
    parser.add_argument("--course-id", type=int, required=True)
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=SAMPLE_SEED)
    parser.add_argument("--evidence-retention-days", type=int, default=EVIDENCE_RETENTION_DAYS)
    parser.add_argument("--max-evidence-per-anchor", type=int, default=MAX_EVIDENCE_PER_ANCHOR)
    parser.add_argument("--deleted-retention-days", type=int, default=DELETED_RETENTION_DAYS)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--sample-csv", type=Path, default=None)
    args = parser.parse_args()

    async with async_session() as db:
        report = await LearningMemoryQualityService().build(
            db, args.student_id, args.course_id,
            sample_size=args.sample_size, sample_seed=args.seed,
            evidence_retention_days=args.evidence_retention_days,
            max_evidence_per_anchor=args.max_evidence_per_anchor,
            deleted_retention_days=args.deleted_retention_days,
        )

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8",
        )
    if args.sample_csv:
        _write_sample_csv(args.sample_csv, report["samples"])

    summary = {
        "student_id": report["student_id"],
        "course_id": report["course_id"],
        "summary": report["summary"],
        "issue_kinds": sorted({item["kind"] for item in report["issues"]}),
        "cross_check_kinds": sorted({item["kind"] for item in report["cross_checks"]}),
        "cleanup": {
            "old_evidence": report["cleanup"]["old_evidence"],
            "excess_evidence": report["cleanup"]["excess_evidence"],
            "deleted_purge": report["cleanup"]["deleted_purge"],
        },
        "boundary": report["boundary"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""按 2026-11-08 决策共享 10 道已人工核对的单选试卷题。

默认 dry-run，只报告；`--apply` 才把 eligible 行的 `is_public` 置 true。
写库前保存当前可见性备份；内容哈希漂移、题型不符、跨小节或答案体检
非 ok 时拒绝执行，不批量公开其余 84 道未核对试卷题。

用法（backend 目录）：
  .venv/Scripts/python.exe tools/archive/share_reviewed_questions.py
  .venv/Scripts/python.exe tools/archive/share_reviewed_questions.py --apply
  .venv/Scripts/python.exe tools/archive/share_reviewed_questions.py --apply --out _dbbackup/custom.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session  # noqa: E402
from app.models.question import Question  # noqa: E402
from app.services.question_sharing import (  # noqa: E402
    REVIEWED_SHARED_IDS,
    REVIEWED_SHARED_QUESTIONS,
    decision_report,
    question_content_hash,
)


def _default_backup_path() -> Path:
    return Path(__file__).resolve().parents[4] / "_dbbackup" / "question-visibility-before-20261108.json"


async def main() -> int:
    parser = argparse.ArgumentParser(description="按审核清单共享题库题（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="实际写库；缺省只报告")
    parser.add_argument("--out", type=Path, default=None, help="写前备份路径")
    args = parser.parse_args()

    async with async_session() as db:
        rows = (await db.execute(
            select(Question).where(Question.question_id.in_(sorted(REVIEWED_SHARED_IDS)))
            .order_by(Question.question_id)
        )).scalars().all()
        found_ids = {row.question_id for row in rows}
        missing = sorted(REVIEWED_SHARED_IDS - found_ids)
        report = decision_report(rows)

        print(json.dumps({
            "reviewed_ids": sorted(REVIEWED_SHARED_IDS),
            "found": len(rows),
            "missing": missing,
            "report": report,
        }, ensure_ascii=False, indent=2))

        if missing:
            print(f"[error] 缺少审核清单中的题目：{missing}", file=sys.stderr)
            return 1
        blocked = [item for item in report if item["reason"] not in {"eligible", "already_public"}]
        if blocked:
            print(f"[error] 存在不可共享项，拒绝写库：{blocked}", file=sys.stderr)
            return 2

        if not args.apply:
            print("[dry-run] 未写库；加 --apply 执行。")
            return 0

        out = args.out or _default_backup_path()
        out.parent.mkdir(parents=True, exist_ok=True)
        backup = {
            "created_at": "2026-11-08",
            "note": "questions.is_public 写前备份；仅用于本机回滚，不入库",
            "rows": [
                {
                    "question_id": row.question_id,
                    "owner_id": row.owner_id,
                    "is_public": row.is_public,
                    "question_type": row.question_type,
                    "kg_node_name": row.kg_node_name,
                    "content_hash": question_content_hash(
                        row.question_description, row.question_options, row.question_answer
                    ),
                }
                for row in rows
            ],
        }
        out.write_text(json.dumps(backup, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[backup] {out}")

        changed = 0
        for row in rows:
            if not row.is_public:
                row.is_public = True
                changed += 1
        await db.commit()
        print(f"[apply] 共享 {changed} 题；已公开 {changed + sum(1 for item in report if item['reason'] == 'already_public')} 题。")
        return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

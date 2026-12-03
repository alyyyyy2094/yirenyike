# -*- coding: utf-8 -*-
"""汇总 P6 教师审校 CSV 到只读账本（不写业务库，不冒充签核）。

CSV 必填：question_id, decision, reviewer, reviewed_at, notes。
decision 只能是 pass/revise/reject；revise/reject 必须写 notes。
工具只更新 docs/engineering/coverage/p6-teacher-review-ledger-2026-11-22.json，
不会把 teacher_review 改成 ready，也不会改 questions 表。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.learning_reviewed_questions import catalog  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LEDGER = REPO_ROOT / "docs/engineering/coverage/p6-teacher-review-ledger-2026-11-22.json"
DECISIONS = frozenset({"pass", "revise", "reject"})


def _parse_date(value: str) -> str:
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        raise ValueError(f"reviewed_at 不是 ISO 日期：{value!r}") from None


def load_csv(path: Path) -> list[dict]:
    catalog_ids = {row.question_id for row in catalog()}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    errors: list[str] = []
    result: list[dict] = []
    for line, row in enumerate(rows, 2):
        question_id = (row.get("question_id") or "").strip()
        decision = (row.get("decision") or "").strip()
        reviewer = (row.get("reviewer") or "").strip()
        reviewed_at = (row.get("reviewed_at") or "").strip()
        notes = (row.get("notes") or "").strip()
        if question_id not in catalog_ids:
            errors.append(f"第 {line} 行 question_id 不存在：{question_id!r}")
            continue
        if decision not in DECISIONS:
            errors.append(f"第 {line} 行 decision 非法：{decision!r}")
            continue
        if not reviewer:
            errors.append(f"第 {line} 行缺少 reviewer")
            continue
        try:
            reviewed_at = _parse_date(reviewed_at)
        except ValueError as error:
            errors.append(f"第 {line} 行：{error}")
            continue
        if decision in {"revise", "reject"} and not notes:
            errors.append(f"第 {line} 行 {decision} 必须填写 notes")
            continue
        result.append({
            "question_id": question_id,
            "decision": decision,
            "reviewer": reviewer,
            "reviewed_at": reviewed_at,
            "notes": notes,
        })
    if errors:
        raise ValueError("\n".join(errors))
    return result


def build_ledger(entries: list[dict], existing: dict | None = None) -> dict:
    merged = {item["question_id"]: item for item in (existing or {}).get("entries", [])}
    for entry in entries:
        merged[entry["question_id"]] = entry
    rows = [merged[key] for key in sorted(merged)]
    summary = {
        "total_in_catalog": len(catalog()),
        "reviewed": len(rows),
        "pass": sum(1 for row in rows if row["decision"] == "pass"),
        "revise": sum(1 for row in rows if row["decision"] == "revise"),
        "reject": sum(1 for row in rows if row["decision"] == "reject"),
        "pending": len(catalog()) - len(rows),
    }
    return {
        "schema": "p6-teacher-review-ledger/1.0.0",
        "updated_at": date.today().isoformat(),
        "source": "教师填写 CSV；工具只汇总，不代替教师签核",
        "summary": summary,
        "entries": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--apply", action="store_true", help="写入账本；缺省只校验")
    args = parser.parse_args()
    try:
        entries = load_csv(args.csv)
    except ValueError as error:
        print(f"审校 CSV 校验失败：\n{error}", file=sys.stderr)
        return 2
    existing = None
    if args.ledger.exists():
        existing = json.loads(args.ledger.read_text(encoding="utf-8"))
    ledger = build_ledger(entries, existing)
    print(json.dumps(ledger["summary"], ensure_ascii=False, indent=2))
    if not args.apply:
        print("[dry-run] 未写账本；加 --apply 执行。")
        return 0
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    args.ledger.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[apply] 审校账本 -> {args.ledger}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

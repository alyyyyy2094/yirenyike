# -*- coding: utf-8 -*-
"""把 P6/A603 审核题库装进 questions 表（默认 dry-run）。

题目来自确定性规则，已由 ``check_p6_question_catalog.py`` 做机器核验；
本工具只负责落库，不把 ``teacher_review=pending`` 改成人工签核。
幂等按题面/选项/答案内容哈希判断，不在题解里写内部签名，避免向学生泄露标记。

用法（backend 目录）：
  .venv/Scripts/python.exe tools/runbook/install_p6_reviewed_questions.py
  .venv/Scripts/python.exe tools/runbook/install_p6_reviewed_questions.py --apply \
      --course-id 1 --kg-id 6
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session  # noqa: E402
from app.models.question import Question  # noqa: E402
from app.services.learning_reviewed_questions import catalog, summary  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_LIVE = REPO_ROOT / "docs/engineering/coverage/live-course-snapshot-2026-11-22.json"


def _live_sections(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {row["code"]: row for row in data["sections"]}


def _node_for(row, sections: dict[str, dict]) -> tuple[str, str]:
    section = sections.get(row.section_code)
    if section is None:
        raise ValueError(f"实库快照缺少小节 {row.section_code}")
    nodes = (section.get("questions") or {}).get("practice_nodes") or [section["name"]]
    return str(nodes[0]), str(section["uid"])


def _fingerprint(description: str, options, answer: str) -> str:
    raw = json.dumps([description, options, answer], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def main() -> int:
    parser = argparse.ArgumentParser(description="安装 P6 审核题库（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="实际写库；缺省只报告")
    parser.add_argument("--course-id", type=int, default=1)
    parser.add_argument("--kg-id", type=int, default=6)
    parser.add_argument("--live-snapshot", type=Path, default=DEFAULT_LIVE)
    parser.add_argument("--out", type=Path, default=None, help="写前备份路径")
    args = parser.parse_args()

    rows = catalog()
    sections = _live_sections(args.live_snapshot)
    report = summary()
    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not args.apply:
        by_section: dict[str, int] = {}
        for row in rows:
            by_section[row.section_code] = by_section.get(row.section_code, 0) + 1
        print("[dry-run] 各小节题量：" + json.dumps(by_section, ensure_ascii=False, sort_keys=True))
        print("[dry-run] 未写库；加 --apply --course-id ... --kg-id ... 执行。")
        return 0

    out = args.out or REPO_ROOT / "_dbbackup" / "p6-reviewed-questions-before-20261122.json"
    async with async_session() as db:
        existing = (await db.execute(
            select(Question).where(
                Question.course_id == args.course_id,
                Question.kg_id == args.kg_id,
            )
        )).scalars().all()
        existing_hashes = {
            _fingerprint(question.question_description, question.question_options, question.question_answer)
            for question in existing
        }
        missing = [row for row in rows
                   if _fingerprint(row.description, row.options or None, row.answer) not in existing_hashes]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "created_at": "2026-11-22",
            "note": "P6 审核题库写前快照；只记录将插入的身份，不覆盖已有业务题。",
            "course_id": args.course_id,
            "kg_id": args.kg_id,
            "existing": len(existing),
            "to_insert": len(missing),
            "signatures": [row.structure_signature for row in missing],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[backup] {out}")
        inserted = 0
        for row in missing:
            node_name, node_uid = _node_for(row, sections)
            db.add(Question(
                owner_id=None,
                is_public=True,
                question_description=row.description,
                question_answer=row.answer,
                question_options=row.options or None,
                option_misconceptions=row.option_misconceptions or None,
                question_type=row.question_type,
                question_difficulty=row.difficulty,
                question_explanation=row.explanation,
                course_id=args.course_id,
                kg_id=args.kg_id,
                kg_node_name=node_name,
                kg_node_uid=node_uid,
            ))
            inserted += 1
        await db.commit()
        print(f"[apply] 新增 {inserted} 题；跳过已存在 {len(rows) - inserted} 题。")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

# -*- coding: utf-8 -*-
"""把 P6/A603 审核题库装进 questions 表（默认 dry-run）。

题目来自确定性规则，已由 ``check_p6_question_catalog.py`` 做机器核验；
本工具只负责落库，不把 ``teacher_review=pending`` 改成人工签核。

用法（backend 目录）：
  .venv/Scripts/python.exe tools/install_p6_reviewed_questions.py
  .venv/Scripts/python.exe tools/install_p6_reviewed_questions.py --apply \
      --course-id 1 --kg-id 6
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.database import async_session  # noqa: E402
from app.models.question import Question  # noqa: E402
from app.services.learning_reviewed_questions import catalog, summary  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIVE = REPO_ROOT / "docs/engineering/coverage/live-course-snapshot-2026-11-19.json"
MARKER = re.compile(r"\[p6:([0-9a-f]{16})\]")


def _live_sections(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {row["code"]: row for row in data["sections"]}


def _node_for(row, sections: dict[str, dict]) -> tuple[str, str]:
    section = sections.get(row.section_code)
    if section is None:
        raise ValueError(f"实库快照缺少小节 {row.section_code}")
    nodes = (section.get("questions") or {}).get("practice_nodes") or [section["name"]]
    return str(nodes[0]), str(section["uid"])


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
                Question.question_explanation.like("%[p6:%"),
            )
        )).scalars().all()
        existing_signatures = set()
        for question in existing:
            match = MARKER.search(question.question_explanation or "")
            if match:
                existing_signatures.add(match.group(1))
        missing = [row for row in rows if row.structure_signature not in existing_signatures]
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
                question_type=row.question_type,
                question_difficulty=row.difficulty,
                question_explanation=f"{row.explanation}\n\n[p6:{row.structure_signature}]",
                course_id=args.course_id,
                kg_id=args.kg_id,
                kg_node_name=node_name,
                kg_node_uid=node_uid,
            ))
            inserted += 1
        await db.commit()
        print(f"[apply] 新增 {inserted} 题；跳过已存在 {len(existing_signatures)} 题。")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

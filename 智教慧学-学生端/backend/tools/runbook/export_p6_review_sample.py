# -*- coding: utf-8 -*-
"""导出 P6 教师审校 8 节抽样包（只生成材料，不冒充签核）。

抽样：每章 1 节，覆盖 P6 新增方法、并查集补题和事实卡/边界规则。
输出 Markdown 审校页与 CSV 填写表；教师填写后由 record_p6_teacher_review.py 汇总。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.learning_reviewed_questions import by_section  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
COVERAGE = REPO_ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
DEFAULT_MD = REPO_ROOT / "docs/audits/P6-教师审校抽样包-2026-11-22.md"
DEFAULT_CSV = REPO_ROOT / "docs/engineering/coverage/p6-teacher-review-pilot-2026-11-22.csv"

SAMPLE_SECTIONS = ("1.5", "2.4", "3.2", "4.2", "5.7", "6.6", "7.3", "8.7")
CSV_FIELDS = (
    "question_id", "section_code", "method", "decision", "reviewer",
    "reviewed_at", "notes",
)


def _sections() -> dict[str, dict]:
    data = json.loads(COVERAGE.read_text(encoding="utf-8"))
    return {row["section_code"]: row for row in data["items"]}


def _pick_questions(rows: tuple, limit: int = 3) -> list:
    """优先方法专项题，再补整节题；保持目录顺序。"""
    method_rows = [row for row in rows if row.method]
    section_rows = [row for row in rows if not row.method]
    return [*method_rows, *section_rows][:limit]


def build_rows() -> list[dict]:
    sections = _sections()
    rows = []
    for code in SAMPLE_SECTIONS:
        if code not in sections:
            raise ValueError(f"抽样小节不存在：{code}")
        chosen = _pick_questions(by_section().get(code, ()))
        if len(chosen) < 3:
            raise ValueError(f"小节 {code} 不足 3 道审核题")
        for question in chosen:
            rows.append({
                "question_id": question.question_id,
                "section_code": code,
                "section_title": sections[code]["section_title"],
                "method": question.method or "整节",
                "question_type": question.question_type,
                "difficulty": question.difficulty,
                "description": question.description,
                "options": question.options,
                "answer": question.answer,
                "explanation": question.explanation,
                "structure_signature": question.structure_signature,
                "decision": "",
                "reviewer": "",
                "reviewed_at": "",
                "notes": "",
            })
    return rows


def write_markdown(rows: list[dict], path: Path) -> None:
    lines = [
        "# P6 教师审校抽样包（8 节）",
        "",
        "> 类型：审校材料 | 状态：待教师填写，AI 未签核 | 创建：2026-11-22 | 更新：2026-11-22 | 负责人：实施 AI Agent",
        "> 边界：本包只提供机器核验题与审校清单，不代表教师通过；`decision` 只能填 `pass`、`revise` 或 `reject`。",
        "",
        "## 抽样范围",
        "",
        "| 章 | 小节 | 理由 |",
        "| --- | --- | --- |",
        "| 1 | 1.5 | 遍历空间复杂度，P6 新增方法 |",
        "| 2 | 2.4 | 双链表指针，方法级规则 |",
        "| 3 | 3.2 | 表达式求值/数制转换，P6 新增方法 |",
        "| 4 | 4.2 | 三元组/十字链表，P6 新增方法 |",
        "| 5 | 5.7 | 并查集，本轮补题最多 |",
        "| 6 | 6.6 | 关键路径，P6 新增方法 |",
        "| 7 | 7.3 | AVL/B/B+，事实卡与旋转 |",
        "| 8 | 8.7 | 置换—选择/败者树，完整操作演示 |",
        "",
        f"共 {len(rows)} 道题。逐题检查：题面清晰、答案正确、解析充分、难度合理、知识挂接正确、无歧义/泄题、与教材口径一致。",
        "",
        "## 逐题审校",
        "",
    ]
    current = None
    for index, row in enumerate(rows, 1):
        if row["section_code"] != current:
            current = row["section_code"]
            lines.extend([
                f"### {current} {row['section_title']}",
                "",
                "| 项 | 值 |",
                "| --- | --- |",
                f"| 方法 | {row['method']} |",
                f"| 题型/难度 | {row['question_type']} / {row['difficulty']} |",
                f"| 题目 ID | `{row['question_id']}` |",
                f"| 结构签名 | `{row['structure_signature']}` |",
                "",
            ])
        lines.extend([
            f"#### 第 {index} 题",
            "",
            f"**题面**：{row['description']}",
            "",
        ])
        if row["options"]:
            lines.append("**选项**：")
            lines.append("")
            for key in sorted(row["options"]):
                lines.append(f"- {key}. {row['options'][key]}")
            lines.append("")
        lines.extend([
            f"**答案**：{row['answer']}",
            "",
            f"**解析**：{row['explanation']}",
            "",
            "**审校结论**：decision=____，reviewer=____，reviewed_at=____，notes=____",
            "",
        ])
    lines.extend([
        "## 汇总方式",
        "",
        "1. 在 CSV `p6-teacher-review-pilot-2026-11-22.csv` 填写 `decision`、`reviewer`、`reviewed_at`、`notes`。",
        "2. `decision` 只能填 `pass`、`revise` 或 `reject`；`revise`/`reject` 必须写 `notes`。",
        "3. 运行 `backend/tools/runbook/record_p6_teacher_review.py --csv <填写后的 CSV> --apply` 汇总到审校账本。",
        "4. 抽样全部 `pass` 后才扩展到其余 39 节；抽样发现问题先改题，不进入下一批。",
        "",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in CSV_FIELDS})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = parser.parse_args()
    rows = build_rows()
    write_markdown(rows, args.markdown)
    write_csv(rows, args.csv)
    print(f"已导出 {len(rows)} 道题的 8 节抽样包 -> {args.markdown}")
    print(f"CSV -> {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

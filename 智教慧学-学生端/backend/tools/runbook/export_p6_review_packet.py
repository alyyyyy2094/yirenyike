# -*- coding: utf-8 -*-
"""导出 P6 教师审校清单（只生成材料，不冒充签核）。

输入：p6b5 覆盖清单、A601 先修视图。
输出：逐小节 Markdown 清单与 CSV；reviewer/reviewed_at/decision 留空。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

REPO_ROOT = Path(__file__).resolve().parents[3]
COVERAGE = REPO_ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
REQUIREMENT = REPO_ROOT / "docs/engineering/coverage/requirement-view-2026-11-21.json"
DEFAULT_MD = REPO_ROOT / "docs/audits/P6-教师审校清单-2026-11-22.md"
DEFAULT_CSV = REPO_ROOT / "docs/engineering/coverage/p6-teacher-review-2026-11-22.csv"

RISKS = {
    "3.5": "先修倒置：规则使用无向图 BFS/DFS，课程顺序在 6.1～6.3 之前。",
    "5.7": "题库：本轮审核题库已补机器核验题，仍需教师确认并查集口径。",
}


def build_rows() -> list[dict]:
    coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))
    requirement = json.loads(REQUIREMENT.read_text(encoding="utf-8"))
    # requirement-view 的顶层是 sections/methods，不是 items；两段都要并入，
    # 否则 47 行审校清单的 prerequisites 会静默为空。
    requirement_rows = [*(requirement.get("sections") or []), *(requirement.get("methods") or [])]
    review_by_id = {row["knowledge_id"]: row for row in requirement_rows}
    rows = []
    for item in coverage["items"]:
        code = item["section_code"]
        dims = item["dimension_status"]
        req = review_by_id.get(f"ds.{code}", {})
        methods = item.get("method_items") or []
        rows.append({
            "section_code": code,
            "section_title": item["section_title"],
            "methods": "、".join(method["method"] for method in methods) or "整节",
            "read": dims["read"]["status"],
            "tutor": dims["tutor"]["status"],
            "practice": dims["practice"]["status"],
            "verify": dims["verify"]["status"],
            "review": dims["review"]["status"],
            "reviewed_questions": item["reviewed_questions"]["count"],
            "evaluation_modes": "、".join(item["evaluation_modes"]),
            "prerequisites": "、".join(req.get("prerequisites") or []),
            "risk": RISKS.get(code, ""),
            "reviewer": "",
            "reviewed_at": "",
            "decision": "",
            "notes": "",
        })
    return rows


def write_markdown(rows: list[dict], path: Path) -> None:
    lines = [
        "# P6 教师审校清单",
        "",
        "> 类型：审校材料 | 状态：待教师填写，AI 未签核 | 创建：2026-11-22 | 更新：2026-11-22 | 负责人：实施 AI Agent | 生成工具：`backend/tools/runbook/export_p6_review_packet.py`",
        "> 边界：本清单只汇总机器核验结果和待审项，不把 `machine_checked` 写成教师通过。",
        "",
        "## 使用方式",
        "",
        "1. 逐节核对教材口径、例题/反例、练习与独立题、评价方式。",
        "2. 在 `reviewer`、`reviewed_at`、`decision` 填写真实审校人和结论；`decision` 只填 `pass`、`revise` 或 `reject`。",
        "3. 审校完成后同步 `requirement-view` 与覆盖清单的 `review_status`，不能只在 Markdown 里改。",
        "",
        f"共 {len(rows)} 小节；机器核验题库 {sum(row['reviewed_questions'] for row in rows)} 题；独立教师签核 0 节（240 题为项目负责人确认，不等于教师签字）。",
        "",
        "| 小节 | 标题 | 方法 | 先修 | read | tutor | practice | verify | review | 审核题 | 评价方式 | 风险 | reviewer | reviewed_at | decision |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['section_code']} | {row['section_title']} | {row['methods']} | "
            f"{row['prerequisites'] or '—'} | {row['read']} | "
            f"{row['tutor']} | {row['practice']} | {row['verify']} | {row['review']} | "
            f"{row['reviewed_questions']} | {row['evaluation_modes']} | {row['risk']} | "
            f"{row['reviewer']} | {row['reviewed_at']} | {row['decision']} |"
        )
    lines.extend([
        "",
        "## 未完成声明",
        "",
        "- 教师审校：0 节签核。",
        "- 真实未见题：本轮 A605 只提供机器未见变式，不等于教师未见题。",
        "- 延迟复测：SM-2 排期回归通过，真实学生延迟数据未采集。",
        "- 真人试学：未开展。",
        "",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    args = parser.parse_args()
    rows = build_rows()
    write_markdown(rows, args.markdown)
    write_csv(rows, args.csv)
    print(f"已导出 {len(rows)} 小节教师审校清单 -> {args.markdown}")
    print(f"CSV -> {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

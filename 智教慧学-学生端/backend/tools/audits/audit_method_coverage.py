"""生成全课程方法级只读覆盖矩阵。

用法：
    .venv/Scripts/python.exe tools/audits/audit_method_coverage.py \
      --json ../docs/engineering/coverage/method-coverage-2026-12-01.json \
      --markdown ../docs/engineering/全课程方法覆盖矩阵-2026-12-01.md --strict

`--strict` 只拦截结构性问题：47 行缺失、状态为空、trace_ready 没有示例或练法、
微知识点没有同名诊断规则。`visual_only`/`rule_only`/`not_applicable` 是正常状态。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.services.learning_method_coverage import (
    STATUSES,
    build_method_coverage,
    markdown_report,
)


def _problems(data: dict) -> list[str]:
    problems = []
    summary = data["summary"]
    if summary["total"] != 47:
        problems.append(f"方法级行应为 47，实际 {summary['total']}")
    if summary["missing"]:
        problems.append(f"仍有 {summary['missing']} 个方法状态为 missing")
    for row in data["methods"]:
        if row["status"] not in STATUSES:
            problems.append(f"{row['method']} 状态未知：{row['status']}")
        if row["status"] == "trace_ready" and (not row["example_ids"] or not row["practice_forms"]):
            problems.append(f"{row['method']} 标为 trace_ready，但缺少示例或练法")
        if not row["reason"]:
            problems.append(f"{row['method']} 缺少状态说明")
    registry = data["registry"]
    if registry["micro_without_rule"]:
        problems.append(f"微知识点缺少诊断规则：{registry['micro_without_rule']}")
    if registry["micro_without_graph_link"]:
        problems.append(f"微知识点缺少图谱关联：{registry['micro_without_graph_link']}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="输出 JSON 路径")
    parser.add_argument("--markdown", type=Path, help="输出 Markdown 路径")
    parser.add_argument("--strict", action="store_true", help="结构性问题返回非零")
    args = parser.parse_args()

    data = build_method_coverage()
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(markdown_report(data), encoding="utf-8")

    summary = data["summary"]
    print(
        "方法覆盖：total={total} trace_ready={trace_ready} visual_only={visual_only} "
        "rule_only={rule_only} not_applicable={not_applicable} missing={missing}".format(**summary)
    )
    print(
        "注册表：微知识点={micro_topics} 诊断规则={diagnostic_rules} "
        "微知识点缺规则={micro_without_rule}".format(**data["registry"])
    )
    problems = _problems(data)
    for problem in problems:
        print(f"问题：{problem}", file=sys.stderr)
    if args.strict and problems:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

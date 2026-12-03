# -*- coding: utf-8 -*-
"""生成并校验对话工作台 47 小节 × 10 项能力矩阵。

用法（在 backend 目录）：
    .venv/Scripts/python.exe tools/runbook/audit_workbench_completeness.py
    .venv/Scripts/python.exe tools/runbook/audit_workbench_completeness.py --strict
    .venv/Scripts/python.exe tools/runbook/audit_workbench_completeness.py \
        --json ../docs/audits/工作台47节十项能力矩阵-2026-12-01.json \
        --markdown ../docs/audits/工作台47节十项能力矩阵-2026-12-01.md

只读仓库文件，不连接数据库、不调用模型、不写业务表。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.services.workbench_capability_matrix import (  # noqa: E402
    DEFAULT_COVERAGE,
    build_matrix,
    to_markdown,
)

CRITICAL_DIMENSIONS = frozenset({
    "textbook", "input", "demo", "practice", "misstep", "scoring", "verification", "review",
})


def _summary(report: dict) -> str:
    summary = report["summary"]
    return (
        f"47 小节 × 10 维：ready {summary['ready_cells']}、partial {summary['partial_cells']}、"
        f"missing {summary['missing_cells']}、review {summary['review_cells']}、"
        f"n/a {summary['na_cells']}；缺口 {summary['gaps']}、待审校 {summary['review_queue']}。"
    )


def _strict_errors(report: dict) -> list[str]:
    errors: list[str] = []
    for section in report["sections"]:
        for name in CRITICAL_DIMENSIONS:
            cell = section["dimensions"][name]
            if cell["status"] == "missing":
                errors.append(f"{section['section_code']}/{name} missing：{cell['reason']}")
    if len(report["sections"]) != 47:
        errors.append(f"小节数不是 47：{len(report['sections'])}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", default=str(DEFAULT_COVERAGE), help="覆盖 JSON 路径")
    parser.add_argument("--json", help="写入 JSON 报告")
    parser.add_argument("--markdown", help="写入 Markdown 报告")
    parser.add_argument("--strict", action="store_true", help="关键维度存在 missing 时返回非零")
    args = parser.parse_args()

    report = build_matrix(args.coverage)
    print(_summary(report))
    if args.json:
        path = Path(args.json)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON: {path}")
    if args.markdown:
        path = Path(args.markdown)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(to_markdown(report), encoding="utf-8")
        print(f"Markdown: {path}")
    if args.strict:
        errors = _strict_errors(report)
        if errors:
            print("严格检查未通过：", file=sys.stderr)
            for item in errors[:30]:
                print(f"- {item}", file=sys.stderr)
            if len(errors) > 30:
                print(f"- ……其余 {len(errors) - 30} 条", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

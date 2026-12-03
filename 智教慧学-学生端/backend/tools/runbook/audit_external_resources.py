# -*- coding: utf-8 -*-
"""生成外部阅读/练习来源的逐节许可矩阵。

用法（在 backend 目录）：
    .venv/Scripts/python.exe tools/runbook/audit_external_resources.py
    .venv/Scripts/python.exe tools/runbook/audit_external_resources.py --strict
    .venv/Scripts/python.exe tools/runbook/audit_external_resources.py \
        --json ../docs/audits/外部资源逐节许可矩阵-2026-12-01.json \
        --markdown ../docs/audits/外部资源逐节许可矩阵-2026-12-01.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.services.external_resource_matrix import build_report, to_markdown  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", help="写入 JSON 报告")
    parser.add_argument("--markdown", help="写入 Markdown 报告")
    parser.add_argument("--strict", action="store_true", help="存在 missing 小节时返回非零")
    args = parser.parse_args()

    report = build_report()
    summary = report["summary"]
    print(
        f"47 小节外部来源：ready {summary['ready']}、partial {summary['partial']}、"
        f"missing {summary['missing']}；来源 {summary['sources']} 条。"
    )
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
    if args.strict and summary["missing"]:
        print(f"严格检查未通过：{summary['missing']} 个小节没有阅读或练习入口", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

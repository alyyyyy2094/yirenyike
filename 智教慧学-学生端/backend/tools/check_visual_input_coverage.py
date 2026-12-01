"""47 小节 / 26 方法的可视化输入覆盖审计。

只读：加载 P6 覆盖清单与方法演示目录，登记每项的输入原语/随机示例/只读原因；
缺口显式输出，不调用模型、不写账本。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
COVERAGE = ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"

sys.path.insert(0, str(BACKEND))

from app.services.learning_visual_inputs import (  # noqa: E402
    method_input_kind,
    section_input_kind,
    section_read_only_reason,
)

_section_input = section_input_kind
_method_input = method_input_kind


def build_report() -> dict:
    data = json.loads(COVERAGE.read_text(encoding="utf-8"))
    sections = []
    gaps = []
    for item in data.get("items") or []:
        code = str(item.get("section_code") or "")
        input_kind = _section_input(code)
        read_only = not input_kind
        reason = section_read_only_reason(code)
        row = {
            "section_code": code,
            "section_title": item.get("section_title"),
            "input_kind": input_kind or "read_only",
            "reason": reason,
            "rule_available": bool(item.get("rule_available")),
            "dimension_status": item.get("dimension_status") or {},
        }
        sections.append(row)
        # 有独立复算却没有输入路径的，必须显式记为缺口；纯概念章节允许只读。
        if row["rule_available"] and item.get("independent_recompute") == "yes" and not input_kind:
            gaps.append({"kind": "section", "id": code, "reason": "有独立复算但无画布/表格/参数表单/随机示例"})

    sys.path.insert(0, str(BACKEND))
    from app.services.learning_method_visuals import list_methods

    methods = []
    for method in list_methods():
        method_id = str(method.get("method") or "")
        input_kind = _method_input(str(method.get("diagram") or ""))
        methods.append({
            "method": method_id,
            "section_code": method.get("section_code"),
            "label": method.get("label"),
            "input_kind": input_kind,
            "read_only": False,
            "limitations": method.get("limitations") or "",
        })
        if not method.get("diagram"):
            gaps.append({"kind": "method", "id": method_id, "reason": "方法没有图示类型"})

    return {
        "schema_version": "visual-input-coverage/1.0.0",
        "source": str(COVERAGE.relative_to(ROOT)).replace("\\", "/"),
        "sections": sections,
        "methods": methods,
        "summary": {
            "sections": len(sections),
            "sections_with_input": sum(1 for item in sections if item["input_kind"] != "read_only"),
            "sections_read_only": sum(1 for item in sections if item["input_kind"] == "read_only"),
            "methods": len(methods),
            "gaps": len(gaps),
        },
        "gaps": gaps,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument("--strict", action="store_true", help="有缺口时返回非零")
    args = parser.parse_args()
    report = build_report()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summary = report["summary"]
        print(f"47 小节输入覆盖：{summary['sections_with_input']} 有输入 / "
              f"{summary['sections_read_only']} 只读；26 方法：{summary['methods']}；缺口 {summary['gaps']}")
        for gap in report["gaps"]:
            print(f"  - {gap['kind']} {gap['id']}: {gap['reason']}")
    return 1 if args.strict and report["gaps"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

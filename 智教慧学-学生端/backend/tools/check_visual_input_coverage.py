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

GRAPH_SECTIONS = {"6.1", "6.2", "6.3", "6.4", "6.5", "6.6"}
TREE_SECTIONS = {"5.1", "5.2", "5.3", "5.4", "5.5", "5.6", "7.3"}
LINEAR_SECTIONS = {"2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "2.8",
                   "3.1", "3.2", "3.3", "3.4", "3.5"}
ARRAY_SECTIONS = {"7.2", "8.2", "8.3", "8.4", "8.5", "8.6", "8.7"}
WEIGHT_SECTIONS = {"5.6"}
STRING_SECTIONS = {"4.1", "4.3"}
TABLE_SECTIONS = {"1.5", "4.2", "5.7", "7.1", "7.4", "7.5", "8.8"}


def _section_input(code: str) -> str:
    if code in GRAPH_SECTIONS:
        return "graph_canvas"
    if code in TREE_SECTIONS:
        return "tree_canvas"
    if code in LINEAR_SECTIONS:
        return "linear_editor"
    if code in ARRAY_SECTIONS:
        return "array_editor"
    if code in WEIGHT_SECTIONS:
        return "weights_form"
    if code in STRING_SECTIONS:
        return "string_editor"
    if code in TABLE_SECTIONS:
        return "table_editor"
    return ""


def _method_input(diagram: str) -> str:
    return {
        "binary_tree": "tree_canvas", "rotation": "tree_canvas",
        "table": "table_editor", "timeline": "array_editor",
        "graph": "graph_canvas",
    }.get(diagram, "table_editor")


def build_report() -> dict:
    data = json.loads(COVERAGE.read_text(encoding="utf-8"))
    sections = []
    gaps = []
    for item in data.get("items") or []:
        code = str(item.get("section_code") or "")
        input_kind = _section_input(code)
        read_only = not input_kind
        reason = "" if input_kind else "概念/目录/复杂度章节，只读讲解，无图示输入需求"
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

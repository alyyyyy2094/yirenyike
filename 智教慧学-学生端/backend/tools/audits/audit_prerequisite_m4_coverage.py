"""生成先修诊断 M4 覆盖报告（只读）：方法路径/探针、节点探针映射、节点诊断规则。

用法：
    .venv/Scripts/python.exe tools/audits/audit_prerequisite_m4_coverage.py --json report.json
退出码非零表示有结构性问题。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.services.learning_method_coverage import build_method_coverage
from app.services.learning_node_diagnostic_rules import coverage as node_coverage
from app.services.learning_node_diagnostic_rules import rules as node_rules
from app.services.learning_node_diagnostic_rules import validate as validate_node_rules
from app.services.prerequisite_probe import descriptor_for, descriptors, select_probe

SERVICE_DIR = BACKEND / "app" / "services"


def _load(name: str) -> dict:
    return json.loads((SERVICE_DIR / name).read_text(encoding="utf-8"))


def evaluate() -> tuple[dict, list[str]]:
    problems: list[str] = []
    probe_doc = _load("learning_prerequisite_probe_topics.json")
    coverage_doc = _load("learning_prerequisite_coverage.json")
    probe_topics = probe_doc.get("topics") or {}

    for name in probe_topics:
        if descriptor_for(name) is None:
            problems.append(f"探针映射缺少节点：{name}")
        elif select_probe(name, seen=set()) is None:
            problems.append(f"探针题源不可用：{name}")

    traceable = {
        row["method"] for row in build_method_coverage()["methods"]
        if row["status"] == "trace_ready"
    }
    methods = coverage_doc.get("methods") or {}
    if set(methods) != traceable:
        problems.append("方法覆盖清单与当前 trace_ready 方法集合不一致")
    with_path = with_probe = 0
    for method in sorted(traceable):
        info = methods.get(method)
        if not info:
            problems.append(f"缺少方法覆盖：{method}")
            continue
        if info.get("path"):
            with_path += 1
        else:
            problems.append(f"方法缺少先修路径：{method}")
        probe_node = info.get("probe_node") or ""
        if probe_node and select_probe(probe_node, seen=set()) is not None:
            with_probe += 1
        else:
            problems.append(f"方法缺少可用探针：{method}")

    problems.extend(validate_node_rules())
    node_cov = node_coverage()
    report = {
        "probe_topics": len(probe_topics),
        "probe_descriptors": len(descriptors()),
        "trace_ready_methods": len(traceable),
        "methods_with_path": with_path,
        "methods_with_probe": with_probe,
        "node_rules": len(node_rules()),
        "node_coverage": node_cov,
        "problems": problems,
        "ok": not problems,
    }
    return report, problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="输出 JSON 路径")
    args = parser.parse_args()
    report, problems = evaluate()
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        "先修 M4：探针映射 {probe_topics}（描述 {probe_descriptors}）、"
        "方法 {trace_ready_methods}（路径 {methods_with_path} / 探针 {methods_with_probe}）、"
        "节点规则 {node_rules}（{node_coverage[covered_nodes]}/{node_coverage[total_knowledge_nodes]}）"
        .format(**report)
    )
    for problem in problems:
        print(f"问题：{problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

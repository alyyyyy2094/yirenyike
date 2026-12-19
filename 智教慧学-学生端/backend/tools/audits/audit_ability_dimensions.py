"""五格能力维度覆盖审计（EP-3，只读脚本校验，不是教师审校）。

用法：
    .venv/Scripts/python.exe tools/audits/audit_ability_dimensions.py --json report.json
失败（字段/覆盖/232 完整知识点有空适用格）退出非 0。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.services.learning_ability_dimensions import (
    DIMENSION_IDS, dimensions_for_node, known_complete_nodes, registry, validate,
)


def evaluate() -> tuple[dict, list[str]]:
    problems = validate()
    nodes = known_complete_nodes()
    family_counter: Counter[str] = Counter()
    covered = 0
    for uid, node_name in sorted(nodes.items()):
        applicable = dimensions_for_node(uid, node_name)
        if applicable:
            covered += 1
            for dim in applicable:
                family_counter[dim] += 1
        else:
            problems.append(f"节点无适用格：{uid} {node_name}")
    report = {
        "version": str(registry().get("version") or ""),
        "declared_dimensions": list(DIMENSION_IDS),
        "complete_nodes": len(nodes),
        "nodes_with_dimensions": covered,
        "dimension_coverage": dict(family_counter),
        "override_count": len(registry().get("overrides") or {}),
        "problems": problems,
        "ok": not problems,
        "note": "脚本校验通过仅代表字段与覆盖检查通过，不是教师审校。",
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
        f"五格能力维度：完整知识点 {report['nodes_with_dimensions']}/{report['complete_nodes']} "
        f"有适用格；覆盖计数 {report['dimension_coverage']}"
    )
    for problem in problems:
        print(f"问题：{problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

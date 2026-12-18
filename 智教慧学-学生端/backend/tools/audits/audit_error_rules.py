"""45 方法错误规则覆盖与可运行性审计（EP-4，只读脚本校验，不是教师审校）。

用法：
    .venv/Scripts/python.exe tools/audits/audit_error_rules.py --json report.json
失败（覆盖/字段/引用/仿真示例与正确结果无差异）退出非 0。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.services.learning_error_rule_engine import simulate_rule
from app.services.learning_error_rules import rules, validate
from app.services.learning_methods.registry import METHOD_NAMES


def evaluate() -> tuple[dict, list[str]]:
    problems = validate()
    items = rules()
    by_method = Counter(str(item.get("method")) for item in items)
    simulated = []
    for item in items:
        if item.get("kind") != "simulate":
            continue
        result = simulate_rule(item)
        ok = result.get("status") == "ok" and bool(result.get("differs"))
        simulated.append({
            "rule_id": item.get("id"), "method": item.get("method"),
            "adapter": (item.get("simulation") or {}).get("adapter"),
            "status": result.get("status"), "differs": bool(result.get("differs")),
            "ok": ok,
        })
        if not ok:
            problems.append(
                f"simulate 规则示例未跑出与正确结果不同：{item.get('id')} "
                f"status={result.get('status')} reason={result.get('reason')}"
            )
    uncovered = [method for method in METHOD_NAMES if by_method.get(method, 0) < 2]
    if uncovered:
        problems.append(f"方法覆盖不足 2 条：{uncovered}")
    report = {
        "version": "1",
        "methods_total": len(METHOD_NAMES),
        "methods_covered": len([m for m in METHOD_NAMES if by_method.get(m, 0) >= 2]),
        "rules_total": len(items),
        "rules_by_kind": dict(Counter(str(item.get("kind")) for item in items)),
        "simulate_rules": simulated,
        "problems": problems,
        "ok": not problems,
        "note": "脚本校验通过仅代表覆盖/字段/引用/示例可运行，不是教师审校。",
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
        f"错误规则审计：方法 {report['methods_covered']}/{report['methods_total']} 覆盖，"
        f"规则 {report['rules_total']}（{report['rules_by_kind']}），"
        f"simulate 示例通过 {len([s for s in report['simulate_rules'] if s['ok']])}/{len(report['simulate_rules'])}"
    )
    for problem in problems:
        print(f"问题：{problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

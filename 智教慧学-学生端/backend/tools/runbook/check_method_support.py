# -*- coding: utf-8 -*-
"""校验 P6/A602 新增方法的复算、步骤、图示与边界用例登记。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.services import learning_method_support as support
from app.services.learning_verification_rules import method_rule_id

DEFAULT_COVERAGE = REPO_ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
DIAGRAMS = frozenset({"binary_tree", "table", "timeline", "rotation", "none"})


def _resolve(name: str | None):
    return getattr(support, name, None) if name else None


def validate(coverage: dict) -> list[str]:
    errors: list[str] = []
    coverage_methods = {
        method["method"]: (item["section_code"], method)
        for item in coverage["items"] for method in item["method_items"]
        if method["kind"] == "method"
    }
    p6_methods = set(support.SUPPORTS)
    _require(errors, len(p6_methods) == 26, f"应有 26 个 P6 新增方法，实际 {len(p6_methods)}")
    _require(errors, p6_methods <= set(coverage_methods),
             f"支撑矩阵含未登记方法：{sorted(p6_methods - set(coverage_methods))}")
    for method, row in support.SUPPORTS.items():
        owner = f"方法 {method}"
        _require(errors, method in coverage_methods, f"{owner} 不在覆盖清单")
        if method not in coverage_methods:
            continue
        section_code, coverage_method = coverage_methods[method]
        _require(errors, row.section_code == section_code, f"{owner} 的小节不一致")
        _require(errors, bool(coverage_method.get("rule_id")), f"{owner} 缺少覆盖规则")
        _require(errors, bool(method_rule_id(coverage_method["base_capability_id"], method)),
                 f"{owner} 的规则未在 METHOD_RULES 注册")
        recompute = _resolve(row.recompute)
        _require(errors, callable(recompute), f"{owner} 的 recompute 不可调用：{row.recompute}")
        _require(errors, row.step_trace is None or callable(_resolve(row.step_trace)),
                 f"{owner} 的 step_trace 不可调用：{row.step_trace}")
        _require(errors, row.diagram in DIAGRAMS, f"{owner} 的 diagram 非法：{row.diagram!r}")
        _require(errors, len(row.boundary_cases) >= 2, f"{owner} 至少需要 2 个边界用例")
        _require(errors, all(str(item).strip() for item in row.boundary_cases),
                 f"{owner} 的边界用例不能为空")
        if row.diagram == "none" or row.step_trace is None:
            _require(errors, bool(row.limitations.strip()),
                     f"{owner} 无图示/步骤时必须说明限制")
    return errors


def _require(errors: list[str], condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", type=Path, default=DEFAULT_COVERAGE)
    args = parser.parse_args(argv)
    coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
    errors = validate(coverage)
    if errors:
        print(f"A602 方法支撑自检失败：{len(errors)} 项")
        for error in errors:
            print(f"- {error}")
        return 1
    traced = sum(1 for row in support.SUPPORTS.values() if row.step_trace)
    print(f"A602 方法支撑自检通过：26 个新增方法，{traced} 个步骤对照，"
          f"{sum(1 for row in support.SUPPORTS.values() if row.diagram != 'none')} 个图示类型。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""校验 P6/A601 课程需求与先修视图。

只读先修视图和覆盖清单，不连接数据库、不调用模型、不写业务表。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.services.learning_verification_rules import has_verification_rule, method_rule_id

DEFAULT_VIEW = REPO_ROOT / "docs/engineering/coverage/requirement-view-2026-11-21.json"
DEFAULT_COVERAGE = REPO_ROOT / "docs/engineering/coverage/curriculum-coverage-2026-11-21-p6b4.json"


def _require(errors: list[str], condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


def _paths_exist(errors: list[str], owner: str, sources) -> None:
    if not isinstance(sources, list) or not sources:
        errors.append(f"{owner} 缺少 sources")
        return
    for source in sources:
        if not isinstance(source, str) or not source:
            errors.append(f"{owner} 的 sources 含空值")
            continue
        path = source.split("#", 1)[0]
        if not (REPO_ROOT / path).exists():
            errors.append(f"{owner} 的来源路径不存在：{source}")


def validate(view: dict, coverage: dict) -> list[str]:
    errors: list[str] = []
    _require(errors, view.get("schema_version") == "requirement-view/1.0.0",
             "schema_version 应为 requirement-view/1.0.0")
    _require(errors, view.get("coverage_version") == coverage.get("coverage_version"),
             "先修视图与覆盖清单的 coverage_version 不一致")
    sections = view.get("sections")
    methods = view.get("methods")
    if not isinstance(sections, list) or not isinstance(methods, list):
        return [*errors, "缺少 sections/methods 列表"]
    _require(errors, len(sections) == 47, f"应有 47 小节，实际 {len(sections)}")
    _require(errors, len(methods) == 47, f"应有 47 方法/细目标行，实际 {len(methods)}")

    coverage_sections = {item["section_code"]: item for item in coverage["items"]}
    coverage_methods = {
        method["knowledge_id"]: (item["section_code"], method)
        for item in coverage["items"] for method in item["method_items"]
    }
    section_codes = set(coverage_sections)
    section_seen: set[str] = set()
    for row in sections:
        owner = f"小节 {row.get('section_code') or '<空>'}"
        code = str(row.get("section_code") or "")
        _require(errors, code in coverage_sections, f"{owner} 不在覆盖清单")
        _require(errors, code not in section_seen, f"{owner} 重复")
        section_seen.add(code)
        _require(errors, row.get("scope") == "required", f"{owner} 的 scope 应为 required")
        prerequisites = row.get("prerequisites")
        _require(errors, isinstance(prerequisites, list), f"{owner} 的 prerequisites 必须是列表")
        for prerequisite in prerequisites or []:
            _require(errors, prerequisite in section_codes, f"{owner} 的先修不存在：{prerequisite!r}")
        _require(errors, bool(str(row.get("conditions") or "").strip()), f"{owner} 缺少适用条件")
        _require(errors, row.get("owner") == view.get("owner"), f"{owner} 的责任人与视图不一致")
        _require(errors, row.get("review_status") == "manual_review",
                 f"{owner} 的 review_status 必须是 manual_review")
        _paths_exist(errors, owner, row.get("sources"))
        dimensions = row.get("dimensions") or {}
        _require(errors, set(dimensions) == {"read", "tutor", "practice", "verify", "review"},
                 f"{owner} 的维度不完整")

    method_seen: set[str] = set()
    for row in methods:
        knowledge_id = str(row.get("knowledge_id") or "")
        owner = f"方法项 {knowledge_id or '<空>'}"
        _require(errors, knowledge_id in coverage_methods, f"{owner} 不在覆盖清单")
        _require(errors, knowledge_id not in method_seen, f"{owner} 重复")
        method_seen.add(knowledge_id)
        code, source_method = coverage_methods.get(knowledge_id, ("", {}))
        _require(errors, row.get("section_code") == code, f"{owner} 的 section_code 与覆盖清单不一致")
        _require(errors, row.get("method") == source_method.get("method"), f"{owner} 的 method 不一致")
        _require(errors, row.get("rule_id") == source_method.get("rule_id"), f"{owner} 的 rule_id 不一致")
        scope = row.get("scope")
        _require(errors, scope in ("required", "required_read_only"), f"{owner} 的 scope 非法：{scope!r}")
        if source_method.get("reading_only"):
            _require(errors, scope == "required_read_only", f"{owner} 只读方法必须标 required_read_only")
            _require(errors, (row.get("verification") or {}).get("status") == "not_applicable",
                     f"{owner} 只读方法的验证状态必须为 not_applicable")
        else:
            _require(errors, scope == "required", f"{owner} 的 scope 应为 required")
            _require(errors, bool(row.get("rule_id")), f"{owner} 缺少规则")
            if row.get("kind") == "focus":
                _require(errors, has_verification_rule(row.get("capability_id")),
                         f"{owner} 的细目标规则未注册")
            elif row.get("rule_id") and row.get("method"):
                base = str(row.get("capability_id") or "").split(":", 1)[0]
                _require(errors, bool(method_rule_id(base, row["method"])),
                         f"{owner} 的方法规则未注册")
        prerequisites = row.get("prerequisites")
        _require(errors, isinstance(prerequisites, list) and prerequisites, f"{owner} 缺少先修")
        for prerequisite in prerequisites or []:
            _require(errors, prerequisite in section_codes, f"{owner} 的先修不存在：{prerequisite!r}")
        _require(errors, bool(str(row.get("conditions") or "").strip()), f"{owner} 缺少适用条件")
        _require(errors, row.get("owner") == view.get("owner"), f"{owner} 的责任人与视图不一致")
        _require(errors, row.get("review_status") == "manual_review",
                 f"{owner} 的 review_status 必须是 manual_review")
        _paths_exist(errors, owner, row.get("sources"))

    _require(errors, bool(view.get("risks")), "缺少风险清单")
    _require(errors, view.get("review_status") == "manual_review",
             "视图整体 review_status 必须是 manual_review")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--view", type=Path, default=DEFAULT_VIEW)
    parser.add_argument("--coverage", type=Path, default=DEFAULT_COVERAGE)
    args = parser.parse_args(argv)
    view = json.loads(args.view.read_text(encoding="utf-8"))
    coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
    errors = validate(view, coverage)
    if errors:
        print(f"A601 先修视图自检失败：{len(errors)} 项")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"A601 先修视图自检通过：{len(view['sections'])} 小节、"
          f"{len(view['methods'])} 方法/细目标行、"
          f"{sum(1 for item in view['methods'] if item['scope'] == 'required_read_only')} 只读。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

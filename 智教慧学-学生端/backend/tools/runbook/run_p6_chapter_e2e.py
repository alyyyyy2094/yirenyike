# -*- coding: utf-8 -*-
"""P6/A605 八章逐包端到端与跨方法/跨章登记检查。

范围说明：
- 本工具是确定性服务层验收：目标能力注册、方法规则、未见变式、答案结构、
  跨方法与跨章绑定；不连接业务库、不调用模型、不伪造页面操作。
- 页面/真机/真人试学仍单独验收，不能用本报告替代。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.services.learning_capabilities import CAPABILITIES
from app.services.learning_reviewed_questions import signatures
from app.services.learning_verification_rules import (
    generate_variants,
    instance_content,
    method_rule_id,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT = REPO_ROOT / "docs/engineering/coverage/p6-e2e-2026-11-22.json"
SEED = "p6-e2e-20261122"

PACKAGES = (
    {"chapter": 1, "title": "基础概念与遍历空间", "sections": [("1.5", ("traversal_space",))]},
    {"chapter": 2, "title": "线性表", "sections": [("2.4", ("doubly_insert", "doubly_links"))]},
    {"chapter": 3, "title": "栈、队列与表达式", "sections": [("3.1", ()), ("3.2", ("expression_eval", "number_base_in"))]},
    {"chapter": 4, "title": "数组与特殊矩阵", "sections": [("4.2", ("sparse_triple", "sparse_cross"))]},
    {"chapter": 5, "title": "树与并查集", "sections": [
        ("5.3", ("inorder_iterative", "threaded_inorder")),
        ("5.6", ("huffman_decode", "huffman_code")),
        ("5.7", ()),
    ]},
    {"chapter": 6, "title": "图与最短路", "sections": [
        ("6.3", ("bfs",)), ("6.5", ("floyd",)), ("6.6", ("critical_path",)),
    ]},
    {"chapter": 7, "title": "查找结构", "sections": [
        ("7.3", ("avl_rotate", "btree_order", "bplus_order")),
        ("7.4", ("hash_chain", "hash_rehash")),
    ]},
    {"chapter": 8, "title": "排序与外部排序", "sections": [
        ("8.4", ("heap_sort",)),
        ("8.5", ("merge_sort_full", "multiway_merge")),
        ("8.7", ("replacement_selection", "loser_tree")),
    ]},
)

CROSS_CHAPTER = (
    ("1.5", "traversal_space", "6.3", "bfs"),
    ("5.3", "inorder_iterative", "6.5", "floyd"),
    ("7.4", "hash_chain", "8.5", "multiway_merge"),
    ("8.4", "heap_sort", "8.7", "loser_tree"),
)


def _sections() -> dict[str, str]:
    result: dict[str, str] = {}
    for capability in CAPABILITIES:
        if len(capability.section_names) == 1:
            code = capability.section_names[0].split(" ", 1)[0]
            result[code] = capability.capability_id
    if len(result) != 47:
        raise ValueError(f"应登记 47 个小节，实际 {len(result)}")
    return result


def _case(section_code: str, capability_id: str, method: str, excluded: set[str]) -> dict:
    try:
        variants = generate_variants(
            capability_id, 3, f"{SEED}:{section_code}:{method or 'section'}",
            method=method or None, excluded=excluded, minimum=3,
        )
    except ValueError as error:
        return {
            "section_code": section_code, "method": method, "capability_id": capability_id,
            "rule_id": method_rule_id(capability_id, method) if method else None,
            "status": "failed", "error": str(error), "variants": [],
        }
    rows = []
    for instance in variants:
        content = instance_content(instance)
        question_type = content.get("question_type")
        valid = bool(content.get("question_description")) and bool(content.get("question_explanation"))
        if question_type == "single_choice":
            options = content.get("question_options") or {}
            valid = valid and set(options) == set("ABCD") and content.get("question_answer") in options
        else:
            valid = valid and bool(content.get("answer_fields"))
        rows.append({
            "signature": instance.signature,
            "rule_id": instance.rule_id,
            "question_type": question_type,
            "answer_valid": valid,
            "unseen": instance.signature not in excluded,
        })
    return {
        "section_code": section_code,
        "method": method,
        "capability_id": capability_id,
        "rule_id": variants[0].rule_id if variants else None,
        "status": "passed" if all(row["answer_valid"] and row["unseen"] for row in rows) else "failed",
        "variants": rows,
    }


def run() -> dict:
    sections = _sections()
    excluded = signatures()
    packages = []
    failures = 0
    total_cases = 0
    total_variants = 0
    for package in PACKAGES:
        cases = []
        for section_code, methods in package["sections"]:
            if section_code not in sections:
                cases.append({"section_code": section_code, "status": "failed", "error": "小节未登记"})
                continue
            if methods:
                for method in methods:
                    case = _case(section_code, sections[section_code], method, excluded)
                    cases.append(case)
            else:
                cases.append(_case(section_code, sections[section_code], "", excluded))
        failures += sum(1 for case in cases if case["status"] != "passed")
        total_cases += len(cases)
        total_variants += sum(len(case.get("variants", [])) for case in cases)
        packages.append({
            "chapter": package["chapter"],
            "title": package["title"],
            "status": "passed" if all(case["status"] == "passed" for case in cases) else "failed",
            "cases": cases,
        })

    cross_method = []
    for section_code, methods in (("5.3", ("inorder_iterative", "threaded_inorder")),
                                  ("8.5", ("merge_sort_full", "multiway_merge")),
                                  ("8.7", ("replacement_selection", "loser_tree"))):
        capability_id = sections[section_code]
        generated = [_case(section_code, capability_id, method, excluded) for method in methods]
        cross_method.append({
            "section_code": section_code,
            "methods": list(methods),
            "status": "passed" if all(case["status"] == "passed" for case in generated) else "failed",
            "signatures_differ": len({case["variants"][0]["signature"] for case in generated if case["variants"]}) == len(generated),
        })

    cross_chapter = []
    for section_a, method_a, section_b, method_b in CROSS_CHAPTER:
        case_a = _case(section_a, sections[section_a], method_a, excluded)
        case_b = _case(section_b, sections[section_b], method_b, excluded)
        cross_chapter.append({
            "from": f"{section_a}:{method_a}",
            "to": f"{section_b}:{method_b}",
            "status": "passed" if case_a["status"] == "passed" and case_b["status"] == "passed" else "failed",
            "different_capability": case_a["capability_id"] != case_b["capability_id"],
            "different_rule": case_a["rule_id"] != case_b["rule_id"],
        })

    failures += sum(1 for item in cross_method + cross_chapter if item["status"] != "passed")
    return {
        "schema": "p6-e2e/1.0.0",
        "coverage_version": "p6b4",
        "generated_at": date.today().isoformat(),
        "mode": "deterministic_service_level",
        "seed": SEED,
        "catalog_signatures": len(excluded),
        "packages": packages,
        "cross_method": cross_method,
        "cross_chapter": cross_chapter,
        "summary": {
            "chapters": len({package["chapter"] for package in packages}),
            "packages": len(packages),
            "cases": total_cases,
            "variants": total_variants,
            "failures": failures,
            "status": "passed" if failures == 0 else "failed",
        },
        "boundaries": [
            "服务层确定性验收，不连接业务库、不调用模型。",
            "跨方法/跨章只核对能力与规则绑定，不替代页面完整操作演示。",
            "真实未见题、延迟复测与真人试学另行验收。",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    report = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False))
    print(f"-> {args.output}")
    return 0 if report["summary"]["failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

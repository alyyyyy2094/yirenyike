"""生成教学视图覆盖台账：已演算 / 可展示 / 可交互 / 已浏览器验收。

只读演练所有注册演算法与示例，不访问数据库，不写业务账本。
用法：backend/.venv/Scripts/python.exe -B backend/tools/lesson_coverage.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.learning_examples.catalog import all_examples
from app.services.learning_interactive_examples import public_parameters
from app.services.learning_method_support import SUPPORTS
from app.services.learning_method_visuals import build_visualization
from app.services.learning_methods.registry import METHOD_CAPABILITIES, METHOD_NAMES
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.learning_verification_rules import method_rule_id
from app.services.teaching_runtime.lesson import (
    _METHOD_STEP_METHODS,
    _STEP_ALGORITHMS,
    event_visual,
)

TARGET = ROOT / "docs/engineering/coverage/lesson-coverage-2026-12-14.json"
INTERACTIVE = frozenset({
    "quick_partition", "bfs", "dfs", "shortest_path", "quick_sort", "sequential_list",
    "binary_search", "stack", "queue", "circular_queue", "linked_list", "doubly_linked",
    "bubble_sort", "insertion_sort", "selection_sort", "shell_sort", "binary_insert",
    "merge_sort_full", "radix_sort_full", "heap_sort",
    "bst", "avl_rotate", "tree_iterative", "tree_inorder", "tree_traversal", "forest_traversal",
    "prim", "kruskal", "topological", "critical_path", "bfs_shortest",
    "kmp_next", "hash_trace", "huffman", "huffman_decode", "complexity_growth",
})
BROWSER_VERIFIED = frozenset({
    "quick_partition", "bfs", "dfs", "shortest_path", "quick_sort", "sequential_list",
    "complexity_growth", "bubble_sort", "kruskal", "bst", "traversal_space",
    "binary_search", "stack", "tree_inorder", "kmp_next",
})
EXTRA_LABELS = {"kruskal": "Kruskal 最小生成树", "bst": "二叉排序树"}
# 这些方法名没有独立方法演示，但由已覆盖的演算算法承载同一教学视图。
ALIAS_ALGORITHM = {
    "dijkstra": "shortest_path", "floyd": "shortest_path", "floyd_each": "shortest_path",
    "doubly_delete": "doubly_linked", "doubly_insert": "doubly_linked", "doubly_links": "doubly_linked",
    "huffman_code": "huffman",
    "inorder": "tree_traversal", "preorder": "tree_traversal",
    "postorder": "tree_traversal", "levelorder": "tree_traversal",
}
PROBES = {
    "circular_queue": {"algorithm": "circular_queue", "capacity": 3, "operations": [1, 2, None]},
    "stack": {"algorithm": "stack", "stack_operations": ["push:A", "pop"]},
    "queue": {"algorithm": "queue", "operations": [1, None]},
    "sequential_list": {"algorithm": "sequential_list", "values": [20, 30, 40, 50],
                        "list_operations": ["insert:2:25"]},
    "complexity_growth": {"algorithm": "complexity_growth", "values": [8, 16]},
    "tree_inorder": {"algorithm": "tree_inorder", "root": "A",
                     "children": {"A": {"left": "B", "right": "C"}}},
    "bubble_sort": {"algorithm": "bubble_sort", "values": [3, 1, 2]},
    "insertion_sort": {"algorithm": "insertion_sort", "values": [3, 1, 2]},
    "quick_sort": {"algorithm": "quick_sort", "values": [3, 1, 2]},
    "kruskal": {"algorithm": "kruskal", "weighted_edges": [
        ["A", "B", 4], ["B", "D", 2], ["A", "C", 5], ["C", "D", 3],
    ]},
    "bst": {"algorithm": "bst", "values": [50, 20, 35, 70], "target": 35},
}


def _probe(arguments: dict) -> dict:
    args = {**arguments, "mode": "demonstrate"}
    args.pop("prediction", None)
    args.pop("challenge", None)
    args.pop("comparison", None)
    try:
        data = simulate_example(ExampleInput.model_validate(args))
    except ValueError as exc:
        return {"error": str(exc)[:160], "output_shapes": [], "lesson_adapter": None}
    artifact = {
        "artifact_id": "coverage", "status": "validated", "type": "simulate_example",
        "data": {**data, "parameters": public_parameters(args)},
    }
    visual = event_visual(artifact)
    shapes = [key for key in ("steps", "process_steps", "graph", "diagram") if data.get(key)]
    return {"error": None, "output_shapes": shapes, "lesson_adapter": visual["kind"] if visual else None}


def _rule_id(algorithm: str) -> str:
    if algorithm not in METHOD_CAPABILITIES:
        return ""
    try:
        return method_rule_id(METHOD_CAPABILITIES[algorithm], algorithm)
    except (KeyError, ValueError):
        return ""


def build_ledger() -> dict:
    registered = sorted(ExampleInput.model_json_schema()["properties"]["algorithm"]["enum"])
    examples = list(all_examples())
    rows = []
    for algorithm in registered:
        items = [item for item in examples if item.algorithm == algorithm]
        demos = [item for item in items if item.arguments.get("mode") == "demonstrate"]
        source = dict(demos[0].arguments) if demos else PROBES.get(algorithm)
        probed = _probe(source) if source else {
            "error": "缺少演示样例", "output_shapes": [], "lesson_adapter": None,
        }
        lesson_adapter = probed["lesson_adapter"]
        if algorithm in INTERACTIVE:
            interaction = "dedicated"
        elif lesson_adapter == "steps":
            interaction = "generic_edit"
        elif lesson_adapter:
            interaction = "playback"
        else:
            interaction = "none"
        status = {
            "已演算": True,
            "可展示": lesson_adapter is not None,
            "可交互": interaction != "none",
            "已浏览器验收": algorithm in BROWSER_VERIFIED,
        }
        gap = probed["error"] or (None if lesson_adapter else "尚无教学视图适配器")
        rows.append({
            "id": algorithm,
            "label": METHOD_NAMES.get(algorithm) or (items[0].title if items else EXTRA_LABELS.get(algorithm, algorithm)),
            "kind": "algorithm",
            "executor": True,
            "inputs": sorted({item.input_kind for item in items}),
            "demo_examples": [item.id for item in demos],
            "output_shapes": probed["output_shapes"],
            "lesson_adapter": lesson_adapter,
            "interaction": interaction,
            "interactive": interaction != "none",
            "browser_verified": algorithm in BROWSER_VERIFIED,
            "verifier": _rule_id(algorithm),
            "section_codes": sorted({
                code for item in items for code in item.section_codes
            } | ({SUPPORTS[algorithm].section_code} if algorithm in SUPPORTS else set())),
            "status": status,
            "gap": gap,
        })
    adapters = {row["id"]: row["lesson_adapter"] for row in rows}
    interactions = {row["id"]: row["interaction"] for row in rows}
    for method in sorted(set(METHOD_NAMES) - set(registered)):
        support = SUPPORTS.get(method)
        mapped_algorithm = ALIAS_ALGORITHM.get(method)
        lesson_adapter = None
        interaction = "none"
        shapes: list[str] = []
        chain: list[str] = []
        gap = None
        if method in _METHOD_STEP_METHODS:
            try:
                detail = build_visualization(method)
                artifact = {
                    "artifact_id": "coverage", "type": "demonstrate_method",
                    "status": "validated", "data": detail,
                }
                visual = event_visual(artifact)
                lesson_adapter = visual["kind"] if visual else None
                shapes = ["method_steps"] if lesson_adapter else []
                interaction = "method_playback" if lesson_adapter else "none"
                if not lesson_adapter:
                    gap = "方法演示缺少可投影步骤"
            except (KeyError, TypeError, ValueError) as exc:
                gap = str(exc)[:160]
        elif mapped_algorithm and adapters.get(mapped_algorithm):
            lesson_adapter = adapters[mapped_algorithm]
            interaction = interactions.get(mapped_algorithm, "none")
            shapes = [f"alias:{mapped_algorithm}"]
            chain = [mapped_algorithm]
        else:
            gap = "仅规则题，无方法演示步骤"
        rows.append({
            "id": method,
            "label": METHOD_NAMES.get(method, method),
            "kind": "method",
            "executor": False,
            "inputs": [support.diagram] if support else [],
            "demo_examples": [],
            "output_shapes": shapes,
            "lesson_adapter": lesson_adapter,
            "interaction": interaction,
            "mapped_algorithm": mapped_algorithm if chain else None,
            "interactive": False,
            "browser_verified": method in BROWSER_VERIFIED,
            "verifier": _rule_id(method),
            "section_codes": [support.section_code] if support else [],
            "status": {
                "已演算": False,
                "可展示": lesson_adapter is not None,
                "可交互": interaction != "none",
                "已浏览器验收": method in BROWSER_VERIFIED,
            },
            "gap": gap,
        })
    rows.sort(key=lambda row: row["id"])
    summary = {
        "total": len(rows),
        "algorithms": len(registered),
        "methods": len(rows) - len(registered),
        "已演算": sum(row["status"]["已演算"] for row in rows),
        "可展示": sum(row["status"]["可展示"] for row in rows),
        "可交互": sum(row["status"]["可交互"] for row in rows),
        "已浏览器验收": sum(row["status"]["已浏览器验收"] for row in rows),
        "steps_adapter": sum(row["lesson_adapter"] == "steps" for row in rows),
        "gaps": [row["id"] for row in rows if row["gap"]],
        "step_algorithms": sorted(_STEP_ALGORITHMS),
    }
    return {"version": 1, "generated": "2026-12-14", "summary": summary, "rows": rows}


if __name__ == "__main__":
    ledger = build_ledger()
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(ledger["summary"], ensure_ascii=False))

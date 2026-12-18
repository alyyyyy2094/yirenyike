"""错误做法反例搜索（EP-4）。

按适配器声明的小范围枚举输入（BFS：3～4 点、≤4 条边，无向），找到第一个
正确结果与错误结果不同的输入立即停止；返回 found / not_found / unsupported。
只有穷举并记录所有更小输入后才允许 is_minimal=true；当前实现不宣称最小，
一律 is_minimal=false（minimality=not_proven）。超时或超范围返回 unsupported，不编造。
"""
from __future__ import annotations

from itertools import combinations
import time
from typing import Any

from app.services.learning_error_rule_engine import ADAPTERS, simulate_rule
from app.services.learning_error_rules import rule_by_id

DEFAULT_BOUNDS = {"min_vertices": 3, "max_vertices": 4, "max_edges": 4}
MAX_SUPPORTED_VERTICES = 4
MAX_SUPPORTED_EDGES = 5
DEFAULT_TIME_LIMIT_SECONDS = 0.5


def _labels(count: int) -> list[str]:
    return [chr(ord("A") + index) for index in range(count)]


def _enumerate_bfs(bounds: dict[str, int]):
    min_vertices = int(bounds.get("min_vertices", 3))
    max_vertices = int(bounds.get("max_vertices", 4))
    max_edges = int(bounds.get("max_edges", 4))
    for vertex_count in range(min_vertices, max_vertices + 1):
        labels = _labels(vertex_count)
        pairs = list(combinations(labels, 2))
        max_for_graph = min(max_edges, len(pairs))
        for edge_count in range(1, max_for_graph + 1):
            for edges in combinations(pairs, edge_count):
                yield {
                    "vertices": labels,
                    "edges": [list(edge) for edge in edges],
                    "start": "A",
                    "directed": False,
                }


def find_counterexample(
    rule: str | dict[str, Any], bounds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    item = rule_by_id(rule) if isinstance(rule, str) else rule
    if not isinstance(item, dict):
        return {"status": "unsupported", "reason": "rule_not_found"}
    rule_id = str(item.get("id") or "")
    simulation = item.get("simulation")
    if item.get("kind") != "simulate" or not isinstance(simulation, dict):
        return {"status": "unsupported", "rule_id": rule_id, "reason": "not_simulate"}
    adapter_name = str(simulation.get("adapter") or "")
    if adapter_name not in ADAPTERS:
        return {
            "status": "unsupported", "rule_id": rule_id,
            "adapter": adapter_name, "reason": "adapter_not_registered",
        }
    if adapter_name != "bfs.late_marking":
        return {
            "status": "unsupported", "rule_id": rule_id,
            "adapter": adapter_name, "reason": "no_counterexample_enumerator",
        }
    requested = dict(simulation.get("counterexample_bounds") or {})
    if isinstance(bounds, dict):
        requested.update({key: value for key, value in bounds.items() if value is not None})
    min_vertices = int(requested.get("min_vertices", DEFAULT_BOUNDS["min_vertices"]))
    max_vertices = int(requested.get("max_vertices", DEFAULT_BOUNDS["max_vertices"]))
    max_edges = int(requested.get("max_edges", DEFAULT_BOUNDS["max_edges"]))
    if min_vertices < 2 or max_vertices > MAX_SUPPORTED_VERTICES or min_vertices > max_vertices:
        return {
            "status": "unsupported", "rule_id": rule_id,
            "reason": "bounds_out_of_supported_range",
            "bounds": {"min_vertices": min_vertices, "max_vertices": max_vertices,
                       "max_edges": max_edges},
        }
    if max_edges < 0 or max_edges > MAX_SUPPORTED_EDGES:
        return {
            "status": "unsupported", "rule_id": rule_id,
            "reason": "bounds_out_of_supported_range",
            "bounds": {"min_vertices": min_vertices, "max_vertices": max_vertices,
                       "max_edges": max_edges},
        }
    limit_seconds = float(requested.get("time_limit_seconds", DEFAULT_TIME_LIMIT_SECONDS))
    started = time.monotonic()
    checked = 0
    for input_data in _enumerate_bfs({"min_vertices": min_vertices, "max_vertices": max_vertices,
                                      "max_edges": max_edges}):
        if time.monotonic() - started > limit_seconds:
            return {
                "status": "unsupported", "rule_id": rule_id,
                "reason": "timeout", "checked": checked,
                "bounds": {"min_vertices": min_vertices, "max_vertices": max_vertices,
                           "max_edges": max_edges},
            }
        checked += 1
        simulated = simulate_rule(item, input_data)
        if simulated.get("status") == "ok" and simulated.get("differs"):
            return {
                "status": "found",
                "rule_id": rule_id,
                "adapter": adapter_name,
                "input": input_data,
                "correct": simulated.get("correct"),
                "wrong": simulated.get("wrong"),
                "difference": simulated.get("first_difference"),
                "checked": checked,
                "is_minimal": False,
                "minimality": "not_proven",
                "note": "首个差异输入即停止；未穷举所有更小输入，不宣称最小反例。",
            }
    return {
        "status": "not_found",
        "rule_id": rule_id,
        "adapter": adapter_name,
        "checked": checked,
        "bounds": {"min_vertices": min_vertices, "max_vertices": max_vertices,
                   "max_edges": max_edges},
        "is_minimal": False,
        "minimality": "not_proven",
    }

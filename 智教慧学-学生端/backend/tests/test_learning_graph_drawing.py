# -*- coding: utf-8 -*-
"""图算法确定性演算：DFS、Prim、拓扑排序与关键路径。"""
from __future__ import annotations

import unittest

from app.services.learning_examples.catalog import all_examples, validated_result

from app.services.learning_graph_drawing import (
    critical_path_trace,
    dfs_trace,
    prim_trace,
    topological_trace,
)
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.teaching_runtime.p4.preflight import unweighted_critical_activities


class GraphDrawingTests(unittest.TestCase):
    def test_dfs_visits_in_deterministic_order(self):
        result = dfs_trace([("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")], "A")
        self.assertEqual(result["order"], ["A", "B", "D", "C"])
        self.assertEqual(result["graph"]["nodes"], ["A", "B", "C", "D"])
        self.assertTrue(result["steps"])
        self.assertEqual(result["steps"][0]["active"], "A")

    def test_prim_builds_minimum_tree(self):
        result = prim_trace([("A", "B", 2), ("A", "C", 5), ("B", "C", 1)], "A")
        self.assertEqual(result["total"], 3)
        self.assertEqual({tuple(item) for item in result["selected_edges"]}, {("A", "B", 2), ("B", "C", 1)})
        self.assertTrue(result["steps"])

    def test_topological_order_and_cycle_rejection(self):
        result = topological_trace([("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")])
        self.assertEqual(result["order"], ["A", "B", "C", "D"])
        with self.assertRaises(ValueError):
            topological_trace([("A", "B"), ("B", "A")])

    def test_aoe_edge_table_retains_parallel_activities_and_missing_durations(self):
        missing, weighted = unweighted_critical_activities("A-B(2)、A-B(5)、B-C(3)、C-D")
        self.assertEqual(missing, [["C", "D"]])
        self.assertEqual(weighted, [["A", "B", 2], ["A", "B", 5], ["B", "C", 3]])
        result = simulate_example(ExampleInput.model_validate({
            "algorithm": "critical_path", "weighted_edges": weighted,
        }))
        self.assertEqual(len(result["graph"]["edges"]), 3)
        self.assertEqual(result["critical_edges"], [["A", "B", 5], ["B", "C", 3]])

    def test_critical_path_metrics(self):
        result = critical_path_trace([("A", "B", 2), ("A", "C", 3), ("B", "D", 4), ("C", "D", 2)])
        self.assertEqual(result["project"], 6)
        self.assertEqual(result["earliest"]["D"], 6)
        self.assertIn(["B", "D", 4], result["critical_edges"])

    def test_catalog_recomputes_all_demo_and_practice_contracts(self):
        for spec in all_examples():
            with self.subTest(example_id=spec.id):
                self.assertTrue(validated_result(spec.id)["steps"])
                self.assertNotIn("expected", spec.public())

    def test_simulate_example_exposes_graph_algorithms(self):
        cases = [
            ({"algorithm": "dfs", "edges": [["A", "B"], ["B", "C"]], "start": "A", "directed": False}, "dfs"),
            ({"algorithm": "prim", "weighted_edges": [["A", "B", 2], ["B", "C", 1]], "start": "A"}, "prim"),
            ({"algorithm": "topological", "edges": [["A", "B"], ["B", "C"]]}, "topological"),
            ({"algorithm": "critical_path", "weighted_edges": [["A", "B", 2], ["B", "C", 1]]}, "critical_path"),
        ]
        for payload, algorithm in cases:
            result = simulate_example(ExampleInput.model_validate(payload))
            self.assertEqual(result["algorithm"], algorithm)
            self.assertTrue(result["graph"]["nodes"])
            self.assertTrue(result["steps"])

    def test_tree_traversal_includes_renderable_diagram(self):
        result = simulate_example(ExampleInput.model_validate({
            "algorithm": "tree_traversal", "root": "A",
            "children": {"A": {"left": "B", "right": "C"}, "B": {"left": "D", "right": None}},
        }))
        self.assertEqual(result["diagram"]["kind"], "binary_tree")
        self.assertEqual(len(result["diagram"]["nodes"]), 4)
        self.assertEqual(len(result["diagram"]["edges"]), 3)


if __name__ == "__main__":
    unittest.main()

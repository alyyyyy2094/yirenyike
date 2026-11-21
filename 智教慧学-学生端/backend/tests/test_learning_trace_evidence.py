import unittest

from app.services.learning_trace_evidence import TraceInput, compare_trace


# 固定开发样例：B 和 C 都能发现 D，题面纠正后先处理 C。
DIAMOND = {"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]], "start": "A"}
TREE = {"algorithm": "tree_inorder", "root": "A",
        "children": {"A": {"left": "B", "right": "C"}, "B": {"left": None, "right": "D"}}}


class TraceEvidenceTests(unittest.TestCase):
    def test_final_only_cannot_locate_a_process_error(self):
        result = compare_trace(TraceInput.model_validate(DIAMOND))
        self.assertEqual(result["status"], "needs_steps")
        self.assertNotIn("expected", result)

    def test_observed_checkpoints_and_later_neighbor_order_correction(self):
        observed = [{"step": 3, "queue": ["C"]}, {"step": 6, "queue": ["B", "D", "D"]}]
        original = compare_trace(TraceInput.model_validate({**DIAMOND, "checkpoints": observed}))
        corrected = compare_trace(TraceInput.model_validate(
            {**DIAMOND, "checkpoints": observed, "neighbor_order": {"A": ["C", "B"]}}))
        self.assertEqual((original["step"], original["expected"]), (3, ["B"]))
        self.assertEqual((corrected["step"], corrected["expected"], corrected["vertex"]), (6, ["B", "D"], "D"))

    def test_bfs_expansion_mode_matches_node_step_semantics(self):
        result = compare_trace(TraceInput.model_validate({
            **DIAMOND, "step_mode": "expansion",
            "checkpoints": [{"step": 3, "queue": ["D"]}],
        }))
        self.assertEqual((result["status"], result["expected"]), ("difference", ["C", "D"]))
        self.assertEqual(result["rule"], "bfs.undirected.expansion.v1")

    def test_rejects_invalid_adjacency_order_and_invented_step_numbers(self):
        for extra in ({"neighbor_order": {"A": ["C"]}}, {"checkpoints": [{"step": 15, "queue": []}]}):
            with self.assertRaises(ValueError):
                compare_trace(TraceInput.model_validate({**DIAMOND, **extra}))

    def test_inorder_distinguishes_recursion_stack_visit_and_return(self):
        observations = [{"step": 3, "node": "B", "visited": ["B"], "stack": ["A", "B"]},
                        {"step": 6, "node": "D", "visited": ["B", "D"], "stack": ["A", "B"]},
                        {"step": 8, "visited": ["B", "A", "D"]}]
        original = compare_trace(TraceInput.model_validate({**TREE, "checkpoints": observations}))
        self.assertEqual((original["step"], original["field"], original["expected"]), (8, "visited", ["B", "D", "A"]))
        corrected = compare_trace(TraceInput.model_validate({**TREE, "checkpoints": observations,
            "children": {**TREE["children"], "B": {"left": "D", "right": None}}}))
        self.assertEqual((corrected["step"], corrected["field"], corrected["expected"]), (3, "node", "D"))

    def test_inorder_rejects_shared_child_cycle_disconnected_nodes_and_wrong_fields(self):
        for extra in (
            {"children": {"A": {"left": "B", "right": "C"}, "B": {"left": "C", "right": None}}},
            {"children": {"A": {"left": "B", "right": None}, "B": {"left": "A", "right": None}}},
            {"children": {"X": {"left": None, "right": None}}},
            {"checkpoints": [{"step": 3, "queue": ["B"]}]},
            {"checkpoints": [{"step": 13, "stack": []}]},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                compare_trace(TraceInput.model_validate({**TREE, **extra}))

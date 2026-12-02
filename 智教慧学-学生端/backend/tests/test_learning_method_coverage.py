"""全课程方法级覆盖矩阵与新增算例练法的只读回归。"""
import unittest

from app.services.learning_examples.catalog import get_example
from app.services.learning_interactive_examples import (
    available_forms,
    exercise,
    public_parameters,
)
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.learning_method_coverage import (
    STATUSES,
    build_method_coverage,
    markdown_report,
)


class MethodCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = build_method_coverage()
        cls.rows = {row["method"]: row for row in cls.data["methods"]}

    def test_matrix_has_47_method_level_rows(self):
        self.assertEqual(self.data["summary"]["total"], 47)
        self.assertEqual(len(self.rows), 47)
        self.assertEqual(len({row["method"] for row in self.data["methods"]}), 47)

    def test_statuses_are_explicit_and_no_silent_missing(self):
        for row in self.data["methods"]:
            self.assertIn(row["status"], STATUSES, row["method"])
            self.assertTrue(row["reason"], row["method"])
        self.assertEqual(self.data["summary"]["missing"], 0)

    def test_trace_ready_rows_have_example_and_practice_form(self):
        for row in self.data["methods"]:
            if row["status"] != "trace_ready":
                continue
            self.assertTrue(row["example_ids"], row["method"])
            self.assertTrue(row["practice_forms"], row["method"])

    def test_sample_methods_reach_trace_ready(self):
        for method in ("bfs", "quick_partition", "dijkstra", "floyd", "critical_path"):
            self.assertEqual(self.rows[method]["status"], "trace_ready", method)
        self.assertEqual(self.rows["dijkstra"]["practice_forms"], ["operation", "state", "fault"])
        self.assertEqual(self.rows["floyd"]["practice_forms"], ["operation", "state", "fault"])

    def test_registry_mapping_has_no_unmapped_micro_topic(self):
        registry = self.data["registry"]
        self.assertTrue(registry["ok"])
        self.assertEqual(registry["micro_without_rule"], [])
        self.assertEqual(registry["micro_without_graph_link"], [])

    def test_section_examples_stay_out_of_method_rows(self):
        section_ids = {row["example_id"] for row in self.data["section_examples"]}
        self.assertIn("stack-01", section_ids)
        self.assertIn("circular-queue-01", section_ids)
        self.assertNotIn("graph-shortest-01", section_ids)

    def test_markdown_contains_summary_and_gap_sections(self):
        text = markdown_report(self.data)
        self.assertIn("## 汇总", text)
        self.assertIn("## 逐方法矩阵", text)
        self.assertIn("## 缺口", text)
        self.assertIn("| 方法 | 小节 | 状态 |", text)


class SectionExamplePracticeTests(unittest.TestCase):
    def test_selection_sort_demo_recomputes_each_pass(self):
        example = get_example("selection-sort-01")
        result = simulate_example(ExampleInput(**example.arguments))
        self.assertEqual(result["algorithm"], "selection_sort")
        self.assertEqual(result["steps"][0]["values"], [5, 3, 8, 4, 2])
        self.assertEqual(result["steps"][1]["values"], [2, 3, 8, 4, 5])
        self.assertEqual(result["steps"][-1]["values"], [2, 3, 4, 5, 8])
        self.assertIn("选最小元素", result["steps"][1]["text"])

    def test_kmp_example_offers_step_order_practice(self):
        example = get_example("kmp-next-01")
        base = public_parameters(dict(example.arguments))
        self.assertEqual(available_forms(base), ["order"])
        order = exercise(base, "order")
        self.assertEqual(order["field"], "执行顺序")
        self.assertTrue(order["expected"])

    def test_generalized_list_example_offers_three_judgeable_forms(self):
        example = get_example("generalized-list-01")
        base = public_parameters(dict(example.arguments))
        self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
        operation = exercise(base, "operation")
        self.assertEqual(operation["field"], "项类型")
        self.assertEqual(operation["expected"], ["子表"])
        state = exercise(base, "state")
        self.assertEqual(state["expected"], ["长度=3", "深度=3"])
        fault = exercise(base, "fault")
        self.assertNotEqual(fault["expected"], fault["alternative"])


class ShortestPathPracticeTests(unittest.TestCase):
    def test_dijkstra_example_has_three_judgeable_forms(self):
        example = get_example("graph-shortest-01")
        base = public_parameters(dict(example.arguments))
        self.assertEqual(available_forms(base), ["operation", "state", "fault"])
        operation = exercise(base, "operation")
        self.assertEqual(operation["expected"], ["A"])
        self.assertTrue(operation["choices"])
        state = exercise(base, "state")
        self.assertEqual(state["field"], "距离表")
        self.assertIn("A=0", state["expected"])
        fault = exercise(base, "fault")
        self.assertNotEqual(fault["expected"], fault["alternative"])

    def test_floyd_example_uses_intermediate_vertex_wording(self):
        example = get_example("graph-floyd-01")
        base = public_parameters(dict(example.arguments))
        self.assertEqual(available_forms(base), ["operation", "state", "fault"])
        operation = exercise(base, "operation")
        self.assertIn("允许经过", operation["prompt"])
        self.assertEqual(operation["field"], "中间顶点")


class SortPracticeTests(unittest.TestCase):
    def test_sort_examples_have_three_or_four_judgeable_forms(self):
        expects = {
            "heap-sort-01": ["operation", "state", "fault", "order"],
            "merge-sort-01": ["operation", "state", "fault", "order"],
            "radix-sort-01": ["operation", "state", "fault"],
        }
        for example_id, forms in expects.items():
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), forms)
                state = exercise(base, "state")
                self.assertEqual(state["field"], "数组")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])
                operation = exercise(base, "operation")
                self.assertTrue(operation["field"])
                self.assertTrue(operation["expected"])


class HashPracticeTests(unittest.TestCase):
    def test_hash_examples_have_four_forms(self):
        for example_id in ("hash-chain-01", "hash-quadratic-01", "hash-double-01", "hash-rehash-01"):
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
                operation = exercise(base, "operation")
                self.assertEqual(operation["field"], "写入下标")
                state = exercise(base, "state")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])
                order = exercise(base, "order")
                self.assertEqual(len(order["expected"]), 3)


class TreeAndLinkedListPracticeTests(unittest.TestCase):
    def test_avl_example_has_four_forms(self):
        example = get_example("avl-rotate-01")
        base = public_parameters(dict(example.arguments))
        self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
        operation = exercise(base, "operation")
        self.assertEqual(operation["field"], "旋转类型")
        self.assertIn(operation["expected"][0], {"LL", "RR", "LR", "RL", "无"})
        state = exercise(base, "state")
        self.assertEqual(state["field"], "中序序列")
        fault = exercise(base, "fault")
        self.assertNotEqual(fault["expected"], fault["alternative"])

    def test_doubly_linked_examples_have_four_forms(self):
        for example_id in ("doubly-insert-01", "doubly-delete-01", "doubly-links-01"):
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
                operation = exercise(base, "operation")
                self.assertEqual(operation["field"], "指针更新")
                self.assertTrue(operation["expected"][0])
                state = exercise(base, "state")
                self.assertIn("A", state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class InsertionSortPracticeTests(unittest.TestCase):
    def test_shell_and_binary_insert_have_four_forms(self):
        expects = {
            "shell-sort-01": "增量",
            "binary-insert-01": "插入位置",
        }
        for example_id, field in expects.items():
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
                operation = exercise(base, "operation")
                self.assertEqual(operation["field"], field)
                self.assertTrue(operation["expected"])
                state = exercise(base, "state")
                self.assertEqual(len(state["expected"]), 7)
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class BTreePracticeTests(unittest.TestCase):
    def test_btree_and_bplus_have_four_forms(self):
        for example_id in ("btree-insert-01", "bplus-insert-01"):
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
                operation = exercise(base, "operation")
                self.assertEqual(operation["field"], "分裂提升关键字")
                self.assertEqual(operation["expected"], ["30"])
                state = exercise(base, "state")
                self.assertEqual(state["field"], "叶子层关键字")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class TreeTraversalPracticeTests(unittest.TestCase):
    def test_variant_examples_has_three_forms(self):
        expects = {
            "tree-preorder-01": ["A", "B", "D", "C"],
            "tree-postorder-01": ["D", "B", "C", "A"],
            "tree-levelorder-01": ["A", "B", "C", "D"],
        }
        for example_id, sequence in expects.items():
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault"])
                operation = exercise(base, "operation")
                self.assertEqual(operation["field"], "遍历节点")
                self.assertIn(operation["expected"][0], sequence)
                state = exercise(base, "state")
                self.assertEqual(state["expected"], sequence)
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class IterativeTraversalPracticeTests(unittest.TestCase):
    def test_iterative_examples_have_four_forms(self):
        for example_id in (
            "tree-preorder-iterative-01", "tree-inorder-iterative-01",
            "tree-postorder-iterative-01", "tree-threaded-inorder-01",
        ):
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
                operation = exercise(base, "operation")
                self.assertIn(operation["field"], {"访问节点", "中序后继"})
                self.assertTrue(operation["expected"])
                state = exercise(base, "state")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class BasicMethodPracticeTests(unittest.TestCase):
    def test_floyd_each_and_basic_methods(self):
        expects = {
            "graph-floyd-each-01": ["operation", "state", "fault"],
            "bracket-match-01": ["operation", "state", "fault", "order"],
            "expression-eval-01": ["operation", "state", "fault", "order"],
            "number-base-out-01": ["operation", "state", "fault", "order"],
            "number-base-in-01": ["operation", "state", "fault", "order"],
        }
        for example_id, forms in expects.items():
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), forms)
                state = exercise(base, "state")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class AdvancedPracticeTests(unittest.TestCase):
    def test_sparse_multiway_and_external_sort_examples(self):
        expects = {
            "sparse-triple-01": ["operation", "state", "fault"],
            "sparse-cross-01": ["operation", "state", "fault"],
            "multiway-merge-01": ["operation", "state", "fault", "order"],
            "replacement-selection-01": ["operation", "state", "fault", "order"],
            "loser-tree-01": ["operation", "state", "fault", "order"],
        }
        for example_id, forms in expects.items():
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), forms)
                state = exercise(base, "state")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


class FinalMethodPracticeTests(unittest.TestCase):
    def test_final_three_examples_have_four_forms(self):
        for example_id in ("huffman-decode-01", "forest-traversal-01", "bfs-shortest-01"):
            with self.subTest(example_id=example_id):
                example = get_example(example_id)
                base = public_parameters(dict(example.arguments))
                self.assertEqual(available_forms(base), ["operation", "state", "fault", "order"])
                operation = exercise(base, "operation")
                self.assertTrue(operation["expected"])
                state = exercise(base, "state")
                self.assertTrue(state["expected"])
                fault = exercise(base, "fault")
                self.assertNotEqual(fault["expected"], fault["alternative"])


if __name__ == "__main__":
    unittest.main()

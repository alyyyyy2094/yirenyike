"""算法内核单一来源：注册表、算法入口、规则旧路径与 golden 基线。

本测试只做结构和固定输入校验，不启动数据库、Redis 或模型。
"""
from __future__ import annotations

import ast
import importlib
import unittest
from pathlib import Path

from app.services.learning_algorithms import (
    external,
    graph,
    hash as hash_mod,
    huffman,
    sort,
    sparse,
    string,
    tree,
)
from app.services.learning_algorithms.linked_list import doubly_delete, doubly_insert, doubly_links
from app.services.learning_methods.registry import METHOD_NAMES

SERVICES = Path(__file__).resolve().parents[1] / "app" / "services"

# 方法注册表 -> 唯一算法入口。新增方法时必须同步这里和对应算法模块。
METHOD_ENTRIES = {
    "bfs": ("app.services.learning_algorithms.graph", "bfs_trace"),
    "dfs": ("app.services.learning_algorithms.graph", "dfs_trace"),
    "floyd": ("app.services.learning_algorithms.graph", "floyd_rounds"),
    "dijkstra": ("app.services.learning_algorithms.graph", "solve_graph"),
    "floyd_each": ("app.services.learning_algorithms.graph", "floyd_rounds"),
    "preorder": ("app.services.learning_algorithms.tree", "preorder"),
    "inorder": ("app.services.learning_algorithms.tree", "inorder"),
    "postorder": ("app.services.learning_algorithms.tree", "postorder"),
    "levelorder": ("app.services.learning_algorithms.tree", "levelorder"),
    "bracket_match": ("app.services.learning_algorithms.string", "bracket_match"),
    "binary_number": ("app.services.learning_algorithms.tree", "binary_number_relations"),
    "quick_partition": ("app.services.learning_algorithms.sort", "quick_partition_trace"),
    "prim": ("app.services.learning_algorithms.graph", "prim_trace"),
    "shell_sort": ("app.services.learning_algorithms.sort", "shell_pass"),
    "binary_insert": ("app.services.learning_algorithms.sort", "binary_insert_position"),
    "heap_sort": ("app.services.learning_algorithms.sort", "heap_sort_steps"),
    "expression_eval": ("app.services.learning_algorithms.string", "evaluate_postfix"),
    "number_base_out": ("app.services.learning_algorithms.number", "format_base"),
    "number_base_in": ("app.services.learning_algorithms.number", "parse_base"),
    "hash_chain": ("app.services.learning_algorithms.hash", "chain_buckets"),
    "hash_quadratic": ("app.services.learning_algorithms.hash", "quadratic_probe"),
    "hash_double": ("app.services.learning_algorithms.hash", "double_hash_probe"),
    "hash_rehash": ("app.services.learning_algorithms.hash", "rehash_probe"),
    "inorder_iterative": ("app.services.learning_algorithms.tree", "iterative_trace"),
    "preorder_iterative": ("app.services.learning_algorithms.tree", "iterative_trace"),
    "huffman_decode": ("app.services.learning_algorithms.huffman", "huffman_decode"),
    "merge_sort_full": ("app.services.learning_algorithms.sort", "merge_sort_passes"),
    "radix_sort_full": ("app.services.learning_algorithms.sort", "radix_passes"),
    "traversal_space": ("app.services.learning_algorithms.tree", "space_complexity"),
    "sparse_triple": ("app.services.learning_algorithms.sparse", "sparse_triple_table"),
    "sparse_cross": ("app.services.learning_algorithms.sparse", "cross_link"),
    "threaded_inorder": ("app.services.learning_algorithms.tree", "threaded_inorder"),
    "postorder_iterative": ("app.services.learning_algorithms.tree", "iterative_trace"),
    "huffman_optimality": ("app.services.learning_algorithms.huffman", "huffman_fact"),
    "critical_path": ("app.services.learning_algorithms.graph", "critical_path_metrics"),
    "avl_rotate": ("app.services.learning_algorithms.tree", "avl_rotation"),
    "btree_order": ("app.services.learning_algorithms.tree", "btree_bound"),
    "bplus_order": ("app.services.learning_algorithms.tree", "bplus_fact"),
    "multiway_merge": ("app.services.learning_algorithms.sparse", "multiway_order"),
    "replacement_selection": ("app.services.learning_algorithms.external", "replacement_selection_trace"),
    "loser_tree": ("app.services.learning_algorithms.external", "loser_tree_trace"),
    "huffman_code": ("app.services.learning_algorithms.huffman", "huffman_codes"),
    "doubly_insert": ("app.services.learning_algorithms.linked_list", "doubly_insert"),
    "doubly_delete": ("app.services.learning_algorithms.linked_list", "doubly_delete"),
    "doubly_links": ("app.services.learning_algorithms.linked_list", "doubly_links"),
}

# 旧模块只允许转导出；这些名字若重新定义，说明又出现第二份实现。
LEGACY_ALGORITHM_NAMES = {
    "learning_method_support.py": {
        "build_max_heap", "heap_sort_first_pass", "heap_sort_steps", "selection_sort_steps",
        "chain_buckets", "quadratic_probe", "double_hash_probe", "rehash_probe",
        "iterative_trace", "threaded_inorder", "huffman_codes", "huffman_decode",
        "merge_sort_passes", "radix_passes", "sparse_triple_table", "critical_path_metrics",
        "avl_rotation", "btree_bound", "bplus_fact", "replacement_selection_trace",
        "loser_tree_trace", "evaluate_postfix", "format_base", "parse_base",
    },
    "learning_example_algorithms.py": {
        "bfs_trace", "linear_probe_trace", "quick_partition_trace", "binary_search_trace",
        "huffman_trace", "circular_queue_trace", "queue_trace", "stack_trace",
        "kmp_match_trace", "shortest_path_trace",
    },
    "learning_graph_drawing.py": {"dfs_trace", "prim_trace", "topological_trace", "critical_path_trace"},
    "learning_shortest_path.py": {"solve_graph"},
}

RULE_DUPLICATES = {
    "rules/ch3.py": {"_ExprNode", "_expr_infix", "_expr_postfix", "_expr_preorder", "_random_expr", "_eval_expr"},
    "rules/ch4.py": {"_kmp_next"},
    "rules/ch5.py": {
        "_random_tree", "_tree_height", "_tree_edges", "_BinNode", "_build_bin",
        "_preorder", "_inorder", "_postorder", "_levelorder", "_tree_text",
        "_iterative_traversal_trace", "_huffman_codes",
    },
    "rules/ch7.py": {
        "_hash_chain_buckets", "_quadratic_probe_trace", "_double_hash_trace", "_next_prime",
    },
    "rules/ch8.py": {
        "_insertion_pass", "_bubble_pass", "_selection_pass", "_sift_down",
        "_build_max_heap", "_heap_sort_first_pass", "_merge_ordered", "_merge_sort_passes",
        "_radix_passes", "_partition_once", "_shell_pass",
    },
}


def _top_level_functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }


class AlgorithmSingleSourceTests(unittest.TestCase):
    def test_every_registered_method_has_exactly_one_entry(self):
        self.assertEqual(set(METHOD_ENTRIES), set(METHOD_NAMES))
        for method, (module_name, attribute) in METHOD_ENTRIES.items():
            with self.subTest(method=method):
                module = importlib.import_module(module_name)
                self.assertTrue(callable(getattr(module, attribute)))

    def test_legacy_modules_only_reexport(self):
        for filename, forbidden in LEGACY_ALGORITHM_NAMES.items():
            with self.subTest(filename=filename):
                defined = _top_level_functions(SERVICES / filename)
                self.assertFalse(defined & forbidden, defined & forbidden)

    def test_rules_do_not_define_algorithm_duplicates(self):
        for relative, forbidden in RULE_DUPLICATES.items():
            with self.subTest(relative=relative):
                defined = _top_level_functions(SERVICES / relative)
                self.assertFalse(defined & forbidden, defined & forbidden)

    def test_algorithm_modules_do_not_redeclare_entries(self):
        names: dict[str, str] = {}
        for module_name, attribute in METHOD_ENTRIES.values():
            if module_name in names:
                continue
            names[module_name] = attribute
        for module_name, attribute in names.items():
            module = importlib.import_module(module_name)
            self.assertTrue(callable(getattr(module, attribute)), module_name)

    def test_legacy_paths_point_to_new_entries(self):
        from app.services import learning_example_algorithms, learning_generalized_list
        from app.services import learning_graph_drawing, learning_method_support, learning_shortest_path
        from app.services.rules import ch8

        self.assertIs(learning_method_support.huffman_codes, huffman.huffman_codes)
        self.assertIs(learning_method_support.critical_path_metrics, graph.critical_path_metrics)
        self.assertIs(learning_example_algorithms.bfs_trace, graph.bfs_trace)
        self.assertIs(learning_example_algorithms.quick_partition_trace, sort.quick_partition_trace)
        self.assertIs(learning_shortest_path.solve_graph, graph.solve_graph)
        self.assertIs(learning_graph_drawing.dfs_trace, graph.dfs_trace)
        self.assertIs(learning_generalized_list.generalized_list_trace, sparse.generalized_list_trace)
        self.assertIs(ch8._build_max_heap, sort.build_max_heap)

    def test_golden_fixed_inputs(self):
        self.assertEqual(sort.heap_sort_steps([3, 1, 2])[-1]["values"], [1, 2, 3])
        self.assertEqual(sort.quick_partition_once([5, 3, 8, 1, 9, 2]), [2, 3, 1, 5, 9, 8])
        self.assertEqual(sort.merge_sort_passes([3, 1, 2])[-1], [1, 2, 3])
        self.assertEqual(sort.radix_passes([170, 45, 75, 90, 802, 24, 2, 66])[-1],
                         [2, 24, 45, 66, 75, 90, 170, 802])
        self.assertEqual(hash_mod.quadratic_probe(11, [1, 12]), [[1], [1, 2]])
        self.assertEqual(huffman.huffman_codes([1, 1]), {"A": "0", "B": "1"})
        self.assertEqual(huffman.huffman_wpl({"A": "0", "B": "1"}, {"A": 1, "B": 1}), 2)
        self.assertEqual(tree.avl_rotation([30, 20, 10]), "LL")
        self.assertEqual(graph.bfs_trace([(1, 2), (1, 3), (2, 4), (3, 4)], 1)[0], [1, 2, 3, 4])
        self.assertEqual(graph.dfs_trace([(1, 2), (1, 3), (2, 4), (3, 4)], 1)["order"], [1, 2, 4, 3])
        self.assertEqual(graph.solve_graph([1, 2, 3], [
            {"source": 1, "target": 2, "weight": 2},
            {"source": 1, "target": 3, "weight": 5},
            {"source": 2, "target": 3, "weight": 1},
        ], 1, "dijkstra", False)[0][3], 3)
        self.assertEqual(graph.critical_path_metrics(3, [(1, 2, 2), (2, 3, 3)])["project"], 5)
        self.assertEqual(sparse.sparse_triple_table([(1, 2, 5), (0, 1, 3)], transpose=True),
                         [(1, 0, 3), (2, 1, 5)])
        self.assertEqual(string.kmp_next("abaabc"), [0, 1, 1, 2, 2, 3])
        self.assertEqual(string.evaluate_postfix("3 4 +"), 7)
        self.assertEqual(external.replacement_selection_trace([4, 2, 7, 1, 5, 3], 2)[0],
                         [[2, 4, 7], [1, 3, 5]])
        self.assertEqual(doubly_insert(["A", "B", "C"], 1)["order"], ["A", "X", "B", "C"])
        self.assertEqual(doubly_delete(["A", "X", "B", "C"], 1)["order"], ["A", "B", "C"])


if __name__ == "__main__":
    unittest.main()

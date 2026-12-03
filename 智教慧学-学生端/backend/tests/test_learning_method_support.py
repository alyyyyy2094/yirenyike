"""A602 新增方法独立复算、步骤与边界用例。"""
import json
import unittest

from app.services import learning_method_support as support
from tools.runbook.check_method_support import DEFAULT_COVERAGE, validate


class MethodSupportBoundaryTests(unittest.TestCase):
    def test_registry_covers_all_p6_methods(self):
        coverage = json.loads(DEFAULT_COVERAGE.read_text(encoding="utf-8"))
        self.assertEqual(validate(coverage), [])
        self.assertEqual(len(support.SUPPORTS), 26)

    def test_expression_and_number_base_boundaries(self):
        self.assertEqual(support.evaluate_postfix("3 4 +"), 7)
        self.assertEqual(support.evaluate_postfix("34+"), 7)
        self.assertEqual(len(support.expression_steps("3 4 +")), 3)
        self.assertEqual(support.format_base(255, 16), "FF")
        self.assertEqual(support.parse_base("FF", 16), 255)
        self.assertEqual(support.format_base(0, 2), "0")
        self.assertTrue(support.base_steps(0, 2))
        with self.assertRaises(ValueError):
            support.format_base(-1, 2)

    def test_heap_and_hash_boundaries(self):
        self.assertEqual(support.build_max_heap([3, 1, 2])[0], 3)
        self.assertEqual(support.heap_sort_first_pass([3, 1, 2])[-1], 3)
        self.assertEqual(support.heap_sort_steps([3, 1, 2])[-1]["values"], [1, 2, 3])
        self.assertEqual(support.chain_buckets(7, [15, 22]), [[], [22, 15], [], [], [], [], []])
        self.assertEqual(len(support.chain_steps(7, [15, 22])), 2)
        self.assertTrue(support.quadratic_probe(11, [1, 12]))
        self.assertTrue(support.double_hash_probe(11, [1, 12]))
        self.assertEqual(support.rehash_probe(7, [1, 8])[0], 17)
        with self.assertRaises(ValueError):
            support.quadratic_probe(2, [0, 1, 2])

    def test_tree_traversal_and_threading_boundaries(self):
        tree = (2, (1, None, None), (3, None, None))
        self.assertEqual(support.iterative_trace(tree, "inorder")[0], [1, 2, 3])
        self.assertEqual(support.iterative_trace(tree, "preorder")[0], [2, 1, 3])
        self.assertEqual(support.iterative_trace(tree, "postorder")[0], [1, 3, 2])
        self.assertEqual(support.iterative_trace(None, "inorder"), ([], []))
        self.assertEqual(support.threaded_inorder(tree), [1, 2, 3])
        self.assertEqual(support.threaded_steps(tree)[-1]["successor"], None)

    def test_huffman_boundaries(self):
        codes = support.huffman_codes([1, 1])
        self.assertEqual(set(codes), {"A", "B"})
        self.assertTrue(all(len(code) == 1 for code in codes.values()))
        self.assertEqual(support.huffman_decode(codes, "01"), "AB")
        self.assertEqual(support.huffman_wpl(codes, {"A": 1, "B": 1}), 2)
        self.assertTrue(support.huffman_fact("哈夫曼编码是一种前缀码"))
        self.assertFalse(support.huffman_fact("哈夫曼树一定是唯一的"))
        with self.assertRaises(ValueError):
            support.huffman_decode({"0": "A"}, "1")

    def test_sorting_and_merge_boundaries(self):
        self.assertEqual(support.merge_sort_passes([3, 1, 2])[-1], [1, 2, 3])
        self.assertEqual(support.merge_sort_passes([]), [])
        self.assertEqual(support.radix_passes([100, 10])[-1], [10, 100])
        self.assertEqual(support.radix_passes([]), [])
        self.assertEqual(support.multiway_order([[1, 3], [2]]), [1, 2, 3])
        self.assertEqual(support.multiway_order([]), [])
        self.assertTrue(support.merge_steps([3, 1, 2]))
        self.assertTrue(support.radix_steps([100, 10]))

    def test_sparse_matrix_boundaries(self):
        entries = [(1, 2, 5), (0, 1, 3)]
        self.assertEqual(support.sparse_triple_table(entries), [(0, 1, 3), (1, 2, 5)])
        self.assertEqual(support.sparse_triple_table(entries, transpose=True), [(1, 0, 3), (2, 1, 5)])
        self.assertEqual(support.sparse_triple_table([]), [])
        self.assertEqual(support.cross_link(2, 3), "第 2 行链表和第 3 列链表")

    def test_critical_path_and_avl_boundaries(self):
        metrics = support.critical_path_metrics(3, [(1, 2, 2), (2, 3, 3)])
        self.assertEqual(metrics["project"], 5)
        self.assertEqual(metrics["earliest"], {1: 0, 2: 2, 3: 5})
        self.assertEqual(metrics["critical"], [(1, 2), (2, 3)])
        self.assertEqual(support.avl_rotation([30, 20, 10]), "LL")
        self.assertEqual(support.avl_rotation([10, 20, 30]), "RR")
        self.assertEqual(support.avl_rotation([30, 10, 20]), "LR")
        self.assertEqual(support.avl_rotation([10, 30, 20]), "RL")

    def test_btree_bplus_and_external_sort_boundaries(self):
        self.assertEqual(support.btree_bound(3, "min_keys"), 1)
        self.assertEqual(support.btree_bound(6, "max_children"), 6)
        with self.assertRaises(ValueError):
            support.btree_bound(2, "max_keys")
        self.assertTrue(support.bplus_fact("B+ 树的叶子结点都在同一层"))
        self.assertFalse(support.bplus_fact("B+ 树不支持范围查询"))
        self.assertEqual(support.replacement_average(1), 2)
        self.assertEqual(support.loser_comparisons(4), 2)
        with self.assertRaises(ValueError):
            support.loser_comparisons(6)

    def test_space_complexity_boundaries(self):
        self.assertEqual(support.space_complexity("tree_recursive", height=5), "O(h)")
        self.assertEqual(support.space_complexity("graph_bfs", n=100), "O(n)")
        with self.assertRaises(ValueError):
            support.space_complexity("unknown")

    def test_all_method_visualizations_are_renderable(self):
        from app.services.learning_method_visuals import build_visualization, list_methods
        rows = list_methods()
        self.assertEqual(len(rows), 26)
        for row in rows:
            detail = build_visualization(row["method"])
            self.assertEqual(detail["method"], row["method"])
            self.assertTrue(detail["steps"], row["method"])
            self.assertIn(detail["diagram"]["kind"], {"binary_tree", "rotation", "table", "timeline"})
        avl = build_visualization("avl_rotate")
        self.assertEqual(avl["diagram"]["kind"], "rotation")
        self.assertEqual(len(avl["diagram"]["nodes"]), 3)
        replacement = build_visualization("replacement_selection")
        self.assertEqual(replacement["steps"][-1]["runs"], [[2, 4, 7], [1, 3, 5]])


if __name__ == "__main__":
    unittest.main()

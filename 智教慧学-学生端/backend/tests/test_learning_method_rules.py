"""细方法确定性规则：目标路由、规则注册、变式签名与关键算法口径。"""
import unittest

from types import SimpleNamespace

from app.schemas.learning_goal import GoalSummary
from app.services.learning_general_resources import _merge_textbook_bodies
from app.services.learning_goal_focus import known_focus_gaps
from app.services.learning_goal_plan import build_goal_plan
from app.services.learning_section_rules import _build_max_heap, _heap_sort_first_pass, _partition_once
from app.services.learning_target_service import build_index
from app.services.learning_verification_rules import generate_variants, method_rule_id


SECTIONS = (
    "3.2 栈的应用",
    "5.2 二叉树的定义、性质与存储",
    "5.3 二叉树的遍历",
    "5.6 哈夫曼树与哈夫曼编码",
    "6.4 最小生成树",
    "6.5 最短路径",
    "8.2 插入排序",
    "8.3 交换排序",
    "8.4 选择排序",
)
GRAPH = {
    "nodes": [
        {"id": "chapter", "uid": "chapter", "name": "第1章 测试", "type": "Chapter"},
        *[
            {"id": f"s{index}", "uid": f"s{index}", "name": name, "type": "Chapter"}
            for index, name in enumerate(SECTIONS)
        ],
    ],
    "edges": [
        {"source": "chapter", "target": f"s{index}", "relationship_name": "包含"}
        for index in range(len(SECTIONS))
    ],
}
METHOD_CASES = (
    ("独立完成中序遍历", "inorder", "section.5.3", "5.3"),
    ("独立完成先序遍历", "preorder", "section.5.3", "5.3"),
    ("独立完成后序遍历", "postorder", "section.5.3", "5.3"),
    ("按层次遍历二叉树", "levelorder", "section.5.3", "5.3"),
    ("括号匹配", "bracket_match", "section.3.2", "3.2"),
    ("完全二叉树的编号和结点数", "binary_number", "section.5.2", "5.2"),
    ("快速排序第一次划分", "quick_partition", "section.8.3", "8.3"),
    ("Prim 最小生成树", "prim", "section.6.4", "6.4"),
    ("希尔排序", "shell_sort", "section.8.2", "8.2"),
    ("折半插入排序", "binary_insert", "section.8.2", "8.2"),
    ("堆排序建堆与第一趟", "heap_sort", "section.8.4", "8.4"),
    ("生成哈夫曼编码", "huffman_code", "tree.huffman_wpl", "5.6"),
    ("用 Floyd 每一轮更新距离矩阵", "floyd_each", "section.6.5", "6.5"),
)


class MethodRoutingTests(unittest.TestCase):
    def test_background_and_compatible_teaching_request_do_not_block_real_goal(self):
        index = build_index(GRAPH)
        summary = GoalSummary(status="intent", object="哈夫曼编码", action="写编码",
                              constraints=[{"text": "基础不好", "quote": "我基础不好"}])
        goal = "我基础不好，想学会写哈夫曼编码。先讲一个例子，再让我做两道新题。"
        plan = build_goal_plan(index, 10, [goal], summary)
        self.assertEqual(plan.method, "huffman_code")
        self.assertEqual(plan.preferences, ["我基础不好", "先讲一个例子"])
        self.assertFalse(plan.conditions)
        self.assertFalse(plan.blockers)
        self.assertTrue(build_goal_plan(index, 10, [goal.replace("两道", "三道")], summary).blockers)

    def test_fine_methods_route_to_reviewed_sections(self):
        for text, method, _, section in METHOD_CASES:
            with self.subTest(text=text):
                draft = build_goal_plan(
                    build_index(GRAPH), 10, [text],
                    GoalSummary(status="intent", object="数据结构", action="练习"),
                )
                self.assertEqual(draft.method, method)
                self.assertEqual(draft.scope.section_name.split()[0], section)
                self.assertEqual(draft.verification_gap, "")
                self.assertEqual(known_focus_gaps(text), [])

    def test_floyd_each_and_single_round_are_distinct(self):
        index = build_index(GRAPH)
        summary = GoalSummary(status="intent", object="最短路径", action="练习")
        each = build_goal_plan(index, 10, ["用 Floyd 每一轮更新距离矩阵"], summary)
        single = build_goal_plan(index, 10, ["用 Floyd 指定一轮更新距离矩阵"], summary)
        self.assertEqual(each.method, "floyd_each")
        self.assertEqual(single.method, "floyd")


class MethodRuleTests(unittest.TestCase):
    def test_every_method_generates_three_unseen_style_variants(self):
        for _, method, capability, _ in METHOD_CASES:
            with self.subTest(method=method):
                variants = generate_variants(capability, 3, f"test:{method}", method=method, minimum=3)
                self.assertEqual(len(variants), 3)
                self.assertEqual(len({item.signature for item in variants}), 3)
                for item in variants:
                    self.assertEqual(item.source["instance"]["method"], method)
                    if method == "huffman_code":
                        facts = item.source["instance"]
                        self.assertEqual(item.answer.split(","), [facts["codes"][label] for label in item.answer_fields])
                    else:
                        self.assertTrue(item.options[item.answer].strip())
                        self.assertIn(item.answer, item.options)
                    self.assertTrue(item.description)
                    self.assertTrue(item.explanation)
                replay = generate_variants(capability, 3, f"test:{method}", method=method, minimum=3)
                self.assertEqual([item.signature for item in variants],
                                 [item.signature for item in replay])

    def test_method_rule_registry_matches_capability(self):
        for _, method, capability, _ in METHOD_CASES:
            with self.subTest(method=method):
                self.assertTrue(method_rule_id(capability, method))

    def test_huffman_variant_identity_uses_tree_shape_not_letters_or_weights(self):
        variants = generate_variants("tree.huffman_wpl", 10, "different-trees", method="huffman_code")
        shapes = set()
        for item in variants:
            graph = item.diagram
            leaves = {node["id"]: node["label"] for node in graph["nodes"] if node["label"] not in ("", "根")}
            branches = {edge["to"]: (edge["from"], edge["label"]) for edge in graph["edges"]}
            paths = {}
            for leaf, label in leaves.items():
                path = ""
                while leaf != graph["root"]:
                    leaf, bit = branches[leaf]
                    path = bit + path
                paths[label] = path
            self.assertEqual(paths, item.source["instance"]["codes"])
            shapes.add(tuple(sorted(paths.values())))
        self.assertEqual(len(shapes), len(variants))

    def test_quick_partition_uses_low_high_first_pivot(self):
        self.assertEqual(_partition_once([5, 3, 8, 1, 9, 2]), [2, 3, 1, 5, 9, 8])

    def test_heap_sort_build_and_first_pass_match_reference(self):
        variants = generate_variants("section.8.4", 8, "heap-sort", method="heap_sort", minimum=8)
        modes = set()
        for item in variants:
            instance = item.source["instance"]
            modes.add(instance["mode"])
            expected = (_build_max_heap(instance["values"]) if instance["mode"] == "build"
                        else _heap_sort_first_pass(instance["values"]))
            self.assertEqual(instance["result"], expected)
            self.assertEqual(item.options[item.answer], " ".join(map(str, expected)))
            if instance["mode"] == "build":
                self.assertEqual(expected[0], max(expected))
            else:
                self.assertEqual(expected[-1], max(instance["values"]))
        self.assertEqual(modes, {"build", "first"})


class TextbookMergeTests(unittest.TestCase):
    def test_overlapping_chunks_merge_once_and_keep_one_heading(self):
        rows = [
            (SimpleNamespace(id=1), "### 5.6 哈夫曼树与哈夫曼编码**路径**是分支序列。**WPL** 是叶子带权路径长度之和。"),
            (SimpleNamespace(id=2), "### 5.6 哈夫曼树与哈夫曼编码**WPL** 是叶子带权路径长度之和。**哈夫曼树**是 WPL 最小的二叉树。"),
            (SimpleNamespace(id=3), "**哈夫曼树**是 WPL 最小的二叉树。哈夫曼编码把字符作为叶子。"),
        ]
        merged = _merge_textbook_bodies(rows, "5.6 哈夫曼树与哈夫曼编码")
        self.assertTrue(merged.startswith("## 5.6 哈夫曼树与哈夫曼编码\n\n**路径**"))
        self.assertEqual(merged.count("WPL** 是叶子带权路径长度之和"), 1)
        self.assertEqual(merged.count("哈夫曼树**是 WPL 最小的二叉树"), 1)
        self.assertNotIn("###", merged)


if __name__ == "__main__":
    unittest.main()

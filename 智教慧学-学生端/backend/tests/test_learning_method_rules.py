"""细方法确定性规则：目标路由、规则注册、变式签名与关键算法口径。"""
import math
import unittest
from types import SimpleNamespace

from app.schemas.learning_goal import GoalSummary
from app.services.learning_example_algorithms import linear_probe_trace
from app.services.learning_general_resources import _merge_textbook_bodies
from app.services.learning_goal_focus import METHOD_NAMES, known_focus_gaps
from app.services.learning_goal_plan import build_goal_plan
from app.services.learning_practice_warmups import practice_warmup
from app.services.learning_reading_guide import reading_focus, reading_guide
from app.services.learning_section_rules import (
    _build_max_heap,
    _double_hash_trace,
    _hash_chain_buckets,
    _heap_sort_first_pass,
    _merge_sort_passes,
    _partition_once,
    _quadratic_probe_trace,
    _radix_passes,
)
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
    "8.5 归并排序",
    "8.6 基数排序",
    "7.4 散列表",
    "1.5 空间复杂度",
    "4.2 数组与特殊矩阵的压缩存储",
    "6.6 拓扑排序与关键路径",
    "7.3 树形结构的查找",
    "8.7 外部排序",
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
    ("后缀表达式求值", "expression_eval", "section.3.2", "3.2"),
    ("十进制转二进制", "number_base_out", "section.3.2", "3.2"),
    ("二进制转十进制", "number_base_in", "section.3.2", "3.2"),
    ("链地址法插入", "hash_chain", "section.7.4", "7.4"),
    ("二次探测插入", "hash_quadratic", "section.7.4", "7.4"),
    ("双重散列插入", "hash_double", "section.7.4", "7.4"),
    ("再散列", "hash_rehash", "section.7.4", "7.4"),
    ("非递归中序遍历", "inorder_iterative", "section.5.3", "5.3"),
    ("非递归先序遍历", "preorder_iterative", "section.5.3", "5.3"),
    ("哈夫曼解码", "huffman_decode", "tree.huffman_wpl", "5.6"),
    ("完整二路归并排序", "merge_sort_full", "section.8.5", "8.5"),
    ("基数排序第二趟", "radix_sort_full", "section.8.6", "8.6"),
    ("遍历算法的空间复杂度", "traversal_space", "section.1.5", "1.5"),
    ("稀疏矩阵三元组", "sparse_triple", "section.4.2", "4.2"),
    ("稀疏矩阵十字链表", "sparse_cross", "section.4.2", "4.2"),
    ("中序线索化", "threaded_inorder", "section.5.3", "5.3"),
    ("非递归后序遍历", "postorder_iterative", "section.5.3", "5.3"),
    ("哈夫曼最优性", "huffman_optimality", "tree.huffman_wpl", "5.6"),
    ("关键路径", "critical_path", "section.6.6", "6.6"),
    ("AVL 旋转", "avl_rotate", "section.7.3", "7.3"),
    ("B 树阶与关键字", "btree_order", "section.7.3", "7.3"),
    ("B+ 树结构", "bplus_order", "section.7.3", "7.3"),
    ("多路归并", "multiway_merge", "section.8.5", "8.5"),
    ("置换—选择", "replacement_selection", "section.8.7", "8.7"),
    ("败者树", "loser_tree", "section.8.7", "8.7"),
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
    def test_each_registered_method_has_a_reading_position_and_distinct_warmup(self):
        resource = SimpleNamespace(title="公开教材", version="test",
                                   content={"body": "按当前方法逐步推导。"})
        for method in METHOD_NAMES:
            with self.subTest(method=method):
                run = SimpleNamespace(planning_input={"general_method": method})
                guide = reading_guide(run, resource)
                if guide["steps"]:
                    focus_id = guide["steps"][0]["id"]
                elif guide.get("method_focus_ids"):
                    focus_id = guide["method_focus_ids"][0]
                else:
                    focus_id = guide["example"]["data"]["steps"][0]["focus_id"]
                self.assertTrue(reading_focus(guide, focus_id)[1])
                warmup = practice_warmup(run)
                self.assertNotIn(warmup["question"], guide["intro"])
                self.assertIn(warmup["correct"], warmup["options"])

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
                        if facts.get("ask") == "lengths":
                            self.assertEqual(item.answer.split(","),
                                             [str(len(facts["codes"][char])) for char in facts["targets"]])
                        else:
                            self.assertEqual(item.answer.split(","),
                                             [facts["codes"][char] for char in facts["targets"]])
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

    def test_expression_number_base_and_hash_rules_match_reference(self):
        for item in generate_variants("section.3.2", 6, "expr-eval", method="expression_eval", minimum=6):
            instance = item.source["instance"]
            if instance.get("ask") == "postfix":
                self.assertEqual(item.options[item.answer], instance["postfix"])
                continue
            stack = []
            for token in instance["postfix"].split():
                if token in ("+", "-", "*"):
                    right, left = stack.pop(), stack.pop()
                    stack.append(left + right if token == "+" else left - right if token == "-" else left * right)
                else:
                    stack.append(int(token))
            self.assertEqual(int(item.options[item.answer]), stack[0])

        codes = {2: "b", 8: "o", 16: "X"}
        for item in generate_variants("section.3.2", 6, "base-out", method="number_base_out", minimum=6):
            instance = item.source["instance"]
            expected = format(instance["value"], codes[instance["base"]])
            if instance.get("ask") == "digits":
                self.assertEqual(int(item.options[item.answer]), len(expected))
            else:
                self.assertEqual(item.options[item.answer], expected)
        for item in generate_variants("section.3.2", 6, "base-in", method="number_base_in", minimum=6):
            instance = item.source["instance"]
            if instance.get("ask") == "weight":
                self.assertEqual(int(item.options[item.answer]),
                                 instance["base"] ** (len(instance["text"]) - 1))
            else:
                self.assertEqual(int(item.options[item.answer]), int(instance["text"], instance["base"]))

        for item in generate_variants("section.7.4", 6, "hash-chain", method="hash_chain", minimum=6):
            instance = item.source["instance"]
            buckets = _hash_chain_buckets(instance["size"], instance["keys"])
            if instance.get("ask") == "longest":
                self.assertEqual(int(item.options[item.answer]), max(map(len, buckets)))
            else:
                expected = " -> ".join(map(str, buckets[instance["index"]]))
                self.assertEqual(item.options[item.answer], expected)
        for item in generate_variants("section.7.4", 6, "hash-quadratic", method="hash_quadratic", minimum=6):
            instance = item.source["instance"]
            trace = _quadratic_probe_trace(instance["size"], instance["keys"])
            path = trace[instance["keys"].index(instance["target"])]
            expected = len(path) if instance.get("ask") == "probes" else path[-1]
            self.assertEqual(int(item.options[item.answer]), expected)
        for item in generate_variants("section.7.4", 6, "hash-double", method="hash_double", minimum=6):
            instance = item.source["instance"]
            trace = _double_hash_trace(instance["size"], instance["keys"])
            path = trace[instance["keys"].index(instance["target"])]
            expected = len(path) if instance.get("ask") == "probes" else path[-1]
            self.assertEqual(int(item.options[item.answer]), expected)

    def test_rehash_iterative_huffman_merge_and_radix_rules_match_reference(self):
        for item in generate_variants("section.7.4", 6, "hash-rehash", method="hash_rehash", minimum=6):
            instance = item.source["instance"]
            trace = linear_probe_trace(instance["new_size"], instance["keys"])
            self.assertEqual(instance["new_index"], trace[-1][-1])
            expected = instance["new_size"] if instance.get("ask") == "size" else trace[-1][-1]
            self.assertEqual(int(item.options[item.answer]), expected)

        for method in ("inorder_iterative", "preorder_iterative"):
            for item in generate_variants("section.5.3", 6, f"iter-{method}", method=method, minimum=6):
                instance = item.source["instance"]
                self.assertEqual(set(instance["visited"]), set(instance["values"]))
                self.assertTrue(set(instance["stack"]) <= set(instance["values"]))
                self.assertIn(instance["step"], range(1, len(instance["visited"]) + 1))

        for item in generate_variants("tree.huffman_wpl", 6, "huffman-decode", method="huffman_decode", minimum=6):
            instance = item.source["instance"]
            self.assertEqual(instance["encoded"], "".join(instance["codes"][char] for char in instance["text"]))
            expected = len(instance["encoded"]) if instance.get("ask") == "length" else instance["text"]
            self.assertEqual(item.options[item.answer], str(expected))

        for item in generate_variants("section.8.5", 6, "merge-full", method="merge_sort_full", minimum=6):
            instance = item.source["instance"]
            passes = _merge_sort_passes(instance["values"])
            self.assertEqual(instance["result"], passes[instance["pass_index"] - 1])
            self.assertEqual(item.options[item.answer], " ".join(map(str, passes[instance["pass_index"] - 1])))

        for item in generate_variants("section.8.6", 6, "radix-full", method="radix_sort_full", minimum=6):
            instance = item.source["instance"]
            passes = _radix_passes(instance["values"])
            self.assertEqual(instance["result"], passes[instance["pass_index"] - 1])
            self.assertEqual(item.options[item.answer], " ".join(map(str, passes[instance["pass_index"] - 1])))

    def test_remaining_coverage_rules_match_reference(self):
        for item in generate_variants("section.1.5", 6, "traversal-space", method="traversal_space", minimum=6):
            instance = item.source["instance"]
            if instance.get("ask") == "structure":
                expected = ("递归调用栈和 visited 标记" if instance["mode"] == "tree_recursive" else
                            ("队列和 visited 标记" if instance["mode"] == "graph_bfs" else "栈和 visited 标记"))
            else:
                expected = "O(h)" if instance["mode"] == "tree_recursive" else "O(n)"
            self.assertEqual(item.options[item.answer], expected)

        for item in generate_variants("section.4.2", 6, "sparse-triple", method="sparse_triple", minimum=6):
            instance = item.source["instance"]
            table = instance["table"]
            self.assertEqual(table, sorted(table))
            if instance.get("ask") == "count":
                self.assertEqual(int(item.options[item.answer]), len(table))
            else:
                expected = table[instance["index"]]
                self.assertEqual(item.options[item.answer], f"({expected[0]},{expected[1]},{expected[2]})")
        for item in generate_variants("section.4.2", 6, "sparse-cross", method="sparse_cross", minimum=6):
            instance = item.source["instance"]
            if instance.get("ask") == "count":
                self.assertEqual(int(item.options[item.answer]), len(instance["entries"]))
            else:
                expected = f"第 {instance['row']} 行链表和第 {instance['col']} 列链表"
                self.assertEqual(item.options[item.answer], expected)

        for item in generate_variants("section.5.3", 6, "threaded", method="threaded_inorder", minimum=6):
            instance = item.source["instance"]
            sequence = instance["sequence"]
            expected = (instance["predecessor"] if instance.get("ask") == "predecessor"
                        else instance["successor"])
            self.assertEqual(int(item.options[item.answer]), expected)
        for item in generate_variants("section.5.3", 6, "postorder-iter", method="postorder_iterative", minimum=6):
            instance = item.source["instance"]
            self.assertEqual(set(instance["visited"]), set(instance["values"]))
            self.assertTrue(set(instance["stack"]) <= set(instance["values"]))

        for capability, method in (("tree.huffman_wpl", "huffman_optimality"),
                                   ("section.7.3", "bplus_order")):
            for item in generate_variants(capability, 6, f"concept-{method}", method=method, minimum=6):
                instance = item.source["instance"]
                self.assertEqual(item.options[item.answer], instance["target"])

        for item in generate_variants("section.6.6", 6, "critical", method="critical_path", minimum=6):
            instance = item.source["instance"]
            outgoing = {node: [] for node in range(1, instance["size"] + 1)}
            for left, right, weight in instance["edges"]:
                outgoing[left].append((right, weight))
            earliest = {node: 0 for node in range(1, instance["size"] + 1)}
            for node in range(1, instance["size"] + 1):
                for right, weight in outgoing[node]:
                    earliest[right] = max(earliest[right], earliest[node] + weight)
            project = max(earliest.values())
            latest = {node: project for node in range(1, instance["size"] + 1)}
            for node in range(instance["size"], 0, -1):
                for right, weight in outgoing[node]:
                    latest[node] = min(latest[node], latest[right] - weight)
            if instance["ask"] == "length":
                self.assertEqual(int(item.options[item.answer]), project)
            else:
                self.assertEqual(int(item.options[item.answer]), latest[instance["target"]])

        for item in generate_variants("section.7.3", 6, "avl", method="avl_rotate", minimum=6):
            instance = item.source["instance"]
            if instance.get("ask") == "root":
                self.assertEqual(int(item.options[item.answer]), sorted(instance["order"])[1])
            else:
                self.assertIn(instance["mode"], item.options[item.answer])
        for item in generate_variants("section.7.3", 6, "btree", method="btree_order", minimum=6):
            instance = item.source["instance"]
            order, ask = instance["order"], instance["ask"]
            expected = {
                "max_keys": order - 1,
                "min_keys": math.ceil(order / 2) - 1,
                "max_children": order,
                "min_children": math.ceil(order / 2),
            }[ask]
            self.assertEqual(int(item.options[item.answer]), expected)

        for item in generate_variants("section.8.5", 6, "multiway", method="multiway_merge", minimum=6):
            instance = item.source["instance"]
            merged = sorted(value for values in instance["lists"] for value in values)
            expected = merged[-3:] if instance.get("ask") == "last" else merged[:3]
            self.assertEqual(item.options[item.answer], " ".join(map(str, expected)))
        for item in generate_variants("section.8.7", 6, "replacement", method="replacement_selection", minimum=6):
            instance = item.source["instance"]
            expected = (math.ceil(instance["records"] / (2 * instance["memory"]))
                        if instance.get("ask") == "runs" else 2 * instance["memory"])
            self.assertEqual(int(item.options[item.answer]), expected)
        for item in generate_variants("section.8.7", 6, "loser", method="loser_tree", minimum=6):
            instance = item.source["instance"]
            expected = (instance["leaves"] - 1 if instance.get("ask") == "internal"
                        else int(math.log2(instance["leaves"])))
            self.assertEqual(int(item.options[item.answer]), expected)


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

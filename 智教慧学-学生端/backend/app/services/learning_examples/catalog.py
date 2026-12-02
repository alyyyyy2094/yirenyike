"""随机示例池：预置、可复算、可复现的图/树/线性结构/排序/查找示例。

示例不是模型现编：每条在读取时用 `simulate_example` 做严格 Schema 与确定性复算；
同一会话记录 `example_id`，随机选择可传 seed，避免连续重复。
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterable

from app.services.learning_tool_service import ExampleInput, simulate_example


@dataclass(frozen=True)
class ExampleSpec:
    id: str
    title: str
    algorithm: str
    section_codes: tuple[str, ...]
    methods: tuple[str, ...]
    arguments: dict[str, Any]
    difficulty: str = "基础"
    expected: str = ""
    input_kind: str = "graph"
    tags: tuple[str, ...] = field(default_factory=tuple)
    supports_practice: bool = True
    supports_demo: bool = True

    def public(self, *, include_expected: bool = False) -> dict[str, Any]:
        data = {
            "example_id": self.id,
            "title": self.title,
            "algorithm": self.algorithm,
            "section_codes": list(self.section_codes),
            "methods": list(self.methods),
            "arguments": dict(self.arguments),
            "difficulty": self.difficulty,
            "input_kind": self.input_kind,
            "tags": list(self.tags),
            "supports_practice": self.supports_practice,
            "supports_demo": self.supports_demo,
        }
        if include_expected:
            data["expected"] = self.expected
        return data


_EXAMPLES: tuple[ExampleSpec, ...] = (
    ExampleSpec(
        id="graph-bfs-next-01", title="BFS 下一个出队顶点", algorithm="bfs",
        section_codes=("6.3",), methods=("bfs",),
        arguments={"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                   "start": "A", "mode": "practice", "challenge": "next_vertex"},
        supports_demo=False, expected="C", input_kind="graph", tags=("访问顺序", "队列"),
    ),
    ExampleSpec(
        id="graph-bfs-queue-01", title="BFS 队列内容", algorithm="bfs",
        section_codes=("6.3",), methods=("bfs",),
        arguments={"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                   "start": "A", "mode": "practice", "challenge": "queue_state"},
        supports_demo=False, expected="CD", input_kind="graph", tags=("队列",),
    ),
    ExampleSpec(
        id="graph-bfs-discovery-01", title="BFS 入队标记判断", algorithm="bfs",
        section_codes=("6.3",), methods=("bfs",),
        arguments={"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "C"]],
                   "start": "A", "mode": "practice", "challenge": "discovery"},
        supports_demo=False, expected="否", input_kind="graph", tags=("标记", "重复入队"),
    ),
    ExampleSpec(
        id="graph-bfs-demo-01", title="BFS 逐层访问演示", algorithm="bfs",
        section_codes=("6.3",), methods=("bfs",),
        arguments={"algorithm": "bfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                   "start": "A", "mode": "demonstrate"},
        expected="ABCD", input_kind="graph", tags=("遍历", "队列"),
    ),
    ExampleSpec(
        id="graph-dfs-01", title="DFS 深度优先遍历", algorithm="dfs",
        section_codes=("6.3",), methods=("dfs",),
        arguments={"algorithm": "dfs", "edges": [["A", "B"], ["A", "C"], ["B", "D"]],
                   "start": "A", "directed": False, "mode": "demonstrate"},
        input_kind="graph", tags=("遍历",), supports_practice=False,
    ),
    ExampleSpec(
        id="graph-prim-01", title="Prim 最小生成树", algorithm="prim",
        section_codes=("6.4",), methods=("prim",),
        arguments={"algorithm": "prim", "weighted_edges": [["A", "B", 2], ["A", "C", 5], ["B", "C", 1]],
                   "start": "A", "mode": "demonstrate"},
        input_kind="graph", tags=("最小生成树", "带权"), supports_practice=False,
    ),
    ExampleSpec(
        id="graph-topological-01", title="拓扑排序", algorithm="topological",
        section_codes=("6.6",), methods=("topological",),
        arguments={"algorithm": "topological", "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                   "mode": "demonstrate"},
        input_kind="graph", tags=("有向无环图",), supports_practice=False,
    ),
    ExampleSpec(
        id="graph-critical-01", title="关键路径 AOE", algorithm="critical_path",
        section_codes=("6.6",), methods=("critical_path",),
        arguments={"algorithm": "critical_path",
                   "weighted_edges": [["A", "B", 3], ["A", "C", 2], ["B", "D", 4], ["C", "D", 5]],
                   "mode": "demonstrate"},
        input_kind="graph", tags=("AOE", "工期"), supports_practice=False,
    ),
    ExampleSpec(
        id="graph-shortest-01", title="Dijkstra 单源最短路径", algorithm="shortest_path",
        section_codes=("6.5",), methods=("dijkstra", "shortest_path"),
        arguments={"algorithm": "shortest_path",
                   "weighted_edges": [["A", "B", 2], ["A", "C", 5], ["B", "C", 1]],
                   "start": "A", "target_vertex": "C", "path_method": "dijkstra",
                   "directed": False, "mode": "demonstrate"},
        input_kind="graph", tags=("Dijkstra", "带权"), supports_practice=False,
    ),
    ExampleSpec(
        id="graph-floyd-01", title="Floyd 逐轮最短距离", algorithm="shortest_path",
        section_codes=("6.5",), methods=("floyd",),
        arguments={"algorithm": "shortest_path",
                   "weighted_edges": [["A", "B", 2], ["A", "C", 5], ["B", "C", 1]],
                   "start": "A", "target_vertex": "C", "path_method": "floyd",
                   "directed": False, "mode": "demonstrate"},
        input_kind="graph", tags=("Floyd", "带权", "逐轮"), supports_practice=False,
    ),
    ExampleSpec(
        id="generalized-list-01", title="广义表长度与深度", algorithm="generalized_list",
        section_codes=("4.3",), methods=("generalized_list",),
        arguments={"algorithm": "generalized_list", "text": "(a,(b,(c,d)),e)",
                   "mode": "demonstrate"},
        input_kind="string", tags=("广义表", "长度", "深度"), supports_practice=False,
    ),
    ExampleSpec(
        id="kmp-next-01", title="KMP 匹配步骤排序", algorithm="kmp_next",
        section_codes=("4.1",), methods=("kmp",),
        arguments={"algorithm": "kmp_next", "text": "ababa", "pattern": "aba",
                   "mode": "demonstrate"},
        input_kind="string", tags=("KMP", "匹配"), supports_practice=False,
    ),
    ExampleSpec(
        id="huffman-01", title="哈夫曼编码与 WPL", algorithm="huffman",
        section_codes=("5.6",), methods=("huffman", "huffman_code"),
        arguments={"algorithm": "huffman", "weights": [5, 7, 10, 15], "mode": "demonstrate"},
        expected="110", input_kind="weights", tags=("WPL", "编码"),
    ),
    ExampleSpec(
        id="tree-traversal-01", title="二叉树先序/中序/后序", algorithm="tree_traversal",
        section_codes=("5.3",), methods=("tree_traversal", "inorder"),
        arguments={"algorithm": "tree_traversal", "root": "A", "mode": "demonstrate",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}}},
        input_kind="tree", tags=("遍历",), supports_practice=False,
    ),
    ExampleSpec(
        id="circular-queue-01", title="循环队列 front/rear/count", algorithm="circular_queue",
        section_codes=("3.3",), methods=("circular_queue",),
        arguments={"algorithm": "circular_queue", "capacity": 4,
                   "operations": [1, 2, None, 3], "mode": "practice"},
        expected="1,3,2", input_kind="linear", tags=("队列", "下标"),
    ),
    ExampleSpec(
        id="merge-two-lists-01", title="有序表二路合并", algorithm="two_way_merge",
        section_codes=("2.8",), methods=("merge_two_lists",),
        arguments={"algorithm": "two_way_merge",
                   "payload": {"lists": [[2, 9], [3, 6, 11]]}, "mode": "demonstrate"},
        input_kind="array", tags=("有序表", "归并"), supports_practice=False,
    ),
    ExampleSpec(
        id="union-find-01", title="并查集 find 压缩与 union", algorithm="union_find",
        section_codes=("5.7",), methods=("union_find",),
        arguments={"algorithm": "union_find",
                   "payload": {"parents": [0, 0, 1, 3],
                               "operations": [["find", 2], ["union", 2, 3], ["find", 3]]},
                   "mode": "demonstrate"},
        input_kind="array", tags=("并查集", "路径压缩"), supports_practice=False,
    ),
    ExampleSpec(
        id="linked-list-01", title="单链表沿 next 访问", algorithm="linked_list",
        section_codes=("2.3",), methods=("linked_list",),
        arguments={"algorithm": "linked_list", "list_values": ["A", "B", "C"],
                   "mode": "demonstrate"},
        input_kind="linear", tags=("单链表", "next"), supports_practice=False,
    ),
    ExampleSpec(
        id="stack-01", title="栈的后进先出", algorithm="stack",
        section_codes=("3.1",), methods=("stack",),
        arguments={"algorithm": "stack", "stack_operations": ["push:A", "push:B", "push:C", "pop", "pop"],
                   "mode": "practice"},
        expected="A", input_kind="linear", tags=("栈", "出栈"),
    ),
    ExampleSpec(
        id="quick-partition-01", title="快速排序一趟划分", algorithm="quick_partition",
        section_codes=("8.3",), methods=("quick_partition", "quick_sort"),
        arguments={"algorithm": "quick_partition", "values": [5, 3, 8, 4, 2],
                   "pivot_index": 0, "partition_scheme": "pit", "mode": "demonstrate"},
        input_kind="array", tags=("划分", "基准"), supports_practice=False,
    ),
    ExampleSpec(
        id="heap-sort-01", title="堆排序建堆与逐趟取顶", algorithm="heap_sort",
        section_codes=("8.4",), methods=("heap_sort",),
        arguments={"algorithm": "heap_sort", "values": [5, 3, 8, 4, 2], "mode": "demonstrate"},
        input_kind="array", tags=("堆", "建堆", "取顶"), supports_practice=False,
    ),
    ExampleSpec(
        id="selection-sort-01", title="简单选择排序逐趟选最小", algorithm="selection_sort",
        section_codes=("8.4",), methods=(),
        arguments={"algorithm": "selection_sort", "values": [5, 3, 8, 4, 2], "mode": "demonstrate"},
        input_kind="array", tags=("选择排序", "选最小", "交换"), supports_practice=False,
    ),
    ExampleSpec(
        id="merge-sort-01", title="二路归并排序逐趟合并", algorithm="merge_sort_full",
        section_codes=("8.5",), methods=("merge_sort_full",),
        arguments={"algorithm": "merge_sort_full", "values": [5, 3, 8, 4, 2], "mode": "demonstrate"},
        input_kind="array", tags=("归并", "逐趟"), supports_practice=False,
    ),
    ExampleSpec(
        id="radix-sort-01", title="基数排序按位分配收集", algorithm="radix_sort_full",
        section_codes=("8.6",), methods=("radix_sort_full",),
        arguments={"algorithm": "radix_sort_full", "values": [21, 5, 13, 8], "mode": "demonstrate"},
        input_kind="array", tags=("基数", "个位", "十位"), supports_practice=False,
    ),
    ExampleSpec(
        id="hash-chain-01", title="链地址法同槽插入", algorithm="hash_trace",
        section_codes=("7.4",), methods=("hash_chain",),
        arguments={"algorithm": "hash_trace", "hash_method": "chain",
                   "capacity": 7, "values": [12, 5, 19], "mode": "demonstrate"},
        input_kind="array", tags=("哈希", "链地址法", "冲突"), supports_practice=False,
    ),
    ExampleSpec(
        id="hash-quadratic-01", title="二次探测找空槽", algorithm="hash_trace",
        section_codes=("7.4",), methods=("hash_quadratic",),
        arguments={"algorithm": "hash_trace", "hash_method": "quadratic",
                   "capacity": 7, "values": [12, 5, 19], "mode": "demonstrate"},
        input_kind="array", tags=("哈希", "二次探测", "冲突"), supports_practice=False,
    ),
    ExampleSpec(
        id="hash-double-01", title="双重散列探测", algorithm="hash_trace",
        section_codes=("7.4",), methods=("hash_double",),
        arguments={"algorithm": "hash_trace", "hash_method": "double",
                   "capacity": 7, "values": [12, 5, 19], "mode": "demonstrate"},
        input_kind="array", tags=("哈希", "双重散列", "步长"), supports_practice=False,
    ),
    ExampleSpec(
        id="hash-rehash-01", title="再散列扩容与重插", algorithm="hash_trace",
        section_codes=("7.4",), methods=("hash_rehash",),
        arguments={"algorithm": "hash_trace", "hash_method": "rehash",
                   "capacity": 5, "values": [12, 5, 19], "mode": "demonstrate"},
        input_kind="array", tags=("哈希", "再散列", "扩容"), supports_practice=False,
    ),
    ExampleSpec(
        id="avl-rotate-01", title="AVL 插入与旋转", algorithm="avl_rotate",
        section_codes=("7.3",), methods=("avl_rotate",),
        arguments={"algorithm": "avl_rotate", "values": [1, 2, 3, 4, 5], "mode": "demonstrate"},
        input_kind="tree", tags=("AVL", "旋转", "平衡"), supports_practice=False,
    ),
    ExampleSpec(
        id="doubly-insert-01", title="双链表插入指针", algorithm="doubly_linked",
        section_codes=("2.4",), methods=("doubly_insert",),
        arguments={"algorithm": "doubly_linked", "list_values": ["A", "B", "C"],
                   "doubly_operation": "insert_after", "doubly_target": "A",
                   "doubly_new_value": "X", "mode": "demonstrate"},
        input_kind="linear", tags=("双链表", "插入", "指针"), supports_practice=False,
    ),
    ExampleSpec(
        id="doubly-delete-01", title="双链表删除指针", algorithm="doubly_linked",
        section_codes=("2.4",), methods=("doubly_delete",),
        arguments={"algorithm": "doubly_linked", "list_values": ["A", "B", "C"],
                   "doubly_operation": "delete", "doubly_target": "B", "mode": "demonstrate"},
        input_kind="linear", tags=("双链表", "删除", "指针"), supports_practice=False,
    ),
    ExampleSpec(
        id="doubly-links-01", title="双链表插入和删除指针", algorithm="doubly_linked",
        section_codes=("2.4",), methods=("doubly_links",),
        arguments={"algorithm": "doubly_linked", "list_values": ["A", "B", "C"],
                   "doubly_operation": "insert_after", "doubly_target": "B",
                   "doubly_new_value": "X", "mode": "demonstrate"},
        input_kind="linear", tags=("双链表", "综合", "指针"), supports_practice=False,
    ),
    ExampleSpec(
        id="shell-sort-01", title="希尔排序按增量分组", algorithm="shell_sort",
        section_codes=("8.2",), methods=("shell_sort",),
        arguments={"algorithm": "shell_sort", "values": [7, 3, 9, 1, 5, 2, 8], "mode": "demonstrate"},
        input_kind="array", tags=("希尔排序", "增量", "分组"), supports_practice=False,
    ),
    ExampleSpec(
        id="binary-insert-01", title="折半插入排序找位置", algorithm="binary_insert",
        section_codes=("8.2",), methods=("binary_insert",),
        arguments={"algorithm": "binary_insert", "values": [7, 3, 9, 1, 5, 2, 8], "mode": "demonstrate"},
        input_kind="array", tags=("折半插入", "插入位置"), supports_practice=False,
    ),
    ExampleSpec(
        id="btree-insert-01", title="B 树插入与分裂", algorithm="btree_insert",
        section_codes=("7.3",), methods=("btree_order",),
        arguments={"algorithm": "btree_insert", "capacity": 4, "values": [10, 20, 30, 40, 50],
                   "mode": "demonstrate"},
        input_kind="tree", tags=("B 树", "分裂", "提升"), supports_practice=False,
    ),
    ExampleSpec(
        id="bplus-insert-01", title="B+ 树插入与分裂", algorithm="bplus_insert",
        section_codes=("7.3",), methods=("bplus_order",),
        arguments={"algorithm": "bplus_insert", "capacity": 4, "values": [10, 20, 30, 40, 50],
                   "mode": "demonstrate"},
        input_kind="tree", tags=("B+ 树", "分裂", "叶层"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-preorder-01", title="先序遍历序列", algorithm="tree_traversal",
        section_codes=("5.3",), methods=("preorder",),
        arguments={"algorithm": "tree_traversal", "tree_variant": "preorder", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("遍历", "先序"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-postorder-01", title="后序遍历序列", algorithm="tree_traversal",
        section_codes=("5.3",), methods=("postorder",),
        arguments={"algorithm": "tree_traversal", "tree_variant": "postorder", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("遍历", "后序"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-levelorder-01", title="层次遍历序列", algorithm="tree_traversal",
        section_codes=("5.3",), methods=("levelorder",),
        arguments={"algorithm": "tree_traversal", "tree_variant": "levelorder", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("遍历", "层次"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-preorder-iterative-01", title="先序非递归遍历", algorithm="tree_iterative",
        section_codes=("5.3",), methods=("preorder_iterative",),
        arguments={"algorithm": "tree_iterative", "tree_variant": "preorder_iterative", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("遍历", "非递归", "先序"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-inorder-iterative-01", title="中序非递归遍历", algorithm="tree_iterative",
        section_codes=("5.3",), methods=("inorder_iterative",),
        arguments={"algorithm": "tree_iterative", "tree_variant": "inorder_iterative", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("遍历", "非递归", "中序"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-postorder-iterative-01", title="后序非递归遍历", algorithm="tree_iterative",
        section_codes=("5.3",), methods=("postorder_iterative",),
        arguments={"algorithm": "tree_iterative", "tree_variant": "postorder_iterative", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("遍历", "非递归", "后序"), supports_practice=False,
    ),
    ExampleSpec(
        id="tree-threaded-inorder-01", title="中序线索化后继", algorithm="tree_iterative",
        section_codes=("5.3",), methods=("threaded_inorder",),
        arguments={"algorithm": "tree_iterative", "tree_variant": "threaded_inorder", "root": "A",
                   "children": {"A": {"left": "B", "right": "C"},
                                "B": {"left": "D", "right": None},
                                "C": {"left": None, "right": None},
                                "D": {"left": None, "right": None}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("线索", "中序", "后继"), supports_practice=False,
    ),
    ExampleSpec(
        id="graph-floyd-each-01", title="Floyd 逐轮矩阵更新", algorithm="shortest_path",
        section_codes=("6.5",), methods=("floyd_each",),
        arguments={"algorithm": "shortest_path",
                   "weighted_edges": [["A", "B", 2], ["A", "C", 5], ["B", "C", 1]],
                   "start": "A", "target_vertex": "C", "path_method": "floyd",
                   "floyd_view": "matrix", "directed": False, "mode": "demonstrate"},
        input_kind="graph", tags=("Floyd", "逐轮", "矩阵"), supports_practice=False,
    ),
    ExampleSpec(
        id="bracket-match-01", title="括号匹配栈", algorithm="bracket_match",
        section_codes=("3.2",), methods=("bracket_match",),
        arguments={"algorithm": "bracket_match", "text": "(()[])", "mode": "demonstrate"},
        input_kind="array", tags=("栈", "括号匹配"), supports_practice=False,
    ),
    ExampleSpec(
        id="expression-eval-01", title="后缀表达式求值", algorithm="expression_eval",
        section_codes=("3.2",), methods=("expression_eval",),
        arguments={"algorithm": "expression_eval", "text": "34+2*", "mode": "demonstrate"},
        input_kind="array", tags=("栈", "表达式", "后缀"), supports_practice=False,
    ),
    ExampleSpec(
        id="number-base-out-01", title="十进制转二进制", algorithm="number_base_out",
        section_codes=("3.2",), methods=("number_base_out",),
        arguments={"algorithm": "number_base_out", "target": 45, "base": 2, "mode": "demonstrate"},
        input_kind="array", tags=("进制", "除基取余"), supports_practice=False,
    ),
    ExampleSpec(
        id="number-base-in-01", title="二进制转十进制", algorithm="number_base_in",
        section_codes=("3.2",), methods=("number_base_in",),
        arguments={"algorithm": "number_base_in", "text": "101101", "base": 2, "mode": "demonstrate"},
        input_kind="array", tags=("进制", "位权"), supports_practice=False,
    ),
    ExampleSpec(
        id="sparse-triple-01", title="稀疏矩阵三元组表", algorithm="sparse_triple",
        section_codes=("4.2",), methods=("sparse_triple",),
        arguments={"algorithm": "sparse_triple",
                   "payload": {"entries": [[0, 1, 5], [2, 0, 3]]}, "mode": "demonstrate"},
        input_kind="array", tags=("稀疏矩阵", "三元组"), supports_practice=False,
    ),
    ExampleSpec(
        id="sparse-cross-01", title="稀疏矩阵十字链表", algorithm="sparse_cross",
        section_codes=("4.2",), methods=("sparse_cross",),
        arguments={"algorithm": "sparse_cross",
                   "payload": {"entries": [[0, 1, 5], [2, 0, 3]]}, "mode": "demonstrate"},
        input_kind="array", tags=("稀疏矩阵", "十字链表"), supports_practice=False,
    ),
    ExampleSpec(
        id="multiway-merge-01", title="多路归并取最小队首", algorithm="multiway_merge",
        section_codes=("8.5",), methods=("multiway_merge",),
        arguments={"algorithm": "multiway_merge",
                   "payload": {"lists": [[1, 4], [2, 5], [3, 6]]}, "mode": "demonstrate"},
        input_kind="array", tags=("归并", "多路"), supports_practice=False,
    ),
    ExampleSpec(
        id="replacement-selection-01", title="置换—选择生成归并段", algorithm="replacement_selection",
        section_codes=("8.7",), methods=("replacement_selection",),
        arguments={"algorithm": "replacement_selection", "capacity": 2,
                   "values": [4, 2, 7, 1, 5, 3], "mode": "demonstrate"},
        input_kind="array", tags=("外部排序", "置换选择", "归并段"), supports_practice=False,
    ),
    ExampleSpec(
        id="loser-tree-01", title="败者树建树与更新", algorithm="loser_tree",
        section_codes=("8.7",), methods=("loser_tree",),
        arguments={"algorithm": "loser_tree", "capacity": 4, "mode": "demonstrate"},
        input_kind="array", tags=("外部排序", "败者树", "比较次数"), supports_practice=False,
    ),
    ExampleSpec(
        id="huffman-decode-01", title="哈夫曼解码", algorithm="huffman_decode",
        section_codes=("5.6",), methods=("huffman_decode",),
        arguments={"algorithm": "huffman_decode", "values": [5, 7, 10, 15], "text": "11011110",
                   "mode": "demonstrate"},
        input_kind="array", tags=("哈夫曼", "解码", "码表"), supports_practice=False,
    ),
    ExampleSpec(
        id="forest-traversal-01", title="一般树与森林遍历", algorithm="forest_traversal",
        section_codes=("5.5",), methods=("tree.forest.traversal",),
        arguments={"algorithm": "forest_traversal",
                   "payload": {"root": "A", "children": {"A": ["B", "C"], "B": ["D", "E"], "C": ["F"]}},
                   "mode": "demonstrate"},
        input_kind="tree", tags=("树", "森林", "遍历"), supports_practice=False,
    ),
    ExampleSpec(
        id="bfs-shortest-01", title="BFS 无权图最短路径", algorithm="bfs_shortest",
        section_codes=("6.5",), methods=("graph.bfs.unweighted_shortest_path",),
        arguments={"algorithm": "bfs_shortest",
                   "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
                   "start": "A", "target_vertex": "D", "directed": False, "mode": "demonstrate"},
        input_kind="graph", tags=("BFS", "无权图", "最短路径"), supports_practice=False,
    ),
    ExampleSpec(
        id="binary-search-01", title="折半查找比较过程", algorithm="binary_search",
        section_codes=("7.2",), methods=("binary_search",),
        arguments={"algorithm": "binary_search", "values": [1, 3, 5, 7, 9, 11],
                   "target": 7, "mode": "demonstrate"},
        input_kind="array", tags=("折半", "mid"), supports_practice=False,
    ),
)


def all_examples() -> tuple[ExampleSpec, ...]:
    return _EXAMPLES


def get_example(example_id: str) -> ExampleSpec | None:
    return next((item for item in _EXAMPLES if item.id == example_id), None)


def _matches(spec: ExampleSpec, *, section_code: str | None, method: str | None,
             algorithm: str | None, capability: str) -> bool:
    if section_code and section_code not in spec.section_codes:
        return False
    if method and method not in spec.methods and method not in spec.algorithm:
        return False
    if algorithm and algorithm != spec.algorithm:
        return False
    if capability == "practice" and not spec.supports_practice:
        return False
    if capability == "demo" and not spec.supports_demo:
        return False
    return True


def select_example(
    *, section_code: str | None = None, method: str | None = None,
    algorithm: str | None = None, capability: str = "demo",
    exclude: Iterable[str] = (), seed: int | None = None,
) -> ExampleSpec | None:
    """按小节/方法/算法过滤后随机选一条；同会话可用 exclude 避免连续重复。"""
    excluded = set(exclude or ())
    candidates = [
        item for item in _EXAMPLES
        if _matches(item, section_code=section_code, method=method,
                    algorithm=algorithm, capability=capability)
    ]
    if not candidates:
        return None
    fresh = [item for item in candidates if item.id not in excluded]
    pool = fresh or candidates
    rng = random.Random(seed if seed is not None else time.time_ns())
    return pool[rng.randrange(len(pool))]


@lru_cache(maxsize=64)
def validated_result(example_id: str) -> dict[str, Any]:
    """示例读取时严格复算；失败直接抛错，不把坏示例放进课堂。"""
    spec = get_example(example_id)
    if spec is None:
        raise KeyError(f"未知示例：{example_id}")
    args = dict(spec.arguments)
    args["mode"] = "demonstrate"
    args.pop("challenge", None)
    args.pop("prediction", None)
    result = simulate_example(ExampleInput.model_validate(args))
    if spec.supports_demo and not result.get("steps"):
        raise ValueError(f"示例 {example_id} 缺少演示步骤")
    if spec.supports_practice:
        practice_args = practice_arguments(spec)
        question = simulate_example(ExampleInput.model_validate(practice_args))
        if not question.get("question") or any(key in question for key in ("steps", "feedback", "expected", "codes", "wpl")):
            raise ValueError(f"示例 {example_id} 缺少题面或提前展示了答案")
        if not spec.expected:
            raise ValueError(f"示例 {example_id} 缺少预期答案")
        practice = simulate_example(ExampleInput.model_validate({**practice_args, "prediction": spec.expected}))
        if not (practice.get("feedback") or {}).get("correct"):
            raise ValueError(f"示例 {example_id} 的预期答案无法通过确定性复算")
    return result


def example_payload(example_id: str, *, capability: str = "demo",
                    include_visual: bool = True,
                    include_expected: bool = False) -> dict[str, Any]:
    spec = get_example(example_id)
    if spec is None:
        raise KeyError(f"未知示例：{example_id}")
    data = spec.public(include_expected=include_expected)
    if include_visual:
        result = validated_result(example_id)
        for key in ("graph", "diagram", "nodes", "edges"):
            if key in result:
                data[key] = result[key]
    return data


def random_example_payload(
    *, section_code: str | None = None, method: str | None = None,
    algorithm: str | None = None, capability: str = "demo",
    exclude: Iterable[str] = (), seed: int | None = None,
) -> dict[str, Any] | None:
    spec = select_example(
        section_code=section_code, method=method, algorithm=algorithm,
        capability=capability, exclude=exclude, seed=seed,
    )
    if spec is None:
        return None
    return example_payload(spec.id, capability=capability)


def practice_arguments(example: ExampleSpec | dict[str, Any]) -> dict[str, Any]:
    """把随机示例转换为 practice 参数；保留 challenge，去掉演示残留。"""
    if isinstance(example, dict):
        raw = dict(example.get("arguments") or {})
    else:
        raw = dict(example.arguments)
    raw.pop("prediction", None)
    raw["mode"] = "practice"
    return raw

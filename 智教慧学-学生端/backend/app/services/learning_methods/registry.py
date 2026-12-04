"""方法单一来源注册表。

方法 ID、中文名、capability 和只读标记集中在此；教学规划、记忆锚点、
方法演示和方法覆盖统计从本表派生，避免多份 METHOD_NAMES/CAPABILITIES。
算法实现内核仍由 learning_method_support / learning_section_rules 提供，
后续 CM-10 继续收敛到 learning_algorithms/。
"""
from __future__ import annotations

from dataclasses import dataclass

METHOD_NAMES = {
    "bfs": "BFS 手推", "dfs": "DFS", "floyd": "Floyd 距离矩阵", "dijkstra": "Dijkstra",
    "floyd_each": "Floyd 逐轮矩阵",
    "preorder": "先序遍历", "inorder": "中序遍历", "postorder": "后序遍历", "levelorder": "层次遍历",
    "bracket_match": "括号匹配", "binary_number": "二叉树编号与结点数",
    "quick_partition": "快速排序划分", "prim": "Prim 最小生成树",
    "shell_sort": "希尔排序", "binary_insert": "折半插入排序",
    "heap_sort": "堆排序",
    "expression_eval": "表达式求值",
    "number_base_out": "十进制转其他进制", "number_base_in": "其他进制转十进制",
    "hash_chain": "链地址法散列", "hash_quadratic": "二次探测散列", "hash_double": "双重散列",
    "hash_rehash": "再散列",
    "inorder_iterative": "非递归中序遍历", "preorder_iterative": "非递归先序遍历",
    "huffman_decode": "哈夫曼解码",
    "merge_sort_full": "完整二路归并排序", "radix_sort_full": "基数排序多趟",
    "traversal_space": "遍历算法空间复杂度",
    "sparse_triple": "稀疏矩阵三元组", "sparse_cross": "稀疏矩阵十字链表",
    "threaded_inorder": "中序线索化", "postorder_iterative": "非递归后序遍历",
    "huffman_optimality": "哈夫曼最优性", "critical_path": "关键路径",
    "avl_rotate": "AVL 旋转", "btree_order": "B 树阶与关键字", "bplus_order": "B+ 树阶与关键字",
    "multiway_merge": "多路归并", "replacement_selection": "置换—选择", "loser_tree": "败者树",
    "huffman_code": "哈夫曼编码",
    "doubly_insert": "双链表插入指针", "doubly_delete": "双链表删除指针",
    "doubly_links": "双链表插入和删除指针",
}

METHOD_CAPABILITIES = {
    "bfs": "section.6.3",
    "floyd": "section.6.5",
    "floyd_each": "section.6.5",
    "preorder": "section.5.3",
    "inorder": "section.5.3",
    "postorder": "section.5.3",
    "levelorder": "section.5.3",
    "bracket_match": "section.3.2",
    "binary_number": "section.5.2",
    "quick_partition": "section.8.3",
    "prim": "section.6.4",
    "shell_sort": "section.8.2",
    "binary_insert": "section.8.2",
    "heap_sort": "section.8.4",
    "expression_eval": "section.3.2",
    "number_base_out": "section.3.2",
    "number_base_in": "section.3.2",
    "hash_chain": "section.7.4",
    "hash_quadratic": "section.7.4",
    "hash_double": "section.7.4",
    "hash_rehash": "section.7.4",
    "inorder_iterative": "section.5.3",
    "preorder_iterative": "section.5.3",
    "huffman_decode": "tree.huffman_wpl",
    "merge_sort_full": "section.8.5",
    "radix_sort_full": "section.8.6",
    "traversal_space": "section.1.5",
    "sparse_triple": "section.4.2",
    "sparse_cross": "section.4.2",
    "threaded_inorder": "section.5.3",
    "postorder_iterative": "section.5.3",
    "huffman_optimality": "tree.huffman_wpl",
    "critical_path": "section.6.6",
    "avl_rotate": "section.7.3",
    "btree_order": "section.7.3",
    "bplus_order": "section.7.3",
    "multiway_merge": "section.8.5",
    "replacement_selection": "section.8.7",
    "loser_tree": "section.8.7",
    "huffman_code": "tree.huffman_wpl",
    "doubly_insert": "section.2.4",
    "doubly_delete": "section.2.4",
    "doubly_links": "section.2.4",
}

READING_ONLY_METHODS = frozenset({"dfs", "dijkstra"})
READABLE_METHODS = READING_ONLY_METHODS | {"floyd"}


@dataclass(frozen=True)
class MethodSpec:
    method_id: str
    label: str
    capability_id: str | None
    reading_only: bool = False

    @property
    def section_code(self) -> str | None:
        capability = self.capability_id or ""
        return capability.split(".", 1)[1] if capability.startswith("section.") else None


METHODS: tuple[MethodSpec, ...] = tuple(
    MethodSpec(method, label, METHOD_CAPABILITIES.get(method), method in READING_ONLY_METHODS)
    for method, label in METHOD_NAMES.items()
)
METHOD_BY_ID = {spec.method_id: spec for spec in METHODS}

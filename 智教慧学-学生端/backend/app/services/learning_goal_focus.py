"""识别已知的细目标缺口。小节规则只能证明它实际出题的动作。"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class FocusGap:
    section: str
    title: str
    pattern: re.Pattern[str]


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

_DOUBLY_INSERT = re.compile(r"插入|插个|插一个|插结点|插节点|新增")
_DOUBLY_DELETE = re.compile(r"删除|删掉|删去|删个|删一个|移除")
_DOUBLY_LINKS = re.compile(r"前驱|后继|指针|(?<![a-z])(?:prev|next)(?![a-z])", re.I)


def doubly_method(text: str) -> str:
    """插入、删除及联合目标对应三种不同的验收要求。"""
    insert, delete = bool(_DOUBLY_INSERT.search(text)), bool(_DOUBLY_DELETE.search(text))
    if insert and delete or not (insert or delete) and _DOUBLY_LINKS.search(text):
        return "doubly_links"
    return "doubly_insert" if insert else "doubly_delete" if delete else ""


# 基于现有小节规则的出题范围审查。仅标记缺口，不为未覆盖能力推断通过证据。
_GAPS = ()

FOCUSED_TARGETS = tuple(FocusGap(section, title, re.compile(pattern, re.I)) for section, title, pattern in (
    ("5.5", "一般树或森林的遍历", r"森林(?:的|怎么|如何|怎样|[先中后]序)*遍历|"
     r"(?:一般树|普通树|多叉树)(?:的|怎么|如何|怎样|先序|后序)*遍历|[先后]根(?:的)?遍历"),
    ("6.5", "用 BFS 求最短路径", r"(?:广度优先(?:搜索|遍历)?|(?<![a-z0-9])BFS(?![a-z0-9]))"
     r".{0,30}最短(?:路径|路)|最短(?:路径|路).{0,30}(?:广度优先(?:搜索|遍历)?|(?<![a-z0-9])BFS(?![a-z0-9]))"),
))

_NARROW = re.compile(r"(?:主要|重点|专门)(?:看|学|练|掌握|复习|是)|只(?:做|练|学)")
_MIXED = re.compile(r"空间复杂度|时间复杂度|稳定性|选型|算法比较")


def known_focus_gaps(text: str, *, broad: bool = False) -> list[FocusGap]:
    """用原话寻找明确方法；广范围中只把显式重点当成附加验收要求。"""
    if broad:
        matches = list(_NARROW.finditer(text))
        if not matches:
            return []
        text = text[matches[0].end():]
    text = text.replace("哈夫曼树与哈夫曼编码", "")
    return [gap for gap in _GAPS if gap.pattern.search(text)
            and not (gap.section == "8.3" and _MIXED.search(text))]


def focus_gap_message(gaps: list[FocusGap]) -> str:
    if not gaps:
        return ""
    names = "、".join(dict.fromkeys(gap.title for gap in gaps))
    return f"「{names}」暂无覆盖此目标的独立验证题，不能用小节通用题判通过。"

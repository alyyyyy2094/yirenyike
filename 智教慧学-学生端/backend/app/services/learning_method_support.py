# -*- coding: utf-8 -*-
"""P6/A602 方法支撑元数据与兼容导出。

算法实现已迁至 :mod:`app.services.learning_algorithms`；本模块只保留方法
自检/演示所需的方法元数据（``MethodSupport``、``SUPPORTS``）和旧导入路径，
不连接数据库、不调用模型、不写业务表。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.learning_algorithms.external import (
    loser_comparisons,
    loser_steps,
    loser_tree_trace,
    replacement_average,
    replacement_selection_trace,
    replacement_steps,
)
from app.services.learning_algorithms.hash import (
    chain_buckets,
    chain_steps,
    double_hash_probe,
    double_steps,
    quadratic_probe,
    quadratic_steps,
    rehash_probe,
    rehash_steps,
)
from app.services.learning_algorithms.huffman import (
    huffman_codes,
    huffman_decode,
    huffman_decode_steps,
    huffman_fact,
    huffman_optimality_steps,
    huffman_total_wpl,
    huffman_wpl,
)
from app.services.learning_algorithms.number import (
    base_steps,
    format_base,
    number_base_in_steps,
    parse_base,
)
from app.services.learning_algorithms.sort import (
    build_max_heap,
    heap_sort_first_pass,
    heap_sort_steps,
    merge_sort_passes,
    merge_steps,
    radix_passes,
    radix_steps,
    selection_sort_steps,
)
from app.services.learning_algorithms.sparse import (
    cross_link,
    cross_steps,
    multiway_order,
    multiway_steps,
    sparse_steps,
    sparse_triple_table,
)
from app.services.learning_algorithms.string import evaluate_postfix, expression_steps
from app.services.learning_algorithms.tree import (
    array_tree_diagram,
    avl_build,
    avl_diagram,
    avl_rotation,
    avl_steps,
    avl_values,
    bplus_fact,
    bplus_order_steps,
    btree_bound,
    btree_order_steps,
    iterative_trace,
    space_complexity,
    threaded_inorder,
    threaded_steps,
    traversal_space_steps,
)
from app.services.learning_algorithms.graph import critical_path_metrics


@dataclass(frozen=True)
class MethodSupport:
    method: str
    section_code: str
    recompute: str
    step_trace: str | None
    diagram: str
    boundary_cases: tuple[str, ...]
    limitations: str = ""


SUPPORTS = {
    "heap_sort": MethodSupport("heap_sort", "8.4", "build_max_heap", "heap_sort_steps", "binary_tree",
                               ("空序列", "单元素", "已排序", "逆序"), "规则只输出序列；页面用堆数组快照辅助展示。"),
    "expression_eval": MethodSupport("expression_eval", "3.2", "evaluate_postfix", "expression_steps", "table",
                                     ("单操作数", "单运算符", "中间负数", "多运算符"), "单步栈运算表格，无表达式树图。"),
    "number_base_out": MethodSupport("number_base_out", "3.2", "format_base", "base_steps", "table",
                                     ("0", "255/十六进制", "1 位二进制"), ""),
    "number_base_in": MethodSupport("number_base_in", "3.2", "parse_base", "number_base_in_steps", "table",
                                    ("0", "FF/十六进制", "1 位二进制"), "按位权展开表格，无多步图。"),
    "hash_chain": MethodSupport("hash_chain", "7.4", "chain_buckets", "chain_steps", "table",
                                ("空关键字", "单桶冲突", "回绕"), "桶链用表格展示，无独立图形工具。"),
    "hash_quadratic": MethodSupport("hash_quadratic", "7.4", "quadratic_probe", "quadratic_steps", "table",
                                    ("空关键字", "一次冲突", "回绕"), "探测序列用表格展示。"),
    "hash_double": MethodSupport("hash_double", "7.4", "double_hash_probe", "double_steps", "table",
                                 ("空关键字", "步长为 1", "回绕"), "探测序列用表格展示。"),
    "hash_rehash": MethodSupport("hash_rehash", "7.4", "rehash_probe", "rehash_steps", "table",
                                 ("阈值边界", "单关键字", "连续冲突"), "扩容与重插用表格展示。"),
    "inorder_iterative": MethodSupport("inorder_iterative", "5.3", "iterative_trace", "iterative_trace", "binary_tree",
                                       ("空树", "单结点", "左斜树", "右斜树"), ""),
    "preorder_iterative": MethodSupport("preorder_iterative", "5.3", "iterative_trace", "iterative_trace", "binary_tree",
                                        ("空树", "单结点", "左斜树", "右斜树"), ""),
    "postorder_iterative": MethodSupport("postorder_iterative", "5.3", "iterative_trace", "iterative_trace", "binary_tree",
                                         ("空树", "单结点", "左斜树", "右斜树"), ""),
    "threaded_inorder": MethodSupport("threaded_inorder", "5.3", "threaded_inorder", "threaded_steps", "binary_tree",
                                      ("单结点", "只有左孩子", "最后结点无后继"), "线索指针图由前端树图承担，当前规则核验中序后继。"),
    "huffman_decode": MethodSupport("huffman_decode", "5.6", "huffman_decode", "huffman_decode_steps", "table",
                                    ("单字符码", "边界码字", "空串"), "解码用码表匹配，无独立树形图。"),
    "huffman_optimality": MethodSupport("huffman_optimality", "5.6", "huffman_fact", "huffman_optimality_steps", "table",
                                        ("最小 WPL", "非唯一性", "错误绝对化"), "事实卡表格；形式证明仍需教师审阅。"),
    "merge_sort_full": MethodSupport("merge_sort_full", "8.5", "merge_sort_passes", "merge_steps", "table",
                                     ("单元素", "已排序", "非 2 的幂"), "逐趟结果用表格展示。"),
    "multiway_merge": MethodSupport("multiway_merge", "8.5", "multiway_order", "multiway_steps", "table",
                                    ("单表", "空表", "多表"), "各表指针与输出用表格展示。"),
    "radix_sort_full": MethodSupport("radix_sort_full", "8.6", "radix_passes", "radix_steps", "table",
                                     ("单元素", "全相同", "三位数"), "逐趟桶内容用表格展示。"),
    "sparse_triple": MethodSupport("sparse_triple", "4.2", "sparse_triple_table", "sparse_steps", "table",
                                   ("无 entries", "单 entry", "转置"), "三元组用表格展示。"),
    "sparse_cross": MethodSupport("sparse_cross", "4.2", "cross_link", "cross_steps", "table",
                                  ("首行首列", "末行末列", "单 entry"), "行/列链归属用表格展示；完整插入/删除未实现。"),
    "traversal_space": MethodSupport("traversal_space", "1.5", "space_complexity", "traversal_space_steps", "table",
                                     ("单结点", "链式树", "大图"), "复杂度对照表，无逐结点图。"),
    "critical_path": MethodSupport("critical_path", "6.6", "critical_path_metrics", "critical_path_metrics", "timeline",
                                   ("单链", "并行边", "单源单汇"), "ve/vl 用表格/时间线展示。"),
    "avl_rotate": MethodSupport("avl_rotate", "7.3", "avl_rotation", "avl_steps", "rotation",
                                ("LL", "RR", "LR", "RL"), "已实现完整插入/旋转轨迹；页面以树形快照展示。"),
    "btree_order": MethodSupport("btree_order", "7.3", "btree_bound", "btree_order_steps", "table",
                                 ("m=3", "m=6"), "范围表，无树形图。"),
    "bplus_order": MethodSupport("bplus_order", "7.3", "bplus_fact", "bplus_order_steps", "table",
                                 ("真事实", "假事实"), "结构事实表；完整 B+ 树插入/删除未实现。"),
    "replacement_selection": MethodSupport("replacement_selection", "8.7", "replacement_average", "replacement_steps", "table",
                                           ("memory=1", "memory=800"), "已实现完整置换—选择模拟；平均段长仍是统计口径。"),
    "loser_tree": MethodSupport("loser_tree", "8.7", "loser_comparisons", "loser_steps", "table",
                                ("k=4", "k=128"), "已实现完整构建/更新轨迹；每次更新比较 log2 k 次。"),
}


def support_for(method: str) -> MethodSupport | None:
    return SUPPORTS.get(method)

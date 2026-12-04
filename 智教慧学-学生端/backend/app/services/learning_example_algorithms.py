"""演示与核对共用的确定性数据结构算法（兼容旧导入路径）。

实现已迁至 :mod:`app.services.learning_algorithms`；本模块只做转导出，
调用方可以继续使用原路径，也可以逐步改到新包。
"""
from app.services.learning_algorithms.graph import (
    bfs_trace,
    shortest_path_trace,
)
from app.services.learning_algorithms.hash import linear_probe_trace
from app.services.learning_algorithms.huffman import (
    _leaf_codes,
    huffman_trace,
)
from app.services.learning_algorithms.queue import (
    circular_queue_trace,
    queue_trace,
    spare_slot_queue_trace,
    stack_trace,
)
from app.services.learning_algorithms.sort import (
    binary_search_trace,
    quick_partition_trace,
)
from app.services.learning_algorithms.string import (
    kmp_match_trace,
    zero_based_kmp_next,
)
from app.services.learning_algorithms.tree import (
    tree_diagram_from_children,
    tree_traversal_sequences,
)

__all__ = [
    "huffman_trace",
    "_leaf_codes",
    "bfs_trace",
    "linear_probe_trace",
    "stack_trace",
    "quick_partition_trace",
    "binary_search_trace",
    "tree_diagram_from_children",
    "tree_traversal_sequences",
    "shortest_path_trace",
    "circular_queue_trace",
    "spare_slot_queue_trace",
    "queue_trace",
    "zero_based_kmp_next",
    "kmp_match_trace",
]

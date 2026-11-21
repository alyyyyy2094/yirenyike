# -*- coding: utf-8 -*-
"""P6/A602 新增方法的独立复算、步骤对照与边界用例登记。

本模块不依赖规则生成器，供 A602 自检和边界测试使用；
不连接数据库、不调用模型、不写业务表。
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class MethodSupport:
    method: str
    section_code: str
    recompute: str
    step_trace: str | None
    diagram: str
    boundary_cases: tuple[str, ...]
    limitations: str = ""


def evaluate_postfix(text: str) -> int:
    tokens = text.split()
    if len(tokens) == 1 and len(tokens[0]) > 1:
        tokens = list(tokens[0])
    stack: list[int] = []
    for token in tokens:
        if token in ("+", "-", "*"):
            right, left = stack.pop(), stack.pop()
            stack.append(left + right if token == "+" else left - right if token == "-" else left * right)
        else:
            stack.append(int(token))
    if len(stack) != 1:
        raise ValueError("后缀表达式不完整")
    return stack[0]


def expression_steps(text: str) -> list[dict]:
    tokens = text.split()
    if len(tokens) == 1 and len(tokens[0]) > 1:
        tokens = list(tokens[0])
    stack: list[int] = []
    steps = []
    for token in tokens:
        if token in ("+", "-", "*"):
            right, left = stack.pop(), stack.pop()
            value = left + right if token == "+" else left - right if token == "-" else left * right
            stack.append(value)
            steps.append({"token": token, "stack": list(stack)})
        else:
            stack.append(int(token))
            steps.append({"token": token, "stack": list(stack)})
    return steps


def format_base(value: int, base: int) -> str:
    if value < 0 or base not in (2, 8, 16):
        raise ValueError("只支持非负整数转 2/8/16 进制")
    return format(value, {2: "b", 8: "o", 16: "X"}[base])


def parse_base(text: str, base: int) -> int:
    if base not in (2, 8, 16):
        raise ValueError("只支持 2/8/16 进制")
    return int(text, base)


def base_steps(value: int, base: int) -> list[dict]:
    if value < 0 or base not in (2, 8, 16):
        raise ValueError("只支持非负整数转 2/8/16 进制")
    steps = []
    current = value
    remainders = []
    while current:
        current, remainder = divmod(current, base)
        remainders.append(remainder)
        steps.append({"value": current, "remainder": remainder})
    return steps or [{"value": 0, "remainder": 0}]


def build_max_heap(values: list[int]) -> list[int]:
    result = list(values)

    def sift(root: int, end: int) -> None:
        while 2 * root + 1 <= end:
            child = 2 * root + 1
            if child + 1 <= end and result[child] < result[child + 1]:
                child += 1
            if result[root] >= result[child]:
                return
            result[root], result[child] = result[child], result[root]
            root = child

    for root in range(len(result) // 2 - 1, -1, -1):
        sift(root, len(result) - 1)
    return result


def heap_sort_first_pass(values: list[int]) -> list[int]:
    result = build_max_heap(values)
    if len(result) > 1:
        result[0], result[-1] = result[-1], result[0]
        # sift the reduced heap
        end = len(result) - 2
        root = 0
        while 2 * root + 1 <= end:
            child = 2 * root + 1
            if child + 1 <= end and result[child] < result[child + 1]:
                child += 1
            if result[root] >= result[child]:
                break
            result[root], result[child] = result[child], result[root]
            root = child
    return result


def heap_sort_steps(values: list[int]) -> list[dict]:
    result = build_max_heap(values)
    steps = [{"phase": "build", "values": list(result)}]
    for end in range(len(result) - 1, 0, -1):
        result[0], result[end] = result[end], result[0]
        root = 0
        while 2 * root + 1 < end:
            child = 2 * root + 1
            if child + 1 < end and result[child] < result[child + 1]:
                child += 1
            if result[root] >= result[child]:
                break
            result[root], result[child] = result[child], result[root]
            root = child
        steps.append({"phase": "pass", "values": list(result)})
    return steps


def chain_buckets(size: int, keys: list[int]) -> list[list[int]]:
    buckets = [[] for _ in range(size)]
    for key in keys:
        buckets[key % size].insert(0, key)
    return buckets


def chain_steps(size: int, keys: list[int]) -> list[dict]:
    buckets = chain_buckets(size, keys)
    return [{"key": key, "index": key % size, "bucket": list(buckets[key % size])} for key in keys]


def quadratic_probe(size: int, keys: list[int]) -> list[list[int]]:
    occupied: set[int] = set()
    trace = []
    for key in keys:
        path = []
        for step in range(size):
            index = (key % size + step * step) % size
            path.append(index)
            if index not in occupied:
                break
        else:
            raise ValueError("二次探测没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def double_hash_probe(size: int, keys: list[int]) -> list[list[int]]:
    occupied: set[int] = set()
    trace = []
    for key in keys:
        first = key % size
        step = 1 + key % (size - 1)
        path = []
        for index in range(size):
            slot = (first + index * step) % size
            path.append(slot)
            if slot not in occupied:
                break
        else:
            raise ValueError("双重散列没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def rehash_probe(size: int, keys: list[int]) -> tuple[int, list[list[int]]]:
    candidate = 2 * size + 1
    while True:
        if all(candidate % divisor for divisor in range(2, math.isqrt(candidate) + 1)):
            break
        candidate += 1
    occupied: set[int] = set()
    trace = []
    for key in keys:
        path = []
        for step in range(candidate):
            index = (key % candidate + step) % candidate
            path.append(index)
            if index not in occupied:
                break
        else:
            raise ValueError("再散列没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return candidate, trace


def iterative_trace(tree, mode: str) -> tuple[list[int], list[list[int]]]:
    def value(node):
        return None if node is None else node[0]

    def left(node):
        return None if node is None else node[1]

    def right(node):
        return None if node is None else node[2]

    visited: list[int] = []
    snapshots: list[list[int]] = []
    if mode == "preorder":
        stack = [tree] if tree is not None else []
        while stack:
            node = stack.pop()
            visited.append(value(node))
            snapshots.append([value(item) for item in stack])
            if right(node) is not None:
                stack.append(right(node))
            if left(node) is not None:
                stack.append(left(node))
        return visited, snapshots
    if mode == "postorder":
        stack = []
        current = tree
        last = None
        while current is not None or stack:
            while current is not None:
                stack.append(current)
                current = left(current)
            current = stack[-1]
            if right(current) is not None and right(current) is not last:
                current = right(current)
                continue
            stack.pop()
            visited.append(value(current))
            snapshots.append([value(item) for item in stack])
            last = current
            current = None
        return visited, snapshots
    stack = []
    current = tree
    while current is not None or stack:
        while current is not None:
            stack.append(current)
            current = left(current)
        current = stack.pop()
        visited.append(value(current))
        snapshots.append([value(item) for item in stack])
        current = right(current)
    return visited, snapshots


def threaded_inorder(tree) -> list[int]:
    return iterative_trace(tree, "inorder")[0]


def huffman_codes(weights: list[int]) -> dict[str, str]:
    heap = [(weight, index, chr(65 + index), None, None) for index, weight in enumerate(weights)]
    heapq.heapify(heap)
    serial = len(heap)
    while len(heap) > 1:
        left = heapq.heappop(heap)
        right = heapq.heappop(heap)
        heap.append((left[0] + right[0], serial, left[2] + right[2], left, right))
        serial += 1
        heapq.heapify(heap)
    root = heap[0]

    def walk(node, path):
        if node[3] is None:
            return {node[2]: path or "0"}
        result = {}
        result.update(walk(node[3], path + "0"))
        result.update(walk(node[4], path + "1"))
        return result

    return walk(root, "")


def huffman_decode(codes: dict[str, str], encoded: str) -> str:
    reverse = {code: char for char, code in codes.items()}
    result = []
    current = ""
    for bit in encoded:
        current += bit
        if current in reverse:
            result.append(reverse[current])
            current = ""
    if current:
        raise ValueError("编码串没有完整匹配")
    return "".join(result)


def huffman_wpl(codes: dict[str, str], weights: dict[str, int]) -> int:
    return sum(weights[char] * len(code) for char, code in codes.items())


def huffman_fact(text: str) -> bool:
    facts = {
        "哈夫曼算法每次合并当前权值最小的两棵树，使带权路径长度最小": True,
        "哈夫曼树中权值较大的叶子通常离根较近": True,
        "哈夫曼编码是一种前缀码": True,
        "给定权值可能存在多棵结构不同但 WPL 相同的哈夫曼树": True,
        "哈夫曼树一定是唯一的": False,
        "权值最小的叶子一定直接挂在根结点下": False,
        "哈夫曼编码对每个字符都是唯一的": False,
        "哈夫曼树的所有叶子都在同一层": False,
    }
    return facts[text]


def merge_sort_passes(values: list[int]) -> list[list[int]]:
    result = list(values)
    passes = []
    width = 1
    while width < len(result):
        merged = []
        for start in range(0, len(result), 2 * width):
            left = result[start:start + width]
            right = result[start + width:start + 2 * width]
            i = j = 0
            while i < len(left) and j < len(right):
                if left[i] <= right[j]:
                    merged.append(left[i]); i += 1
                else:
                    merged.append(right[j]); j += 1
            merged.extend(left[i:])
            merged.extend(right[j:])
        result = merged
        passes.append(result.copy())
        width *= 2
    return passes


def multiway_order(lists: list[list[int]]) -> list[int]:
    return sorted(value for values in lists for value in values)


def radix_passes(values: list[int]) -> list[list[int]]:
    digits = max((len(str(abs(value))) for value in values), default=0)
    result = list(values)
    passes = []
    for place in range(digits):
        buckets = [[] for _ in range(10)]
        for value in result:
            buckets[(value // (10 ** place)) % 10].append(value)
        result = [value for bucket in buckets for value in bucket]
        passes.append(result.copy())
    return passes


def sparse_triple_table(entries: list[tuple[int, int, int]], transpose: bool = False) -> list[tuple[int, int, int]]:
    rows = [(col, row, value) for row, col, value in entries] if transpose else list(entries)
    return sorted(rows)


def cross_link(row: int, col: int) -> str:
    return f"第 {row} 行链表和第 {col} 列链表"


def space_complexity(mode: str, n: int = 0, height: int = 0) -> str:
    if mode == "tree_recursive":
        return "O(h)"
    if mode in ("graph_bfs", "graph_dfs"):
        return "O(n)"
    raise ValueError("未知的遍历空间模式")


def critical_path_metrics(size: int, edges: list[tuple[int, int, int]]) -> dict:
    outgoing = {node: [] for node in range(1, size + 1)}
    for left, right, weight in edges:
        outgoing[left].append((right, weight))
    earliest = {node: 0 for node in range(1, size + 1)}
    for node in range(1, size + 1):
        for right, weight in outgoing[node]:
            earliest[right] = max(earliest[right], earliest[node] + weight)
    project = max(earliest.values())
    latest = {node: project for node in range(1, size + 1)}
    for node in range(size, 0, -1):
        for right, weight in outgoing[node]:
            latest[node] = min(latest[node], latest[right] - weight)
    critical = [(left, right) for left, right, weight in edges
                if earliest[left] + weight == latest[right]]
    return {"earliest": earliest, "latest": latest, "project": project, "critical": critical}


def avl_rotation(order: list[int]) -> str:
    if len(order) != 3:
        raise ValueError("AVL 旋转需要三个插入关键字")
    low, middle, high = sorted(order)
    mapping = {
        (high, middle, low): "LL",
        (low, middle, high): "RR",
        (high, low, middle): "LR",
        (low, high, middle): "RL",
    }
    return mapping.get(tuple(order), "unknown")


def btree_bound(order: int, ask: str) -> int:
    if order < 3:
        raise ValueError("B 树阶数至少为 3")
    return {
        "max_keys": order - 1,
        "min_keys": math.ceil(order / 2) - 1,
        "max_children": order,
        "min_children": math.ceil(order / 2),
    }[ask]


def bplus_fact(text: str) -> bool:
    facts = {
        "B+ 树的所有关键字都出现在叶子结点": True,
        "B+ 树的非叶结点只作索引，不保存记录的完整数据": True,
        "B+ 树的叶子结点按关键字大小链接，支持顺序遍历": True,
        "B+ 树的叶子结点都在同一层": True,
        "B+ 树的非叶结点也直接存储完整记录": False,
        "B+ 树的叶子结点之间没有链接": False,
        "B+ 树不支持范围查询": False,
        "B+ 树的高度一定比同阶 B 树高": False,
    }
    return facts[text]


def replacement_average(memory: int) -> int:
    if memory <= 0:
        raise ValueError("内存容量必须为正")
    return 2 * memory


def loser_comparisons(leaves: int) -> int:
    if leaves < 2 or leaves & (leaves - 1):
        raise ValueError("败者树叶子数应为不小于 2 的 2 的幂")
    return int(math.log2(leaves))


def quadratic_steps(size: int, keys: list[int]) -> list[dict]:
    return [{"key": key, "path": path} for key, path in zip(keys, quadratic_probe(size, keys))]


def double_steps(size: int, keys: list[int]) -> list[dict]:
    return [{"key": key, "path": path} for key, path in zip(keys, double_hash_probe(size, keys))]


def rehash_steps(size: int, keys: list[int]) -> list[dict]:
    new_size, trace = rehash_probe(size, keys)
    return [{"key": key, "new_size": new_size, "path": path} for key, path in zip(keys, trace)]


def threaded_steps(tree) -> list[dict]:
    sequence = threaded_inorder(tree)
    return [{"node": node, "successor": sequence[index + 1] if index + 1 < len(sequence) else None}
            for index, node in enumerate(sequence)]


def huffman_decode_steps(codes: dict[str, str], encoded: str) -> list[dict]:
    reverse = {code: char for char, code in codes.items()}
    result = []
    current = ""
    for bit in encoded:
        current += bit
        if current in reverse:
            result.append({"code": current, "char": reverse[current]})
            current = ""
    if current:
        raise ValueError("编码串没有完整匹配")
    return result


def merge_steps(values: list[int]) -> list[dict]:
    return [{"pass": index + 1, "values": values}
            for index, values in enumerate(merge_sort_passes(values))]


def radix_steps(values: list[int]) -> list[dict]:
    return [{"pass": index + 1, "values": values}
            for index, values in enumerate(radix_passes(values))]


def multiway_steps(lists: list[list[int]]) -> list[dict]:
    return [{"lists": [list(values) for values in lists], "merged": multiway_order(lists)}]


def sparse_steps(entries: list[tuple[int, int, int]]) -> list[dict]:
    return [{"row": row, "col": col, "value": value} for row, col, value in sparse_triple_table(entries)]


def cross_steps(row: int, col: int) -> list[dict]:
    return [{"row": row, "col": col, "links": cross_link(row, col)}]


def replacement_steps(memory: int) -> list[dict]:
    return [{"memory": memory, "average_run": replacement_average(memory)}]


def loser_steps(leaves: int) -> list[dict]:
    return [{"leaves": leaves, "comparisons": loser_comparisons(leaves)}]


SUPPORTS = {
    "heap_sort": MethodSupport("heap_sort", "8.4", "build_max_heap", "heap_sort_steps", "binary_tree",
                               ("空序列", "单元素", "已排序", "逆序"), ""),
    "expression_eval": MethodSupport("expression_eval", "3.2", "evaluate_postfix", "expression_steps", "none",
                                     ("单操作数", "单运算符", "中间负数", "多运算符"), "单步栈运算，无树形图。"),
    "number_base_out": MethodSupport("number_base_out", "3.2", "format_base", "base_steps", "table",
                                     ("0", "255/十六进制", "1 位二进制"), ""),
    "number_base_in": MethodSupport("number_base_in", "3.2", "parse_base", None, "table",
                                    ("0", "FF/十六进制", "1 位二进制"), "按位权展开是单步计算，无多步图。"),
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
                                      ("单结点", "只有左孩子", "最后结点无后继"), "线索指针图由教材/前端 binary_tree_diagram 承担，当前规则只核验后继。"),
    "huffman_decode": MethodSupport("huffman_decode", "5.6", "huffman_decode", "huffman_decode_steps", "table",
                                    ("单字符码", "边界码字", "空串"), "解码用码表匹配，无独立树形图。"),
    "huffman_optimality": MethodSupport("huffman_optimality", "5.6", "huffman_fact", None, "none",
                                        ("最小 WPL", "非唯一性", "错误绝对化"), "事实卡核验，不是证明题量表。"),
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
    "traversal_space": MethodSupport("traversal_space", "1.5", "space_complexity", None, "none",
                                     ("单结点", "链式树", "大图"), "只给复杂度结论，无步骤图。"),
    "critical_path": MethodSupport("critical_path", "6.6", "critical_path_metrics", "critical_path_metrics", "timeline",
                                   ("单链", "并行边", "单源单汇"), "ve/vl 用表格/时间线展示。"),
    "avl_rotate": MethodSupport("avl_rotate", "7.3", "avl_rotation", "avl_rotation", "rotation",
                                ("LL", "RR", "LR", "RL"), "旋转类型可判定；完整平衡树图形未接入。"),
    "btree_order": MethodSupport("btree_order", "7.3", "btree_bound", None, "table",
                                 ("m=3", "m=6"), "范围表，无树形图。"),
    "bplus_order": MethodSupport("bplus_order", "7.3", "bplus_fact", None, "none",
                                 ("真事实", "假事实"), "事实卡核验，不是 B+ 树操作模拟。"),
    "replacement_selection": MethodSupport("replacement_selection", "8.7", "replacement_average", "replacement_steps", "table",
                                           ("memory=1", "memory=800"), "平均段长口径，未实现完整置换—选择模拟。"),
    "loser_tree": MethodSupport("loser_tree", "8.7", "loser_comparisons", "loser_steps", "table",
                                ("k=4", "k=128"), "比较次数口径，未实现完整败者树更新过程。"),
}


def support_for(method: str) -> MethodSupport | None:
    return SUPPORTS.get(method)

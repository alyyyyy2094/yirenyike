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


def selection_sort_steps(values: list[int]) -> list[dict]:
    """简单选择排序：每趟在未排序区选最小元素，与未排序区首位交换。"""
    result = list(values)
    steps = [{"pass": 0, "values": list(result), "selected": None, "swapped": False}]
    for start in range(len(result) - 1):
        minimum = start
        for index in range(start + 1, len(result)):
            if result[index] < result[minimum]:
                minimum = index
        swapped = minimum != start
        if swapped:
            result[start], result[minimum] = result[minimum], result[start]
        steps.append({
            "pass": start + 1,
            "values": list(result),
            "selected": minimum,
            "swapped": swapped,
        })
    return steps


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


HUFFMAN_FACTS = {
    "哈夫曼算法每次合并当前权值最小的两棵树，使带权路径长度最小": True,
    "哈夫曼树中权值较大的叶子通常离根较近": True,
    "哈夫曼编码是一种前缀码": True,
    "给定权值可能存在多棵结构不同但 WPL 相同的哈夫曼树": True,
    "哈夫曼树一定是唯一的": False,
    "权值最小的叶子一定直接挂在根结点下": False,
    "哈夫曼编码对每个字符都是唯一的": False,
    "哈夫曼树的所有叶子都在同一层": False,
}


def huffman_fact(text: str) -> bool:
    return HUFFMAN_FACTS[text]


def huffman_optimality_steps() -> list[dict]:
    """最优性事实卡的可渲染步骤；明确不是形式证明。"""
    return [{"claim": text, "holds": value} for text, value in HUFFMAN_FACTS.items()]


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


BPLUS_FACTS = {
    "B+ 树的所有关键字都出现在叶子结点": True,
    "B+ 树的非叶结点只作索引，不保存记录的完整数据": True,
    "B+ 树的叶子结点按关键字大小链接，支持顺序遍历": True,
    "B+ 树的叶子结点都在同一层": True,
    "B+ 树的非叶结点也直接存储完整记录": False,
    "B+ 树的叶子结点之间没有链接": False,
    "B+ 树不支持范围查询": False,
    "B+ 树的高度一定比同阶 B 树高": False,
}


def bplus_fact(text: str) -> bool:
    return BPLUS_FACTS[text]


def bplus_order_steps() -> list[dict]:
    """B+ 树结构事实表；完整插入/删除仍不在本轮范围。"""
    return [{"claim": text, "holds": value} for text, value in BPLUS_FACTS.items()]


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


def replacement_selection_trace(values: list[int], memory: int) -> tuple[list[list[int]], list[dict]]:
    """完整置换—选择模拟：输出各归并段及每一步的堆/待定区状态。"""
    if memory <= 0:
        raise ValueError("内存容量必须为正")
    source = list(values)
    if not source:
        return [], []
    heap: list[tuple[int, int]] = []
    pending: list[tuple[int, int]] = []
    serial = 0
    index = 0
    runs: list[list[int]] = []
    current: list[int] = []
    steps: list[dict] = []

    for _ in range(min(memory, len(source))):
        heapq.heappush(heap, (source[index], serial))
        serial += 1
        index += 1

    while heap or pending:
        if not heap:
            runs.append(current)
            steps.append({
                "phase": "run_end", "run": len(runs), "output": None,
                "current": list(current), "heap": [], "pending": [],
            })
            current = []
            heap, pending = pending, []
            heapq.heapify(heap)
            continue
        value, _ = heapq.heappop(heap)
        current.append(value)
        if index < len(source):
            new_value = source[index]
            index += 1
            target = heap if new_value >= value else pending
            heapq.heappush(target, (new_value, serial))
            serial += 1
        steps.append({
            "phase": "output", "run": len(runs) + 1, "output": value,
            "current": list(current),
            "heap": [item[0] for item in sorted(heap)],
            "pending": [item[0] for item in sorted(pending)],
        })
        if not heap:
            runs.append(current)
            steps.append({
                "phase": "run_end", "run": len(runs), "output": None,
                "current": list(current), "heap": [], "pending": [item[0] for item in sorted(pending)],
            })
            current = []
            if pending:
                heap, pending = pending, []
                heapq.heapify(heap)
    if current:
        runs.append(current)
    return runs, steps


def replacement_steps(memory: int, values: list[int] | None = None) -> list[dict]:
    """默认示例用于页面演示；也可传入任意随机输入。"""
    runs, trace = replacement_selection_trace(list(values or [4, 2, 7, 1, 5, 3]), memory)
    if trace:
        trace.append({
            "phase": "summary", "run": len(runs), "output": None,
            "current": [], "heap": [], "pending": [],
            "runs": runs, "average_run": replacement_average(memory),
        })
    return trace


def loser_tree_trace(values: list[int], updates: list[tuple[int, int]] | None = None) -> dict:
    """完整败者树构建与逐叶更新；比较次数等于 log2(k)。"""
    leaves = list(values)
    size = len(leaves)
    if size < 2 or size & (size - 1):
        raise ValueError("败者树叶子数应为不小于 2 的 2 的幂")
    winner: list[int | None] = [None] * (2 * size)
    loser: list[int | None] = [None] * (2 * size)
    for index in range(size):
        winner[size + index] = index

    def rebuild(node: int) -> None:
        left, right = winner[2 * node], winner[2 * node + 1]
        if left is None:
            winner[node], loser[node] = right, None
        elif right is None:
            winner[node], loser[node] = left, None
        elif leaves[left] <= leaves[right]:
            winner[node], loser[node] = left, right
        else:
            winner[node], loser[node] = right, left

    for node in range(size - 1, 0, -1):
        rebuild(node)

    def snapshot(phase: str, **extra) -> dict:
        return {
            "phase": phase,
            "values": list(leaves),
            "losers": [None if item is None else {"index": item, "value": leaves[item]}
                       for item in loser[1:size]],
            "winner": None if winner[1] is None else {"index": winner[1], "value": leaves[winner[1]]},
            "comparisons": int(math.log2(size)),
            **extra,
        }

    steps = [snapshot("build")]
    applied = updates if updates is not None else [(index, leaves[index] + size - index) for index in range(size)]
    for leaf, new_value in applied:
        if not 0 <= leaf < size:
            raise ValueError("更新叶子下标越界")
        leaves[leaf] = new_value
        node = size + leaf
        while node > 1:
            node //= 2
            rebuild(node)
        steps.append(snapshot("update", updated_leaf=leaf, new_value=new_value))
    return {
        "values": list(values),
        "steps": steps,
        "winner": None if winner[1] is None else {"index": winner[1], "value": leaves[winner[1]]},
        "comparisons_per_update": int(math.log2(size)),
    }


def loser_steps(leaves: int) -> list[dict]:
    trace = loser_tree_trace([leaves - index for index in range(leaves)])
    return trace["steps"]


# ---------- AVL 完整插入、旋转与树形快照 ----------

def _avl_node(value: int) -> dict:
    return {"value": value, "left": None, "right": None, "height": 1}


def _avl_height(node) -> int:
    return node["height"] if node else 0


def _avl_update(node) -> None:
    node["height"] = 1 + max(_avl_height(node["left"]), _avl_height(node["right"]))


def _avl_balance(node) -> int:
    return _avl_height(node["left"]) - _avl_height(node["right"]) if node else 0


def _avl_rotate_right(node):
    pivot = node["left"]
    node["left"] = pivot["right"]
    pivot["right"] = node
    _avl_update(node)
    _avl_update(pivot)
    return pivot


def _avl_rotate_left(node):
    pivot = node["right"]
    node["right"] = pivot["left"]
    pivot["left"] = node
    _avl_update(node)
    _avl_update(pivot)
    return pivot


def _avl_insert(node, value: int, rotations: list[str]):
    if node is None:
        return _avl_node(value)
    if value < node["value"]:
        node["left"] = _avl_insert(node["left"], value, rotations)
    elif value > node["value"]:
        node["right"] = _avl_insert(node["right"], value, rotations)
    else:
        return node
    _avl_update(node)
    balance = _avl_balance(node)
    if balance > 1 and value < node["left"]["value"]:
        rotations.append("LL")
        return _avl_rotate_right(node)
    if balance < -1 and value > node["right"]["value"]:
        rotations.append("RR")
        return _avl_rotate_left(node)
    if balance > 1 and value > node["left"]["value"]:
        rotations.append("LR")
        node["left"] = _avl_rotate_left(node["left"])
        return _avl_rotate_right(node)
    if balance < -1 and value < node["right"]["value"]:
        rotations.append("RL")
        node["right"] = _avl_rotate_right(node["right"])
        return _avl_rotate_left(node)
    return node


def avl_diagram(root) -> dict:
    nodes: list[dict] = []
    edges: list[dict] = []

    def walk(node, node_id: str) -> None:
        if node is None:
            return
        nodes.append({"id": node_id, "label": str(node["value"])})
        for bit, child in (("0", node["left"]), ("1", node["right"])):
            if child is not None:
                child_id = f"{node_id}{bit}"
                edges.append({"from": node_id, "to": child_id, "label": bit})
                walk(child, child_id)

    walk(root, "root")
    return {"kind": "rotation" if edges else "binary_tree", "root": "root", "nodes": nodes, "edges": edges}


def avl_values(root) -> list[int]:
    if root is None:
        return []
    return [*avl_values(root["left"]), root["value"], *avl_values(root["right"])]


def avl_steps(order: list[int]) -> list[dict]:
    root = None
    steps: list[dict] = []
    for value in order:
        rotations: list[str] = []
        root = _avl_insert(root, value, rotations)
        steps.append({
            "inserted": value,
            "rotations": rotations,
            "values": avl_values(root),
            "diagram": avl_diagram(root),
        })
    return steps


def avl_build(order: list[int]) -> dict | None:
    root = None
    for value in order:
        root = _avl_insert(root, value, [])
    return root


# ---------- 其余无步骤方法的可渲染步骤 ----------

def number_base_in_steps(text: str, base: int) -> list[dict]:
    if base not in (2, 8, 16):
        raise ValueError("只支持 2/8/16 进制")
    digits = text.strip().upper()
    if not digits:
        raise ValueError("进制串不能为空")
    steps = []
    for offset, char in enumerate(digits):
        power = len(digits) - offset - 1
        digit = int(char, base)
        steps.append({"digit": char, "power": power, "contribution": digit * (base ** power)})
    return steps


def traversal_space_steps() -> list[dict]:
    return [
        {"mode": "递归遍历", "space": "O(h)", "note": "递归栈最大深度等于树高"},
        {"mode": "BFS 遍历", "space": "O(n)", "note": "队列最坏保存一层顶点"},
        {"mode": "DFS 非递归", "space": "O(n)", "note": "栈最坏保存一条路径"},
    ]


def btree_order_steps(order: int) -> list[dict]:
    return [
        {"item": "关键字上限", "value": btree_bound(order, "max_keys")},
        {"item": "关键字下限", "value": btree_bound(order, "min_keys")},
        {"item": "孩子上限", "value": btree_bound(order, "max_children")},
        {"item": "孩子下限", "value": btree_bound(order, "min_children")},
    ]


def array_tree_diagram(values: list[int]) -> dict:
    nodes = [{"id": str(index + 1), "label": str(value)} for index, value in enumerate(values)]
    edges = []
    for index in range(len(values)):
        for bit, child in (("0", 2 * index + 1), ("1", 2 * index + 2)):
            if child < len(values):
                edges.append({"from": str(index + 1), "to": str(child + 1), "label": bit})
    return {"kind": "binary_tree", "root": "1" if values else None, "nodes": nodes, "edges": edges}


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

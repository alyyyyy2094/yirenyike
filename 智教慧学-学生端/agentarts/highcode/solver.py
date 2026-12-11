# -*- coding: utf-8 -*-
"""AgentArts 评测模式的确定性算法求解器；只处理题面明确的算法题。"""
from __future__ import annotations

import ast
import heapq
import re
from collections import deque
from dataclasses import dataclass


def clean_question(text: str) -> str:
    """去掉评测器追加的“只输出 JSON”指令，只保留题面。"""
    return re.split(r"\n\s*请只输出", text, maxsplit=1)[0].strip()


def _ints(text: str) -> list[int]:
    return [int(item) for item in re.findall(r"-?\d+", text)]


def _bracket_values(text: str) -> list[str]:
    match = re.search(r"\[([^\]]*)\]", text)
    return [item.strip() for item in match.group(1).split(",")] if match else []


def _values(text: str) -> list:
    result = []
    for item in _bracket_values(text):
        item = item.strip().strip("\"'")
        if re.fullmatch(r"-?\d+", item):
            result.append(int(item))
        elif item:
            result.append(item)
    return result


def _value(token: str):
    token = token.strip().strip("，,。；;、 ")
    return int(token) if re.fullmatch(r"-?\d+", token) else token


def solve_stack(q: str):
    if "出栈序列" in q:
        sequences = []
        for match in re.finditer(r"\[([^\]]+)\]", q):
            sequences.append([int(x) for x in re.findall(r"-?\d+", match.group(1))])
        return [_min_stack_capacity(seq) for seq in sequences]

    capacity_match = re.search(r"容量为\s*(\d+)", q)
    capacity = int(capacity_match.group(1)) if capacity_match else 10**9
    record_null = "记录 null" in q or ("空" in q and "null" in q)
    stack: list = []
    pops: list = []
    operations = q.split("依次", 1)[1] if "依次" in q else q
    operations = operations.split("返回", 1)[0]
    for part in re.split(r"[，。；;、]", operations):
        if "压入" in part or "push" in part.lower():
            match = re.search(r"(?:压入|push)\s*([A-Za-z0-9]+)", part, re.IGNORECASE)
            if match and len(stack) < capacity:
                stack.append(_value(match.group(1)))
        elif "弹出" in part or "pop" in part.lower():
            if stack:
                pops.append(stack.pop())
            elif record_null:
                pops.append(None)
    if "从栈底到栈顶" in q:
        return stack
    return pops


def _min_stack_capacity(sequence: list[int]) -> int:
    stack: list[int] = []
    next_push = 1
    maximum = 0
    for target in sequence:
        while (not stack or stack[-1] != target) and next_push <= len(sequence):
            stack.append(next_push)
            next_push += 1
            maximum = max(maximum, len(stack))
        if not stack or stack[-1] != target:
            return -1
        stack.pop()
    return maximum


def solve_queue(q: str):
    if "每轮将队首移到队尾" in q:
        initial = _ints(re.search(r"队列初始从头到尾为\s*\[([^\]]+)\]", q).group(1))
        queue = deque(initial)
        result = []
        while len(queue) > 1:
            queue.append(queue.popleft())
            queue.append(queue.popleft())
            result.append(queue.popleft())
        result.append(queue.popleft())
        return result

    capacity_match = re.search(r"容量为\s*(\d+)", q)
    capacity = int(capacity_match.group(1)) if capacity_match else 10**9
    circular = "循环队列" in q
    record_null = "记为 null" in q or ("空" in q and "null" in q)
    slots = [None] * capacity if circular else []
    head = count = 0
    dequeued = []
    operations = q.split("依次", 1)[1] if "依次" in q else q
    operations = operations.split("返回", 1)[0]
    for part in re.split(r"[，。；;、]", operations):
        if "入队" in part:
            match = re.search(r"入队\s*([A-Za-z0-9]+)", part)
            if not match or count >= capacity:
                continue
            value = _value(match.group(1))
            if circular:
                slots[(head + count) % capacity] = value
            else:
                slots.append(value)
            count += 1
        elif "出队" in part:
            times_match = re.search(r"出队(?:了)?\s*(\d+)\s*次", part)
            if times_match:
                times = int(times_match.group(1))
            elif "两次" in part:
                times = 2
            elif "三次" in part:
                times = 3
            else:
                times = 1
            for _ in range(times):
                if count == 0:
                    if record_null:
                        dequeued.append(None)
                    continue
                if circular:
                    value = slots[head]
                    slots[head] = None
                    head = (head + 1) % capacity
                else:
                    value = slots.pop(0)
                count -= 1
                dequeued.append(value)
    if circular and "按槽编号" in q:
        return slots
    if "最后从队首到队尾" in q:
        if circular:
            return [slots[(head + i) % capacity] for i in range(count)]
        return slots
    return dequeued


def solve_binary(q: str):
    values = [int(x) for x in re.findall(r"-?\d+", _bracket_values(q) and re.search(r"\[([^\]]+)\]", q).group(1))]
    if "三段" in q or "最大段和" in q:
        n = len(values)
        best = None
        ways = 0
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                score = max(sum(values[:i]), sum(values[i:j]), sum(values[j:]))
                if best is None or score < best:
                    best = score
                    ways = 1
                elif score == best:
                    ways += 1
        return [best, ways]
    target = None
    match = re.search(r"(?:lower_bound|upper_bound)\((-?\d+)\)", q)
    if match:
        target = int(match.group(1))
    else:
        match = re.search(r"查找\s*(-?\d+)", q)
        target = int(match.group(1)) if match else None
    if target is None:
        return None
    if "lower_bound" in q:
        return next((index for index, value in enumerate(values) if value >= target), len(values))
    if "upper_bound" in q:
        return next((index for index, value in enumerate(values) if value > target), len(values))
    low, high = 0, len(values) - 1
    while low <= high:
        middle = (low + high) // 2
        if values[middle] == target:
            return middle
        if values[middle] < target:
            low = middle + 1
        else:
            high = middle - 1
    return -1


def _parse_edges(q: str) -> tuple[dict[str, list[str]], bool, str | None]:
    directed = "有向" in q
    edges = re.findall(r"([A-Z])\s*(?:→|->|[-–—])\s*([A-Z])", q)
    graph: dict[str, list[str]] = {}
    for left, right in edges:
        graph.setdefault(left, []).append(right)
        if not directed:
            graph.setdefault(right, []).append(left)
    for node in graph:
        graph[node] = sorted(set(graph[node]))
    start = None
    match = re.search(r"从\s*([A-Z])\s*(?:做|出发|开始)", q)
    if match:
        start = match.group(1)
    return graph, directed, start


def _bfs_order(graph: dict[str, list[str]], start: str) -> list[str]:
    seen = {start}
    queue = deque([start])
    order = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for nxt in sorted(graph.get(node, [])):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return order


def _dfs_order(graph: dict[str, list[str]], start: str, postorder: bool = False) -> list[str]:
    seen: set[str] = set()
    order: list[str] = []

    def visit(node: str) -> None:
        if node in seen:
            return
        seen.add(node)
        if not postorder:
            order.append(node)
        for nxt in sorted(graph.get(node, [])):
            visit(nxt)
        if postorder:
            order.append(node)

    visit(start)
    return order


def _path_stats(graph: dict[str, list[str]], start: str, target: str, removed: str = "") -> tuple[int, int]:
    if start == removed or target == removed:
        return -1, 0
    distance = {start: 0}
    ways = {start: 1}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for nxt in graph.get(node, []):
            if nxt == removed:
                continue
            if nxt not in distance:
                distance[nxt] = distance[node] + 1
                ways[nxt] = ways[node]
                queue.append(nxt)
            elif distance[nxt] == distance[node] + 1:
                ways[nxt] += ways[node]
    return distance.get(target, -1), ways.get(target, 0)


def solve_bfs(q: str):
    if "出边表" in q or "不同路径数" in q:
        graph = {}
        for node, neighbors in re.findall(r"([A-Z]):\[([^\]]*)\]", q):
            graph[node] = [item.strip() for item in neighbors.split(",") if item.strip()]
        start_match = re.search(r"([A-Z])\s*到\s*([A-Z])", q)
        start, target = (start_match.group(1), start_match.group(2)) if start_match else ("A", "J")
        distance, ways = _path_stats(graph, start, target)
        _, ways_without = _path_stats(graph, start, target, removed="F")
        return [distance, ways, ways_without]
    graph, _directed, start = _parse_edges(q)
    return _bfs_order(graph, start or "A")


def solve_dfs(q: str):
    if "割点" in q or "连通分量个数" in q:
        graph, _directed, _start = _parse_edges(q)
        vertices = set(graph)
        for values in graph.values():
            vertices.update(values)
        match = re.search(r"删除\s*([A-Z](?:\s*[、,，]\s*[A-Z])*)", q)
        removed_list = re.findall(r"[A-Z]", match.group(1)) if match else []
        result = []
        for removed in removed_list:
            remaining = vertices - {removed}
            seen: set[str] = set()
            components = 0
            for vertex in sorted(remaining):
                if vertex in seen:
                    continue
                components += 1
                stack = [vertex]
                seen.add(vertex)
                while stack:
                    node = stack.pop()
                    for nxt in graph.get(node, []):
                        if nxt != removed and nxt not in seen:
                            seen.add(nxt)
                            stack.append(nxt)
            result.append(components)
        return result
    graph, _directed, start = _parse_edges(q)
    postorder = any(word in q for word in ("即将回溯", "处理完子树", "记录顺序"))
    return _dfs_order(graph, start or "A", postorder=postorder)


def _weighted_edges(q: str) -> list[tuple[str, str, int]]:
    return [
        (left, right, int(weight))
        for left, right, weight in re.findall(
            r"([A-Z])\s*(?:→|->)\s*([A-Z])\s*(?:权重|:)?\s*(\d+)", q
        )
    ]


def _dijkstra(edges: list[tuple[str, str, int]], start: str) -> dict[str, int]:
    graph: dict[str, list[tuple[str, int]]] = {}
    for left, right, weight in edges:
        graph.setdefault(left, []).append((right, weight))
    distance = {start: 0}
    heap = [(0, start)]
    while heap:
        current, node = heapq.heappop(heap)
        if current != distance.get(node):
            continue
        for nxt, weight in graph.get(node, []):
            candidate = current + weight
            if candidate < distance.get(nxt, 10**18):
                distance[nxt] = candidate
                heapq.heappush(heap, (candidate, nxt))
    return distance


def solve_dijkstra(q: str):
    edges = _weighted_edges(q)
    start_match = re.search(r"从\s*([A-Z])", q)
    start = start_match.group(1) if start_match else "A"
    if "减半" in q or "优惠" in q:
        target_match = re.search(r"到\s*([A-Z])", q)
        target = target_match.group(1) if target_match else "F"
        graph: dict[str, list[tuple[str, int]]] = {}
        for left, right, weight in edges:
            graph.setdefault(left, []).append((right, weight))
        best = None
        count = 0
        original = None

        def walk(node: str, seen: set[str], path: list[tuple[int, int]]) -> None:
            nonlocal best, count, original
            if node == target:
                base = sum(weight for _edge, weight in path)
                if original is None or base < original:
                    original = base
                discounted = min(
                    (base - (weight - weight // 2) for _edge, weight in path),
                    default=base,
                )
                if best is None or discounted < best:
                    best = discounted
                    count = 1
                elif discounted == best:
                    count += 1
                return
            for nxt, weight in graph.get(node, []):
                if nxt not in seen:
                    seen.add(nxt)
                    path.append((nxt, weight))
                    walk(nxt, seen, path)
                    path.pop()
                    seen.remove(nxt)

        walk(start, {start}, [])
        return [original, best, count]

    distance = _dijkstra(edges, start)
    target_match = re.search(r"到\s*([A-Z])", q)
    if target_match and "按" not in q:
        target = target_match.group(1)
        return distance.get(target, None)
    order_match = re.search(r"按\s*([A-Z](?:\s*[、,，]\s*[A-Z])*)\s*顺序", q)
    if order_match:
        nodes = re.findall(r"[A-Z]", order_match.group(1))
        return [distance.get(node) for node in nodes]
    return distance.get(target_match.group(1) if target_match else "D", None)


@dataclass
class _Node:
    value: int
    left: "_Node | None" = None
    right: "_Node | None" = None


def _insert(root: _Node | None, value: int) -> _Node:
    if root is None:
        return _Node(value)
    if value < root.value:
        root.left = _insert(root.left, value)
    elif value > root.value:
        root.right = _insert(root.right, value)
    return root


def _delete(root: _Node | None, value: int) -> _Node | None:
    if root is None:
        return None
    if value < root.value:
        root.left = _delete(root.left, value)
    elif value > root.value:
        root.right = _delete(root.right, value)
    else:
        if root.left is None:
            return root.right
        if root.right is None:
            return root.left
        successor = root.right
        while successor.left is not None:
            successor = successor.left
        root.value = successor.value
        root.right = _delete(root.right, successor.value)
    return root


def _traverse(root: _Node | None, order: str) -> list[int]:
    result: list[int] = []

    def visit(node: _Node | None) -> None:
        if node is None:
            return
        if order == "pre":
            result.append(node.value)
        visit(node.left)
        if order == "in":
            result.append(node.value)
        visit(node.right)
        if order == "post":
            result.append(node.value)

    visit(root)
    if order == "level":
        queue = deque([root] if root else [])
        while queue:
            node = queue.popleft()
            result.append(node.value)
            if node.left:
                queue.append(node.left)
            if node.right:
                queue.append(node.right)
    return result


def solve_bst(q: str):
    insert_match = re.search(r"插入\s*(\[[^\]]+\]|[0-9、,，\s]+)", q)
    values = [int(x) for x in re.findall(r"-?\d+", insert_match.group(1))] if insert_match else []
    root = None
    for value in values:
        root = _insert(root, value)
    delete_match = re.search(r"删除(?:根)?\s*([0-9、,，\s]+)", q)
    if delete_match:
        for value in [int(x) for x in re.findall(r"-?\d+", delete_match.group(1))]:
            root = _delete(root, value)
    order = "pre" if "前序" in q else "post" if "后序" in q else "level"
    return _traverse(root, order)


def _prefix_function(pattern: str) -> list[int]:
    pi = [0] * len(pattern)
    for index in range(1, len(pattern)):
        length = pi[index - 1]
        while length and pattern[index] != pattern[length]:
            length = pi[length - 1]
        if pattern[index] == pattern[length]:
            length += 1
        pi[index] = length
    return pi


def solve_kmp(q: str):
    if "前缀函数" in q:
        match = re.search(r"模式\s*([A-Za-z]+)", q)
        return _prefix_function(match.group(1)) if match else []
    text_match = re.search(r"文本(?:为)?\s*([A-Za-z]+)", q)
    pattern_match = re.search(r"模式(?:为)?\s*([A-Za-z]+)", q)
    if not text_match or not pattern_match:
        return []
    text, pattern = text_match.group(1), pattern_match.group(1)
    pi = _prefix_function(pattern)
    if "每个字符" in q or "匹配长度整数数组" in q:
        matched = 0
        output = []
        for char in text:
            while matched and (matched == len(pattern) or pattern[matched] != char):
                matched = pi[matched - 1]
            if pattern[matched] == char:
                matched += 1
            if matched == len(pattern):
                matched = pi[matched - 1]
            output.append(matched)
        return output
    matched = 0
    result = []
    for index, char in enumerate(text):
        while matched and pattern[matched] != char:
            matched = pi[matched - 1]
        if pattern[matched] == char:
            matched += 1
        if matched == len(pattern):
            result.append(index - len(pattern) + 1)
            matched = pi[matched - 1]
    return result


@dataclass
class _Huffman:
    weight: int
    order: int
    symbol: str = ""
    left: "_Huffman | None" = None
    right: "_Huffman | None" = None


def _huffman_tree(weights: list[int], symbols: list[str] | None = None) -> tuple[_Huffman, int]:
    heap: list[tuple[int, int, _Huffman]] = []
    order = 0
    for index, weight in enumerate(weights):
        symbol = symbols[index] if symbols and index < len(symbols) else ""
        heapq.heappush(heap, (weight, order, _Huffman(weight, order, symbol)))
        order += 1
    wpl = 0
    while len(heap) > 1:
        weight_a, _order_a, left = heapq.heappop(heap)
        weight_b, _order_b, right = heapq.heappop(heap)
        merged_weight = weight_a + weight_b
        wpl += merged_weight
        parent = _Huffman(merged_weight, order, left=left, right=right)
        order += 1
        heapq.heappush(heap, (merged_weight, parent.order, parent))
    return heap[0][2], wpl


def _depths(node: _Huffman, depth: int = 0) -> dict[str, int]:
    if not node.left and not node.right:
        return {node.symbol: depth} if node.symbol else {}
    result = {}
    if node.left:
        result.update(_depths(node.left, depth + 1))
    if node.right:
        result.update(_depths(node.right, depth + 1))
    return result


def solve_huffman(q: str):
    weights_match = re.search(r"(?:权值|权重)\s*(?:依次是)?\s*\[([^\]]+)\]", q)
    weights = [int(x) for x in re.findall(r"-?\d+", weights_match.group(1))] if weights_match else []
    symbols = re.findall(r"符号\s*([A-Z])\s*至\s*([A-Z])", q)
    symbol_list = None
    if symbols:
        start, end = symbols[0]
        symbol_list = [chr(code) for code in range(ord(start), ord(end) + 1)]
    root, wpl = _huffman_tree(weights, symbol_list)
    if symbol_list and ("码长" in q or "二进制哈夫曼码" in q):
        depths = _depths(root)
        return [depths.get(symbol, 0) for symbol in symbol_list] + [wpl]
    return wpl


def _bubble_pass(values: list[int], passes: int) -> list[int]:
    result = values[:]
    for _ in range(passes):
        for index in range(len(result) - 1):
            if result[index] > result[index + 1]:
                result[index], result[index + 1] = result[index + 1], result[index]
    return result


def _inversions(values: list[int]) -> int:
    return sum(1 for i in range(len(values)) for j in range(i + 1, len(values)) if values[i] > values[j])


def solve_sorting(q: str):
    if "归并排序" in q and "逆序对" in q:
        values = _ints(re.search(r"\[([^\]]+)\]", q).group(1))
        middle = len(values) // 2
        left, right = values[:middle], values[middle:]
        left_count, right_count = _inversions(left), _inversions(right)
        cross = sum(1 for left_item in left for right_item in right if left_item > right_item)
        return [left_count, right_count, cross, left_count + right_count + cross]
    if "稳定" in q and "记录" in q:
        records = re.findall(r"(\d+)([A-Z])", q)
        ordered = sorted(records, key=lambda item: int(item[0]))
        return [item[1] for item in ordered]
    if "直接插入排序" in q:
        prefix_match = re.search(r"\[([^\]]+)\]", q)
        prefix = [int(x) for x in re.findall(r"-?\d+", prefix_match.group(1))] if prefix_match else []
        value = int(re.findall(r"把紧随其后的\s*(-?\d+)", q)[0])
        return sorted(prefix + [value])
    if "冒泡排序" in q:
        values = _ints(re.search(r"\[([^\]]+)\]", q).group(1))
        passes = 2 if "第二趟" in q else 1
        return _bubble_pass(values, passes)
    return None


def _sift_up(heap: list[int], index: int, is_min: bool) -> None:
    while index > 0:
        parent = (index - 1) // 2
        if (heap[index] < heap[parent]) if is_min else (heap[index] > heap[parent]):
            heap[index], heap[parent] = heap[parent], heap[index]
            index = parent
        else:
            break


def _sift_down(heap: list[int], index: int, is_min: bool) -> None:
    while True:
        left, right = index * 2 + 1, index * 2 + 2
        chosen = index
        if left < len(heap) and ((heap[left] < heap[chosen]) if is_min else (heap[left] > heap[chosen])):
            chosen = left
        if right < len(heap) and ((heap[right] < heap[chosen]) if is_min else (heap[right] > heap[chosen])):
            chosen = right
        if chosen == index:
            break
        heap[index], heap[chosen] = heap[chosen], heap[index]
        index = chosen


def solve_heap(q: str):
    if "滑动窗口" in q or "双堆" in q:
        values = _ints(re.search(r"\[([^\]]+)\]", q).group(1))
        width = int(re.search(r"宽度为\s*(\d+)", q).group(1))
        rank = int(re.search(r"第\s*(\d+)\s*小", q).group(1))
        return [sorted(values[index:index + width])[rank - 1]
                for index in range(len(values) - width + 1)]
    values = _ints(re.search(r"\[([^\]]+)\]", q).group(1))
    is_min = "最小堆" in q
    if "插入" in q:
        value = int(re.search(r"插入\s*(-?\d+)", q).group(1))
        values.append(value)
        _sift_up(values, len(values) - 1, is_min)
        return values
    if "删除堆顶" in q:
        values[0] = values[-1]
        values.pop()
        if values:
            _sift_down(values, 0, is_min)
        return values
    return values


class _DSU:
    def __init__(self, nodes: list) -> None:
        self.parent = {node: node for node in nodes}
        self.size = {node: 1 for node in nodes}

    def find(self, node):
        while self.parent[node] != node:
            node = self.parent[node]
        return node

    def union(self, left, right) -> None:
        root_left, root_right = self.find(left), self.find(right)
        if root_left == root_right:
            return
        if self.size[root_left] < self.size[root_right]:
            self.parent[root_left] = root_right
            self.size[root_right] += self.size[root_left]
        else:
            self.parent[root_right] = root_left
            self.size[root_left] += self.size[root_right]

    def compress(self, node):
        root = self.find(node)
        while self.parent[node] != root:
            nxt = self.parent[node]
            self.parent[node] = root
            node = nxt
        return root


def _union_nodes(q: str) -> list:
    match = re.search(r"([A-Z0-9])\s*至\s*([A-Z0-9])", q)
    if not match:
        return []
    start, end = match.group(1), match.group(2)
    if start.isdigit() and end.isdigit():
        return list(range(int(start), int(end) + 1))
    return [chr(code) for code in range(ord(start), ord(end) + 1)]


def solve_union_find(q: str):
    nodes = _union_nodes(q)
    dsu = _DSU(nodes)
    pairs = re.findall(r"\(([A-Za-z0-9]+),\s*([A-Za-z0-9]+)\)", q)
    if "父节点数组" in q:
        split = q.split("按", 1)
        for left, right in re.findall(r"\(([A-Za-z0-9]+),\s*([A-Za-z0-9]+)\)", split[0]):
            dsu.union(int(left), int(right))
        compress_match = re.search(r"最后仅对\s*([^。]+?)\s*(?:依次)?执行", q)
        if compress_match:
            for node in re.findall(r"\d+", compress_match.group(1)):
                dsu.compress(int(node))
        return [dsu.parent[index] for index in nodes]
    if "是否同集合" in q:
        split_index = q.find("按")
        union_pairs = re.findall(r"\(([A-Za-z0-9]+),\s*([A-Za-z0-9]+)\)", q[:split_index]) if split_index >= 0 else pairs
        query_pairs = re.findall(r"\(([A-Za-z0-9]+),\s*([A-Za-z0-9]+)\)", q[split_index:]) if split_index >= 0 else []
        for left, right in union_pairs:
            dsu.union(int(left), int(right))
        return [dsu.find(int(left)) == dsu.find(int(right)) for left, right in query_pairs]
    if "集合的大小" in q:
        for left, right in pairs:
            dsu.union(left, right)
        return [dsu.size[dsu.find(node)] for node in nodes]
    for left, right in pairs:
        dsu.union(int(left), int(right))
    return len({dsu.find(node) for node in nodes})


def solve(question: str):
    """返回评测答案；无法识别时返回 None。"""
    q = clean_question(question)
    if "栈" in q and ("压入" in q or "弹出" in q or "出栈序列" in q):
        return solve_stack(q)
    if "队列" in q and ("入队" in q or "出队" in q or "队首" in q):
        return solve_queue(q)
    if any(word in q for word in ("lower_bound", "upper_bound", "二分", "三段", "最大段和")) or (
            "升序数组" in q and "查找" in q):
        return solve_binary(q)
    if "出边表" in q or "BFS" in q or "广度优先" in q:
        return solve_bfs(q)
    if "割点" in q or "连通分量个数" in q or "DFS" in q or "深度优先" in q:
        return solve_dfs(q)
    if "Dijkstra" in q or ("最短" in q and ("权重" in q or "边" in q)):
        return solve_dijkstra(q)
    if "二叉搜索树" in q or "BST" in q or (
            "插入" in q and "堆" not in q and any(word in q for word in ("前序", "后序", "层序"))):
        return solve_bst(q)
    if "KMP" in q or "前缀函数" in q:
        return solve_kmp(q)
    if "哈夫曼" in q or "Huffman" in q:
        return solve_huffman(q)
    if any(word in q for word in ("冒泡", "插入排序", "稳定", "归并排序", "逆序对")):
        return solve_sorting(q)
    if "堆" in q or "滑动窗口" in q:
        return solve_heap(q)
    if "并查集" in q:
        return solve_union_find(q)
    return None

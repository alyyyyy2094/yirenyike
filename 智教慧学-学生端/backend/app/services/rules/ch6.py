"""第6章 图：6.1～6.6 小节与 Prim/Floyd/关键路径方法规则。"""
from __future__ import annotations

import math
import random
from app.services.learning_verification_rules import VerificationInstance
from app.services.rules.common import _distinct, _index, _make, _seq


def _random_graph(rng: random.Random, size: int, extra: int = 2) -> list[tuple[int, int]]:
    edges = []
    for node in range(2, size + 1):
        edges.append((rng.randint(1, node - 1), node))
    candidates = [(a, b) for a in range(1, size + 1) for b in range(a + 1, size + 1)
                  if (a, b) not in edges]
    rng.shuffle(candidates)
    edges.extend(candidates[:extra])
    return sorted(set(edges))


def _section_6_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.1:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, rng.randint(1, 3))
    ask = _index(seed, 3)
    vertex = None
    if ask == 0:
        correct = 2 * len(edges)
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。所有顶点度数之和是（ ）。"
        why = "握手定理：度数之和等于边数的 2 倍。"
        distractors = _distinct(correct, [len(edges), 2 * len(edges) + 2, size], 3)
    elif ask == 1:
        vertex = rng.randint(1, size)
        degree = sum(1 for a, b in edges if a == vertex or b == vertex)
        correct = degree
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。顶点 {vertex} 的度是（ ）。"
        why = f"与顶点 {vertex} 相连的边有 {degree} 条。"
        distractors = _distinct(correct, [degree - 1, degree + 1, size - 1], 3)
    else:
        correct = len(edges)
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。边数是（ ）。"
        why = f"边集共有 {len(edges)} 条边。"
        distractors = _distinct(correct, [size - 1, correct + 1, 2 * correct], 3)
    return _make(
        "section.6.1.v1", "section.6.1", question, correct, distractors,
        why, "无向图度数之和=2E；注意重边和自环的约定。",
        {"size": size, "edges": edges, "ask": ask, "vertex": vertex}, difficulty, seed,
    )


def _section_6_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.2:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, rng.randint(1, 3))
    ask = _index(seed, 3)
    vertex = None
    if ask == 0:
        correct = 2 * len(edges)
        question = f"无向图有 {size} 个顶点、{len(edges)} 条边，采用邻接矩阵存储。矩阵中非零元素个数是（ ）。"
        why = "无向图每条边在邻接矩阵中对称出现两次。"
        distractors = _distinct(correct, [len(edges), size * size, 2 * len(edges) + 2], 3)
    elif ask == 1:
        correct = size * size
        question = f"无向图有 {size} 个顶点，采用邻接矩阵存储。矩阵元素总数是（ ）。"
        why = "邻接矩阵是 n×n 的二维数组。"
        distractors = _distinct(correct, [size * (size - 1), size * size - 1, 2 * len(edges)], 3)
    else:
        vertex = rng.randint(1, size)
        correct = sum(1 for a, b in edges if a == vertex or b == vertex)
        question = f"无向图有顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}。邻接表中顶点 {vertex} 的表结点个数是（ ）。"
        why = f"邻接表每个相邻顶点对应一个表结点，顶点 {vertex} 有 {correct} 个。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size - 1], 3)
    return _make(
        "section.6.2.v1", "section.6.2", question, correct, distractors,
        why, "邻接矩阵空间 O(n^2)，无向图非零元 2E；邻接表表结点数等于度数。",
        {"size": size, "edges": edges, "ask": ask, "vertex": vertex}, difficulty, seed,
    )


def _section_6_3(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.3:{seed}")
    size = rng.randint(5, 7)
    edges = _random_graph(rng, size, rng.randint(1, 2))
    adjacency = {index: [] for index in range(1, size + 1)}
    for a, b in edges:
        adjacency[a].append(b); adjacency[b].append(a)
    for neighbors in adjacency.values():
        neighbors.sort()
    method = rng.choice(["bfs", "dfs"])
    if method == "bfs":
        from collections import deque
        queue = deque([1]); seen = {1}; order = []
        while queue:
            node = queue.popleft(); order.append(node)
            for neighbor in adjacency[node]:
                if neighbor not in seen:
                    seen.add(neighbor); queue.append(neighbor)
        method_text = "广度优先搜索（队列）"
    else:
        stack = [1]; seen = set(); order = []
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node); order.append(node)
            for neighbor in reversed(adjacency[node]):
                if neighbor not in seen:
                    stack.append(neighbor)
        method_text = "深度优先搜索（栈，邻接点升序）"
    correct = " ".join(str(node) for node in order)
    distractors = _distinct(correct, [
        _seq(list(reversed(order))),
        _seq(sorted(order)),
        _seq([order[0]] + sorted(order[1:])),
        _seq(order[1:] + order[:1]),
        _seq(order[-1:] + order[:-1]),
    ], 3)
    question = (
        f"无向图顶点 1～{size}，边为 {{{', '.join(f'{a}-{b}' for a, b in edges)}}}，"
        f"邻接点按编号升序访问。从顶点 1 出发做{method_text}，遍历序列是（ ）。"
    )
    return _make(
        "section.6.3.v1", "section.6.3", question, correct, distractors,
        f"按{method_text}模拟，得到 {correct}。",
        "BFS 用队列逐层访问；DFS 用栈/递归优先深入。",
        {"size": size, "edges": edges, "method": method, "order": order}, difficulty, seed,
    )


def _section_6_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.4:{seed}")
    size = rng.randint(5, 6)
    edges = []
    used_weights = set()
    for node in range(2, size + 1):
        parent = rng.randint(1, node - 1)
        weight = rng.choice([value for value in range(1, 30) if value not in used_weights])
        used_weights.add(weight)
        edges.append((parent, node, weight))
    for _ in range(rng.randint(2, 4)):
        a, b = rng.sample(range(1, size + 1), 2)
        if a > b:
            a, b = b, a
        if any((x, y) == (a, b) for x, y, _ in edges):
            continue
        weight = rng.choice([value for value in range(1, 30) if value not in used_weights])
        used_weights.add(weight)
        edges.append((a, b, weight))
    parent = list(range(size + 1))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    total = 0
    selected = []
    for a, b, weight in sorted(edges, key=lambda item: item[2]):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra; total += weight; selected.append((a, b, weight))
    edge_text = "，".join(f"{a}-{b}({weight})" for a, b, weight in edges)
    ask = "total" if _index(f"6.4.ask:{seed}", 2) == 0 else "first"
    if ask == "first":
        a, b, weight = selected[0]
        correct = f"{a}-{b}({weight})"
        distractors = _distinct(correct, [
            f"{x}-{y}({w})" for x, y, w in edges if (x, y, w) != selected[0]
        ] + [f"总权值 {total}"], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。"
            "按 Kruskal 算法（每次选当前最小且不成回路的边）建最小生成树，第一条被选入的边是（ ）。"
        )
        explanation = f"全局最小的边 {correct} 加入后不会成回路，因此第一条选它。"
    else:
        correct = str(total)
        all_weight = sum(weight for _, _, weight in edges)
        distractors = _distinct(correct, [total - 1, total + 1, all_weight,
                                          min(weight for _, _, weight in edges) * (size - 1)], 3)
        question = f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。最小生成树的权值和是（ ）。"
        explanation = f"按 Kruskal/Prim 选择 {size - 1} 条不构成回路的最小边，总权值为 {correct}。"
    return _make(
        "section.6.4.v1", "section.6.4", question, correct, distractors, explanation,
        "每次选当前最小且不成回路的边，直到选够 n-1 条。",
        {"size": size, "edges": edges, "selected": selected,
         "total": total, "ask": ask}, difficulty, seed,
    )


def _section_6_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.5:{seed}")
    size = rng.randint(5, 6)
    edges = []
    for node in range(2, size + 1):
        parent = rng.randint(1, node - 1)
        edges.append((parent, node, rng.randint(1, 15)))
    for _ in range(rng.randint(2, 4)):
        a, b = rng.sample(range(1, size + 1), 2)
        if a > b:
            a, b = b, a
        if any((x, y) == (a, b) for x, y, _ in edges):
            continue
        edges.append((a, b, rng.randint(1, 15)))
    graph = {index: [] for index in range(1, size + 1)}
    for a, b, weight in edges:
        graph[a].append((b, weight)); graph[b].append((a, weight))
    distance = {index: float("inf") for index in range(1, size + 1)}
    distance[1] = 0
    parent = {1: None}
    visited = set()
    order = []
    while len(visited) < size:
        node = min((index for index in range(1, size + 1) if index not in visited), key=lambda item: distance[item])
        visited.add(node)
        order.append(node)
        for neighbor, weight in graph[node]:
            if distance[node] + weight < distance[neighbor]:
                distance[neighbor] = distance[node] + weight
                parent[neighbor] = node
    target = size
    edge_text = "，".join(f"{a}-{b}({weight})" for a, b, weight in edges)
    path = []
    node = target
    while node is not None:
        path.append(node)
        node = parent.get(node)
    path.reverse()
    ask = "distance" if _index(f"6.5.ask:{seed}", 2) == 0 else "path"
    if ask == "path":
        correct = " → ".join(map(str, path))
        distractors = _distinct(correct, [
            " → ".join(map(str, reversed(path))),
            " → ".join(map(str, order)),
            f"1 → {target}",
            " → ".join(map(str, sorted(path))),
        ], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。"
            f"从顶点 1 到顶点 {target} 的最短路径（按前驱链还原）是（ ）。"
        )
        explanation = f"Dijkstra 记录前驱后，从 {target} 回溯并反转，得到 {correct}。"
    else:
        correct = str(int(distance[target]))
        direct = next((weight for a, b, weight in edges if (a, b) == (1, target) or (b, a) == (1, target)), None)
        distractors = _distinct(correct, [int(distance[target]) - 1, int(distance[target]) + 1,
                                          direct if direct is not None else int(distance[target]) + 2,
                                          sum(w for _, _, w in edges)], 3)
        question = f"无向带权图顶点 1～{size}，边为 {{{edge_text}}}。从顶点 1 到顶点 {target} 的最短路径长度是（ ）。"
        explanation = f"按 Dijkstra 逐步松弛，顶点 {target} 的最短距离为 {correct}。"
    return _make(
        "section.6.5.v1", "section.6.5", question, correct, distractors, explanation,
        "每次选当前距离最小的未访问顶点，松弛其邻边。",
        {"size": size, "edges": edges, "target": target, "distance": distance,
         "parent": parent, "order": order, "path": path, "ask": ask}, difficulty, seed,
    )


def _topological_orders(size: int, edges: list[tuple[int, int]], limit: int = 50) -> list[list[int]]:
    from itertools import permutations
    result = []
    for order in permutations(range(1, size + 1)):
        position = {node: index for index, node in enumerate(order)}
        if all(position[a] < position[b] for a, b in edges):
            result.append(list(order))
            if len(result) >= limit:
                break
    return result


def _section_6_6(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.6:{seed}")
    size = rng.randint(5, 6)
    base = list(range(1, size + 1))
    rng.shuffle(base)
    edges = []
    for index in range(size - 1):
        edges.append((base[index], base[index + 1]))
    for _ in range(rng.randint(2, 4)):
        i, j = sorted(rng.sample(range(size), 2))
        edge = (base[i], base[j])
        if edge not in edges:
            edges.append(edge)
    valid = _topological_orders(size, edges)
    correct_order = valid[0] if valid else base
    correct = " ".join(map(str, correct_order))

    def _valid_topological(candidate: list[int]) -> bool:
        position = {node: index for index, node in enumerate(candidate)}
        return all(position[a] < position[b] for a, b in edges)

    invalid: list[str] = []
    for _ in range(500):
        candidate = list(correct_order)
        rng.shuffle(candidate)
        text = " ".join(map(str, candidate))
        if text != correct and text not in invalid and not _valid_topological(candidate):
            invalid.append(text)
        if len(invalid) >= 3:
            break
    ask = "order" if _index(f"6.6.ask:{seed}", 2) == 0 else "ends"
    if ask == "ends":
        correct = f"首 {correct_order[0]}，尾 {correct_order[-1]}"
        distractors = _distinct(correct, [
            f"首 {correct_order[-1]}，尾 {correct_order[0]}",
            f"首 {correct_order[0]}，尾 {correct_order[0]}",
            f"首 {correct_order[-1]}，尾 {correct_order[-1]}",
        ] + [f"首 {order[0]}，尾 {order[-1]}" for order in valid[1:3]], 3)
        question = (
            f"有向无环图顶点 1～{size}，边为 {{{', '.join(f'{a}->{b}' for a, b in edges)}}}。"
            "按入度为 0 逐步删除顶点的拓扑排序中，序列的首、尾顶点分别是（ ）。"
        )
        explanation = f"按入度为 0 逐步删除顶点，可得到 {correct}。"
    else:
        distractors = _distinct(correct, invalid, 3)
        question = f"有向无环图顶点 1～{size}，边为 {{{', '.join(f'{a}->{b}' for a, b in edges)}}}。以下哪个是合法拓扑序列？"
        explanation = f"按入度为 0 逐步删除顶点，可得到 {correct}。"
    return _make(
        "section.6.6.v1", "section.6.6", question, correct, distractors, explanation,
        "拓扑序列中每条有向边都从序列前面指向后面。",
        {"size": size, "edges": edges, "order": correct_order, "ask": ask}, difficulty, seed,
    )


def _critical_path_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"6.6.critical:{seed}")
    size = rng.randint(5, 6)
    edges: list[tuple[int, int, int]] = [
        (node, node + 1, rng.randint(2, 9)) for node in range(1, size)
    ]
    for _ in range(rng.randint(1, 3)):
        left, right = sorted(rng.sample(range(1, size + 1), 2))
        if right - left >= 2 and all((a, b) != (left, right) for a, b, _ in edges):
            edges.append((left, right, rng.randint(2, 9)))
    outgoing: dict[int, list[tuple[int, int]]] = {node: [] for node in range(1, size + 1)}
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
    ask = "length" if _index(seed, 2) == 0 else "latest"
    target = None
    if ask == "length":
        correct = project
        question = (
            f"AOE 网有事件 1～{size}，边表示活动、权表示持续时间："
            f"{', '.join(f'{a}->{b}({w})' for a, b, w in edges)}。"
            "按源点最早发生时间为 0、汇点最迟发生时间等于工程总工期计算，"
            "关键路径长度（工程最短完成时间）是（ ）。"
        )
        why = f"按拓扑顺序求最早发生时间，汇点最大值为 {project}。"
        distractors = _distinct(correct, [correct - 1, correct + 1, sum(w for _, _, w in edges)], 3)
    else:
        target = rng.randint(2, size - 1)
        correct = latest[target]
        question = (
            f"AOE 网有事件 1～{size}，边表示活动、权表示持续时间："
            f"{', '.join(f'{a}->{b}({w})' for a, b, w in edges)}。"
            "已知工程总工期为关键路径长度，事件 "
            f"{target} 的最迟发生时间是（ ）。"
        )
        why = f"工程总工期为 {project}，逆拓扑求最迟发生时间得到 vl({target})={latest[target]}。"
        distractors = _distinct(correct, [earliest[target], project, project - 1, correct + 1], 3)
    return _make(
        "section.6.6.critical_path.v1", "section.6.6", question, correct, distractors,
        why, "最早发生时间正向取最大，最迟发生时间逆向取最小；关键活动满足 e(i)=l(i)。",
        {"method": "critical_path", "size": size, "edges": edges, "ask": ask,
         "earliest": earliest, "latest": latest, "project": project, "critical": critical,
         "target": target},
        difficulty, seed,
    )


def _prim_instance(seed: str, difficulty: int) -> VerificationInstance:
    """Prim：从顶点 1 出发，按最小边依次扩张，答案包含选边顺序和总权值。"""
    rng = random.Random(f"prim:{seed}")
    size = rng.randint(5, 6)
    used_weights: set[int] = set()
    edges: list[tuple[int, int, int]] = []

    def new_weight():
        value = rng.choice([item for item in range(1, 40) if item not in used_weights])
        used_weights.add(value)
        return value

    for node in range(2, size + 1):
        edges.append((rng.randint(1, node - 1), node, new_weight()))
    for _ in range(rng.randint(2, 4)):
        a, b = rng.sample(range(1, size + 1), 2)
        if a > b:
            a, b = b, a
        if any((x, y) == (a, b) for x, y, _ in edges):
            continue
        edges.append((a, b, new_weight()))
    graph = {index: [] for index in range(1, size + 1)}
    for a, b, weight in edges:
        graph[a].append((b, weight))
        graph[b].append((a, weight))
    visited = {1}
    selected: list[tuple[int, int, int]] = []
    while len(visited) < size:
        candidates = [(weight, a, b) for a in visited for b, weight in graph[a] if b not in visited]
        weight, a, b = min(candidates)
        visited.add(b)
        selected.append((a, b, weight))
    total = sum(weight for _, _, weight in selected)

    def edge_text(rows):
        return "，".join(f"{a}-{b}({weight})" for a, b, weight in rows)

    mode = "edges_total" if _index(f"prim.mode:{seed}", 2) == 0 else "prefix_total"
    if mode == "prefix_total":
        steps = rng.randint(1, len(selected))
        prefix = selected[:steps]
        prefix_total = sum(weight for _, _, weight in prefix)
        correct = prefix_total
        distractors = _distinct(correct, [
            total, prefix_total - 1, prefix_total + 1,
            sum(weight for _, _, weight in selected[:max(1, steps - 1)]),
        ], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text(edges)}}}。从顶点 1 出发，"
            "按 Prim 算法（每次选连接已选集合与未选集合的最小边；权重互不相同）"
            f"完成前 {steps} 条选边后，累计权值和是（ ）。"
        )
        explanation = (
            f"从顶点 1 开始，每轮加入连接已选集合的最小边；前 {steps} 条为 "
            f"{edge_text(prefix)}，累计权值 {prefix_total}。"
        )
    else:
        correct = f"{edge_text(selected)}；总权值 {total}"
        parent = list(range(size + 1))

        def find(value):
            while parent[value] != value:
                parent[value] = parent[parent[value]]
                value = parent[value]
            return value

        kruskal = []
        for a, b, weight in sorted(edges, key=lambda item: (item[2], item[0], item[1])):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra
                kruskal.append((a, b, weight))
        distractors = _distinct(correct, [
            f"{edge_text(kruskal)}；总权值 {total}",
            f"总权值 {total}",
            f"{edge_text(list(reversed(selected)))}；总权值 {total}",
        ], 3)
        question = (
            f"无向带权图顶点 1～{size}，边为 {{{edge_text(edges)}}}。从顶点 1 出发，"
            "按 Prim 算法（每次选连接已选集合与未选集合的最小边；权重互不相同）"
            "依次选入的边及总权值是（ ）。"
        )
        explanation = (
            f"从顶点 1 开始，每轮加入连接已选集合的最小边，选入 {edge_text(selected)}，总权值 {total}。"
        )
    return _make(
        "section.6.4.prim.v1", "section.6.4", question, correct, distractors, explanation,
        "维护已选顶点集合；每轮在跨集合的边中选权值最小的一条，直到加入 n-1 条边。",
        {"method": "prim", "start": 1, "edges": edges, "selected": selected, "total": total,
         "mode": mode, **({"steps": steps, "prefix_total": prefix_total} if mode == "prefix_total" else {})},
        difficulty, seed,
    )


def _floyd_matrix_instance(seed: str, difficulty: int) -> VerificationInstance:
    """同一轮旧矩阵分别考完整两轮矩阵，或指定轮次的一个更新格。"""
    rng = random.Random(f"floyd:{seed}")
    ab, ac, cb = rng.randint(12, 22), rng.randint(1, 5), rng.randint(1, 5)
    ba = rng.randint(1, 5)
    bc = rng.choice([math.inf, rng.randint(ba + ac + 1, ba + ac + 9)])
    ca = rng.choice([math.inf, rng.randint(1, 10)])
    initial = [[0, ab, ac], [ba, 0, bc], [ca, cb, 0]]
    distances = initial
    rounds = []
    for k in range(3):
        distances = [[min(distances[i][j], distances[i][k] + distances[k][j])
                      for j in range(3)] for i in range(3)]
        rounds.append(distances)

    def cell(value):
        return "∞" if value == math.inf else str(value)

    def matrix(rows):
        return " / ".join(" ".join(cell(value) for value in row) for row in rows)

    def plain(rows):
        return [[None if value == math.inf else value for value in row] for row in rows]

    start = matrix(initial)
    mode = "first_final" if _index(f"floyd.mode:{seed}", 2) == 0 else "cell"
    if mode == "cell":
        round_index = rng.randrange(3)
        row, column = rng.randrange(3), rng.randrange(3)
        middle = "ABC"[round_index]
        correct = cell(rounds[round_index][row][column])
        others = [cell(rounds[round_index][r][c]) for r in range(3) for c in range(3)
                  if (r, c) != (row, column)]
        distractors = _distinct(correct, [
            cell(initial[row][column]), cell(rounds[-1][row][column]), *others,
        ], 3)
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 为中间点执行 Floyd："
            f"本题只核对 {middle} 这一轮；A 这一轮及全部三轮后的完整矩阵仍按同一规则复算。"
            f"仅完成 {middle} 这一轮后，D[{row}][{column}] 是多少？"
        )
        explanation = (
            f"经 {middle} 松弛后，D[{row}][{column}] 更新为 {correct}。"
            "Floyd 每轮只基于上一轮矩阵，不读取本轮已更新的其他格。"
        )
    else:
        first, final = matrix(rounds[0]), matrix(rounds[-1])
        correct = f"{first}；{final}"
        distractors = [f"{start}；{final}", f"{first}；{first}", f"{final}；{final}"]
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 为中间点执行 Floyd："
            "仅完成 A 这一轮后及全部三轮结束后的距离矩阵，分别是什么？"
        )
        explanation = (
            f"每轮比较旧距离与经本轮中间点的两段距离之和。经 A 后为 {first}；"
            f"继续经 B、C 后为 {final}。"
        )
    return _make(
        "section.6.5.floyd.v1", "section.6.5", question, correct, distractors, explanation,
        "整轮都使用上轮矩阵，逐格比较 D[i,j] 和 D[i,k]+D[k,j]，无穷大表示当前不可达。",
        {"initial": start, "intermediates": ["A", "B", "C"], "method": "floyd",
         "mode": mode, "rounds": [plain(rows) for rows in rounds],
         **({"round": round_index, "row": row, "column": column} if mode == "cell" else {})},
        difficulty, seed,
    )


def _floyd_each_instance(seed: str, difficulty: int) -> VerificationInstance:
    """Floyd 逐轮：一次核验 A、B、C 三个中间点各自完成后的矩阵。"""
    rng = random.Random(f"floyd-each:{seed}")
    size = 3
    initial = [[0 if row == column else math.inf for column in range(size)]
               for row in range(size)]
    for row in range(size - 1):
        initial[row][row + 1] = rng.randint(1, 9)
    for _ in range(rng.randint(1, 3)):
        row, column = rng.sample(range(size), 2)
        initial[row][column] = rng.randint(1, 9)

    def matrix(rows):
        return " / ".join(" ".join("∞" if value == math.inf else str(value)
                                   for value in row) for row in rows)

    distances = [row[:] for row in initial]
    rounds = []
    for middle in range(size):
        distances = [[min(distances[row][column],
                          distances[row][middle] + distances[middle][column])
                      for column in range(size)] for row in range(size)]
        rounds.append([row[:] for row in distances])
    start = matrix(initial)
    mode = "all_rounds" if _index(f"floyd-each.mode:{seed}", 2) == 0 else "single_round"
    if mode == "single_round":
        round_index = rng.randrange(3)
        middle = "ABC"[round_index]
        correct = matrix(rounds[round_index])
        distractors = _distinct(correct, [
            start, matrix(rounds[-1]),
            *(matrix(rows) for index, rows in enumerate(rounds) if index != round_index),
        ], 3)
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 依次作为中间点执行 Floyd："
            f"仅完成 {middle} 这一轮后的距离矩阵是什么？"
        )
        explanation = (
            f"每一轮都基于上一轮矩阵，逐格比较 D[i,j] 与 D[i,k]+D[k,j]；"
            f"经 {middle} 后得到 {correct}。"
        )
    else:
        correct = "；".join(matrix(rows) for rows in rounds)
        distractors = [
            f"{matrix(rounds[0])}；{matrix(rounds[-1])}",
            f"{start}；{start}；{start}",
            f"{matrix(rounds[-1])}；{matrix(rounds[-1])}；{matrix(rounds[-1])}",
        ]
        question = (
            "有向带权图按 A、B、C 排列，初始距离矩阵各行为 "
            f"{start}（/ 分行，∞ 表示无直接边）。按 A、B、C 依次作为中间点执行 Floyd，"
            "逐轮松弛后的三个矩阵分别是什么？"
        )
        explanation = "每一轮都基于上一轮矩阵，逐格比较 D[i,j] 与 D[i,k]+D[k,j]；三个矩阵按 A、B、C 顺序给出。"
    return _make(
        "section.6.5.floyd_each.v1", "section.6.5", question, correct, distractors, explanation,
        "不要在原矩阵上连续覆盖；每轮保存一份新矩阵，再用它进入下一轮。",
        {"method": "floyd_each", "initial": start, "mode": mode,
         "rounds": [[[None if value == math.inf else value for value in row] for row in matrix_rows]
                    for matrix_rows in rounds],
         **({"round": round_index} if mode == "single_round" else {})},
        difficulty, seed,
    )

"""图算法：BFS/DFS、最短路径、最小生成树、拓扑排序与关键路径。"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from itertools import permutations


def bfs_trace(edges: list[tuple], start, *, late_marking: bool = False,
              neighbor_order: dict | None = None,
              events: list[dict] | None = None) -> tuple[list, list[dict]]:
    """广度优先遍历；结点可为字符串或整数，邻点默认按自然顺序访问。"""
    neighbors: dict = {start: set()}
    for a, b in edges:
        neighbors.setdefault(a, set()).add(b)
        neighbors.setdefault(b, set()).add(a)
    ordering = neighbor_order or {}
    if any(vertex not in neighbors or len(values) != len(neighbors[vertex]) or set(values) != neighbors[vertex]
           for vertex, values in ordering.items()):
        raise ValueError("逐点邻接顺序必须列出该顶点的所有邻点，且不得重复。")
    queue, discovered, order = deque([start]), set() if late_marking else {start}, []

    def record(action, vertex):
        if events is not None:
            events.append({"step": len(events) + 1, "action": action, "vertex": vertex, "queue": list(queue)})

    record("enqueue", start)
    initial = "先不标记，等出队再标记。" if late_marking else "并标记为已发现。"
    steps = [{"text": f"把起点 {start} 入队，{initial}", "queue": [start], "order": []}]
    while queue:
        vertex = queue.popleft()
        record("dequeue", vertex)
        if late_marking and vertex in discovered:
            steps.append({"text": f"重复的 {vertex} 出队，已访问过，跳过。", "queue": list(queue), "order": list(order)})
            continue
        order.append(vertex)
        if late_marking:
            discovered.add(vertex)
        added = [item for item in ordering.get(vertex, sorted(neighbors[vertex])) if item not in discovered]
        if not late_marking:
            discovered.update(added)
        for item in added:
            queue.append(item)
            record("enqueue", item)
        if added:
            timing = "入队，暂不标记。" if late_marking else "入队，并立即标记。"
            sequence = "按题面顺序" if vertex in ordering else "按字母顺序"
            action = f"把未标记的邻点 {'、'.join(map(str, added))} {sequence}{timing}"
        else:
            action = "没有新的邻点可以入队。"
        visit = "访问并标记" if late_marking else "访问"
        steps.append({"text": f"{vertex} 出队并{visit}。{action}", "active": vertex,
                      "queue": list(queue), "order": list(order)})
    if remaining := sorted(neighbors.keys() - discovered):
        steps.append({"text": f"队列已空；{'、'.join(map(str, remaining))} 无法从 {start} 到达。",
                      "queue": [], "order": list(order)})
    return order, steps


def _sort_edges(edges):
    return sorted({tuple(sorted((a, b))) for a, b in edges})


def _graph(nodes, edges, *, directed: bool, weighted: bool = False) -> dict:
    rows = []
    for edge in edges:
        if weighted:
            source, target, weight = edge
            rows.append({"source": source, "target": target, "weight": weight})
        else:
            source, target = edge
            rows.append({"source": source, "target": target})
    return {
        "nodes": sorted(nodes),
        "edges": rows,
        "directed": directed,
    }


def _vertices(edges) -> set:
    return {value for edge in edges for value in edge[:2]}


def dfs_trace(edges: list[tuple], start, *, directed: bool = False) -> dict:
    normalized = list(edges) if directed else _sort_edges(edges)
    nodes = _vertices(normalized) | {start}
    adjacency: dict = defaultdict(list)
    for source, target in normalized:
        adjacency[source].append(target)
        if not directed:
            adjacency[target].append(source)
    for values in adjacency.values():
        values.sort()
    order: list = []
    steps: list[dict] = []
    visited: set = set()

    def visit(vertex, path: list) -> None:
        if vertex in visited:
            return
        visited.add(vertex)
        order.append(vertex)
        steps.append({
            "text": f"访问 {vertex}；当前路径 {' → '.join(map(str, path + [vertex]))}。",
            "active": vertex,
            "order": order.copy(),
            "stack": (path + [vertex]).copy(),
        })
        for neighbor in adjacency.get(vertex, []):
            if neighbor not in visited:
                visit(neighbor, path + [vertex])

    visit(start, [])
    return {
        "description": f"DFS；{'有向' if directed else '无向'}图；起点 {start}。",
        "graph": _graph(nodes, [edge for edge in normalized], directed=directed),
        "order": order,
        "steps": steps,
    }


def prim_trace(weighted_edges: list[tuple], start) -> dict:
    nodes = _vertices(weighted_edges) | {start}
    adjacency: dict = defaultdict(list)
    for source, target, weight in weighted_edges:
        adjacency[source].append((target, weight))
        adjacency[target].append((source, weight))
    for values in adjacency.values():
        values.sort()
    in_tree = {start}
    selected: list[tuple] = []
    steps: list[dict] = []
    total = 0
    while len(in_tree) < len(nodes):
        candidates = [
            (weight, source, target)
            for source in sorted(in_tree)
            for target, weight in adjacency.get(source, [])
            if target not in in_tree
        ]
        if not candidates:
            raise ValueError("图不连通，无法生成最小生成树。")
        weight, source, target = min(candidates)
        total += weight
        in_tree.add(target)
        selected.append((source, target, weight))
        steps.append({
            "text": f"选择边 {source}–{target}（权 {weight}），加入顶点 {target}；当前总权值 {total}。",
            "active": target,
            "selected_edges": [[a, b] for a, b, _ in selected],
            "total": total,
        })
    return {
        "description": f"Prim；无向带权图；起点 {start}。",
        "graph": _graph(nodes, weighted_edges, directed=False, weighted=True),
        "selected_edges": [[a, b, weight] for a, b, weight in selected],
        "total": total,
        "steps": steps,
    }


def kruskal_edges(size_or_nodes, edges: list[tuple[int, int, int]]) -> tuple[list[tuple[int, int, int]], int]:
    """按权值从小到大选不成回路的边；返回选边与总权值。"""
    if isinstance(size_or_nodes, int):
        parent = list(range(size_or_nodes + 1))
    else:
        nodes = list(size_or_nodes)
        parent = {node: node for node in nodes}
    selected: list[tuple[int, int, int]] = []
    total = 0

    def find(value):
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    for a, b, weight in sorted(edges, key=lambda item: (item[2], item[0], item[1])):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
            total += weight
            selected.append((a, b, weight))
    return selected, total


def kruskal_trace(weighted_edges: list[tuple]) -> dict:
    """Kruskal 演算：按 (权值, 端点) 排序检查边，不成环选入，逐边给出帧。"""
    edges = sorted(
        ((str(a), str(b), int(weight)) for a, b, weight in weighted_edges),
        key=lambda item: (item[2], item[0], item[1]),
    )
    if not edges:
        raise ValueError("Kruskal 需要至少一条带权边。")
    vertices = sorted({vertex for edge in edges for vertex in edge[:2]})
    if any(a == b for a, b, _ in edges):
        raise ValueError("带权边的两端不能是同一个顶点。")
    parent = {vertex: vertex for vertex in vertices}

    def find(value: str) -> str:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    selected: list[list] = []
    rejected: list[list] = []
    total = 0
    steps = []
    for source, target, weight in edges:
        left, right = find(source), find(target)
        if left != right:
            parent[right] = left
            selected.append([source, target, weight])
            total += weight
            action = "select"
            text = (f"检查 {source}-{target}({weight})：两端不在同一连通分量，"
                    f"选入生成树，累计权值 {total}。")
        else:
            rejected.append([source, target, weight])
            action = "reject"
            text = f"检查 {source}-{target}({weight})：两端已连通，选入会成环，跳过。"
        steps.append({
            "edge": [source, target, weight], "action": action,
            "selected_edges": [list(edge) for edge in selected],
            "rejected_edges": [list(edge) for edge in rejected],
            "total_weight": total, "text": text,
        })
    connected = len(selected) == len(vertices) - 1
    summary = (
        f"最小生成树共 {len(vertices) - 1} 条边，总权值 {total}。"
        if connected else f"图不连通：选出 {len(selected)} 条边，形成最小生成森林，总权值 {total}。"
    )
    return {
        "vertices": vertices, "edges": edges, "selected": selected, "rejected": rejected,
        "total": total, "connected": connected, "summary": summary, "steps": steps,
    }


def topological_trace(edges: list[tuple]) -> dict:
    nodes = _vertices(edges)
    adjacency: dict = defaultdict(list)
    indegree = {node: 0 for node in nodes}
    for source, target in edges:
        adjacency[source].append(target)
        indegree[target] = indegree.get(target, 0) + 1
    for values in adjacency.values():
        values.sort()
    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    order: list = []
    steps: list[dict] = []
    while ready:
        vertex = ready.pop(0)
        order.append(vertex)
        steps.append({
            "text": f"取出入度为 0 的 {vertex}，加入拓扑序列。",
            "active": vertex,
            "order": order.copy(),
        })
        for neighbor in adjacency.get(vertex, []):
            indegree[neighbor] -= 1
            if indegree[neighbor] == 0:
                ready.append(neighbor)
                ready.sort()
    if len(order) != len(nodes):
        raise ValueError("图中存在环，无法完成拓扑排序。")
    return {
        "description": "拓扑排序；有向无环图。",
        "graph": _graph(nodes, edges, directed=True),
        "order": order,
        "steps": steps,
    }


def topological_orders(size: int, edges: list[tuple[int, int]], limit: int = 50) -> list[list[int]]:
    """暴力枚举合法拓扑序列，供规则生成不合法干扰项。"""
    result = []
    for order in permutations(range(1, size + 1)):
        position = {node: index for index, node in enumerate(order)}
        if all(position[a] < position[b] for a, b in edges):
            result.append(list(order))
            if len(result) >= limit:
                break
    return result


def critical_path_metrics(size: int, edges: list[tuple[int, int, int]]) -> dict:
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
    return {"earliest": earliest, "latest": latest, "project": project, "critical": critical}


def critical_path_trace(weighted_edges: list[tuple]) -> dict:
    nodes = _vertices(weighted_edges)
    adjacency: dict = defaultdict(list)
    indegree = {node: 0 for node in nodes}
    for source, target, weight in weighted_edges:
        adjacency[source].append((target, weight))
        indegree[target] = indegree.get(target, 0) + 1
    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    order: list = []
    earliest = {node: 0 for node in nodes}
    while ready:
        vertex = ready.pop(0)
        order.append(vertex)
        for neighbor, weight in adjacency.get(vertex, []):
            earliest[neighbor] = max(earliest[neighbor], earliest[vertex] + weight)
            indegree[neighbor] -= 1
            if indegree[neighbor] == 0:
                ready.append(neighbor)
                ready.sort()
    if len(order) != len(nodes):
        raise ValueError("AOE 网存在环，无法计算关键路径。")
    project = max(earliest.values(), default=0)
    latest = {node: project for node in nodes}
    for vertex in reversed(order):
        for neighbor, weight in adjacency.get(vertex, []):
            latest[vertex] = min(latest[vertex], latest[neighbor] - weight)
    critical_edges = [
        (source, target, weight)
        for source, target, weight in weighted_edges
        if earliest[source] + weight == latest[target]
    ]
    steps = [
        {"text": f"{node}：ve={earliest[node]}，vl={latest[node]}。", "active": node,
         "order": order.copy()}
        for node in order
    ]
    return {
        "description": f"关键路径；有向带权 AOE 网；工程工期 {project}。",
        "graph": _graph(nodes, weighted_edges, directed=True, weighted=True),
        "order": order,
        "earliest": earliest,
        "latest": latest,
        "critical_edges": [[a, b, weight] for a, b, weight in critical_edges],
        "project": project,
        "steps": steps,
    }


def floyd_rounds(nodes: list, edges: list[tuple[int, int, int]], *, directed: bool = True) -> list[dict]:
    """按顶点顺序逐轮松弛，返回每轮的完整距离矩阵（None 表示不可达）。"""
    matrix = [[0 if a == b else math.inf for b in nodes] for a in nodes]
    index = {node: position for position, node in enumerate(nodes)}
    for source, target, weight in edges:
        i, j = index[source], index[target]
        matrix[i][j] = min(matrix[i][j], weight)
        if not directed:
            matrix[j][i] = min(matrix[j][i], weight)
    rounds = []
    for k in range(len(nodes)):
        before = [row[:] for row in matrix]
        for i in range(len(nodes)):
            for j in range(len(nodes)):
                matrix[i][j] = min(before[i][j], before[i][k] + before[k][j])
        rounds.append([[None if math.isinf(value) else value for value in row] for row in matrix])
    return rounds


def _display(value):
    return "∞" if math.isinf(value) else str(int(value))


def _snapshot(dist, prev, selected, changed, label):
    return dict(label=label, selected=selected, changed=changed,
                distances={v: None if math.isinf(d) else int(d) for v, d in dist.items()},
                predecessors=prev.copy())


def solve_graph(nodes, edges, start, method, directed):
    """固定按顶点名打破平局；边重边先取最小权，Floyd 使用逐轮快照。"""
    adjacency = {v: {} for v in nodes}
    for edge in edges:
        a, b, w = edge["source"], edge["target"], edge["weight"]
        adjacency[a][b] = min(adjacency[a].get(b, math.inf), w)
        if not directed:
            adjacency[b][a] = min(adjacency[b].get(a, math.inf), w)
    dist = {v: 0 if v == start else math.inf for v in nodes}
    prev = {v: None for v in nodes}
    steps = [_snapshot(dist, prev, None, [], "初始化：起点为 0，其余为 ∞")]
    if method == "floyd":
        matrix = {a: {b: 0 if a == b else math.inf for b in nodes} for a in nodes}
        paths = {a: {b: b if a == b or b in adjacency[a] else None for b in nodes} for a in nodes}
        for a in nodes:
            for b, w in adjacency[a].items():
                matrix[a][b] = min(matrix[a][b], w)
        steps[0] = dict(_snapshot(matrix[start], prev, None, [], "初始化：对角线为 0，直连边为权值，无边为 ∞"),
                        matrix={a: {b: None if math.isinf(d) else d for b, d in row.items()}
                                for a, row in matrix.items()})
        for k in nodes:
            before = {a: row.copy() for a, row in matrix.items()}
            old_paths = {a: row.copy() for a, row in paths.items()}
            changed = []
            for a in nodes:
                for b in nodes:
                    candidate = before[a][k] + before[k][b]
                    if candidate < before[a][b]:
                        matrix[a][b] = candidate
                        paths[a][b] = old_paths[a][k]
                        changed.append(f"{a}→{b}: min({_display(before[a][b])}, {_display(before[a][k])}+{_display(before[k][b])})={_display(candidate)}")
            steps.append(dict(_snapshot(matrix[start], prev, k, changed, f"第 {len(steps)} 轮：允许经过 {k}"),
                              matrix={a: {b: None if math.isinf(d) else d for b, d in row.items()}
                                      for a, row in matrix.items()}))
        if any(matrix[v][v] < 0 for v in nodes):
            raise ValueError("图中存在负环，不能给出有限的最短路径。")
        dist = matrix[start]
        routes = {}
        for target in nodes:
            route, cursor = [start], start
            while cursor != target and paths[cursor][target] is not None and len(route) <= len(nodes):
                cursor = paths[cursor][target]
                route.append(cursor)
            routes[target] = route if cursor == target else []
        return dist, routes, steps
    if method == "dijkstra" and any(edge["weight"] < 0 for edge in edges):
        raise ValueError("Dijkstra 要求非负边权；这张图有负权边，请改用 Floyd 并检查负环。")
    if method == "bfs" and any(edge["weight"] != 1 for edge in edges):
        raise ValueError("BFS 只保证无权图（每条边按 1 计）的最短路；这张带权图请用 Dijkstra 或 Floyd。")
    visited, queue = set(), deque([start])
    discovered = {start}
    alternatives: dict[str, set[str]] = {}
    while True:
        if method == "bfs":
            if not queue:
                break
            u = queue.popleft()
        else:
            available = [v for v in nodes if v not in visited and not math.isinf(dist[v])]
            if not available:
                break
            u = min(available, key=lambda v: (dist[v], v))
        visited.add(u)
        changed = []
        for v, w in sorted(adjacency[u].items()):
            if v not in visited and dist[u] + w < dist[v]:
                before = dist[v]
                dist[v], prev[v] = dist[u] + w, u
                changed.append(f"{v}: min({_display(before)}, {dist[u]}+{w})={dist[v]}，前驱改为 {u}")
                if method == "bfs" and v not in discovered:
                    discovered.add(v)
                    queue.append(v)
        step = _snapshot(dist, prev, u, changed, f"第 {len(steps)} 轮：{'出队' if method == 'bfs' else '确定'} {u}")
        if method == "bfs":
            step["queue"] = list(queue)
        steps.append(step)
    routes = {}
    for target in nodes:
        path, cursor = [], target
        while cursor is not None:
            path.append(cursor)
            cursor = prev[cursor]
        routes[target] = list(reversed(path)) if not math.isinf(dist[target]) else []
    if method == "dijkstra":
        for target in nodes:
            if math.isinf(dist[target]):
                continue
            for source, edges_from_source in adjacency.items():
                if source == prev[target] or math.isinf(dist[source]):
                    continue
                weight = edges_from_source.get(target)
                if weight is not None and dist[source] + weight == dist[target]:
                    alternatives.setdefault(target, set()).add(source)
    if alternatives:
        steps[-1]["alternatives"] = {
            target: sorted(vertices) for target, vertices in alternatives.items()
        }
    return dist, routes, steps


def shortest_path_trace(
    edges: list[tuple], start, *, target=None,
    method: str = "dijkstra", directed: bool = True,
) -> dict:
    """复用最短路径服务，返回逐步快照和起终点路径。"""
    nodes = sorted({vertex for source, target_vertex, _ in edges for vertex in (source, target_vertex)} | {start})
    if target is not None and target not in nodes:
        raise ValueError("终点不在边表中。")
    payload = [
        {"source": source, "target": target_vertex, "weight": weight}
        for source, target_vertex, weight in edges
    ]
    distances, routes, steps = solve_graph(nodes, payload, start, method, directed)
    selected = target if target is not None else max(
        (vertex for vertex in nodes if routes.get(vertex)),
        key=lambda vertex: (distances[vertex], vertex),
        default=None,
    )
    ties: dict[str, list[dict]] = {}
    predecessors = steps[-1].get("predecessors") or {}
    for vertex, sources in (steps[-1].get("alternatives") or {}).items():
        if math.isinf(distances[vertex]):
            continue
        primary = routes.get(vertex) or []
        if primary:
            ties.setdefault(vertex, []).append({
                "via": predecessors.get(vertex),
                "route": primary,
                "distance": int(distances[vertex]),
                "primary": True,
            })
        for source in sources:
            route = [*routes.get(source, []), vertex]
            if len(route) < 2 or route[-2] != source:
                continue
            ties.setdefault(vertex, []).append({
                "via": source,
                "route": route,
                "distance": int(distances[vertex]),
            })
    return {
        "method": method,
        "directed": directed,
        "nodes": nodes,
        "distances": {vertex: (None if distances[vertex] == float("inf") else int(distances[vertex])) for vertex in nodes},
        "routes": routes,
        "target": selected,
        "distance": None if selected is None else (
            None if distances[selected] == float("inf") else int(distances[selected])
        ),
        "ties": ties,
        "steps": steps,
    }

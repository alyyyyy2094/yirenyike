"""公开算例的最短路径演算；解析条件、复算过程与画图数据使用同一份图。"""
import math
import re
import unicodedata
from collections import deque


_SUBJECT = re.compile(r"最短(?:路径|路)|\b(?:Dijkstra|Floyd)\b", re.I)
_EDGE = re.compile(r"([A-Z])\s*(->|→|-)\s*([A-Z])(?:\s*[:=]\s*(-?\d{1,4}))?", re.I)
_LABEL = re.compile(r"(?:^|[\n;；])\s*(?:边|边表)\s*[:：]\s*([^\n;；]+)")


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
    return dist, routes, steps


def answer_shortest_path(message):
    text = unicodedata.normalize("NFKC", message).strip()
    if not _SUBJECT.search(text):
        return None
    edge_line = _LABEL.search(text)
    # 纯概念问题交回小节讲解；具体图题缺条件时明确追问，避免套用 BFS 示例。
    if not edge_line and not re.search(r"[A-Z]\s*(?:->|→|-)[A-Z]|(?:画|核对).*最短|最短.*(?:画|核对)", text, re.I):
        return None
    base = dict(algorithm="shortest_path", status="clarify")
    if not edge_line:
        return dict(base, reply="请写出边表（如「边：A-B:4,A-C:1,C-B:2」）、有向/无向、起点及算法；无权图的边可省略权值。", missing="graph")
    parts = re.split(r"\s*[,，、]\s*", edge_line[1].strip())
    matches = [_EDGE.fullmatch(p.strip()) for p in parts]
    if not all(matches) or not 1 <= len(parts) <= 30:
        return dict(base, reply="边表每项写成 A-B:4 或 A->B:4，逗号分隔；无权边可写 A-B。每次最多 30 条边。", missing="edges")
    edges = [dict(source=m[1].upper(), target=m[3].upper(), weight=int(m[4]) if m[4] else 1) for m in matches]
    directed = bool(re.search(r"(?<!无)有向", text))
    undirected = "无向" in text
    arrows = [m[2] != "-" for m in matches]
    if directed and undirected or undirected and any(arrows):
        return dict(base, reply="方向条件冲突：请确认是有向图还是无向图，再统一边表的方向。", missing="direction")
    if not directed and not undirected:
        if all(arrows):
            directed = True
        else:
            return dict(base, reply="这是有向图还是无向图？请把方向写在边表前，不能仅凭 A-B 猜测。", missing="direction")
    nodes = sorted({e[k] for e in edges for k in ("source", "target")})
    if len(nodes) > 12:
        return dict(base, status="unsupported", reply="当前逐轮图演算最多支持 12 个顶点。")
    start_match = re.search(r"(?:起点|源点)\s*[:=为是]?\s*([A-Z])\b", text, re.I)
    if not start_match or start_match[1].upper() not in nodes:
        return dict(base, reply="请给出边表中存在的起点，例如「起点：A」。", missing="start")
    start = start_match[1].upper()
    targets = re.findall(r"(?:终点|目标点)\s*[:=为是]?\s*([A-Z])\b", text, re.I)
    target = targets[-1].upper() if targets else None
    if target and target not in nodes:
        return dict(base, reply="终点不在边表中，请补上相关边或更正终点。", missing="target")
    methods = [name for name in ("dijkstra", "floyd", "bfs") if re.search(rf"\b{name}\b", text, re.I)]
    if len(methods) > 1:
        return dict(base, reply="这次用 Dijkstra、Floyd 还是 BFS？请先指定一个算法，避免混用步骤。", missing="method")
    has_weights = any(m[4] is not None for m in matches)
    if has_weights and not all(m[4] is not None for m in matches):
        return dict(base, reply="带权图中有些边缺少权值，请逐条补齐；不会默认把缺失权值当作 1。", missing="weights")
    if "无权" in text and any(e["weight"] != 1 for e in edges):
        return dict(base, reply="题面同时写了无权图和非 1 边权，请先核对条件。", missing="weights")
    if not has_weights and "无权" not in text:
        return dict(base, reply="这些边是无权边，还是省略了权值？请注明「无权图」或补齐每条边的权值。", missing="weights")
    method = methods[0] if methods else "bfs" if not has_weights else "dijkstra"
    try:
        dist, routes, steps = solve_graph(nodes, edges, start, method, directed)
    except ValueError as error:
        return dict(base, status="unsupported", reply=str(error))
    names = dict(dijkstra="Dijkstra", floyd="Floyd", bfs="BFS")
    intro = {"dijkstra": "每轮取未确定且距离最小的顶点，用 dist[v] = min(dist[v], dist[u] + w(u,v)) 松弛邻边。",
             "floyd": "依顶点名逐轮允许中间点 k，用 D[i,j] = min(D[i,j], D[i,k] + D[k,j]) 更新。表格展示起点行，展开可看全矩阵。",
             "bfs": "起点距离为 0，每次首次发现邻点时令 dist[v] = dist[u]+1 并记录前驱；入队时标记，按顶点名扫描邻点。"}[method]
    reply = f"**{names[method]} 解题过程**\n\n{intro}\n\n方向：{'有向' if directed else '无向'}；起点：{start}。"
    if not methods:
        reply += f"本次按{'无权图选择 BFS' if method == 'bfs' else '非负带权图选择 Dijkstra'}。"
    reply += "\n\n| 轮次 | 本轮顶点 | " + " | ".join(nodes) + " |\n|---|---|" + "---|" * len(nodes) + "\n"
    for index, step in enumerate(steps):
        reply += f"| {index} | {step['selected'] or '初始化'} | " + " | ".join("∞" if step["distances"][v] is None else str(step["distances"][v]) for v in nodes) + " |\n"
    for step in steps[1:]:
        reply += f"\n{step['label']}：" + ("；".join(step["changed"]) or "本轮没有更短距离。") + "\n"
    for v in ([target] if target else nodes):
        reply += f"\n{start} 到 {v}：" + (" → ".join(routes[v]) + f"，长度 {int(dist[v])}。" if routes[v] else "不可达。")
    if re.search(r"核对|第\s*\d+\s*轮", text):
        check = re.search(r"第\s*(\d+)\s*轮[^\n]*", text)
        states = re.findall(r"dist\s*\[([A-Z])\]\s*=\s*(\d+|∞|inf)", check[0], re.I) if check else []
        if check and states and int(check[1]) < len(steps):
            snapshot = steps[int(check[1])]["distances"]
            for vertex, value in states:
                expected = snapshot.get(vertex.upper())
                expected_text = "∞" if expected is None else str(expected)
                correct = vertex.upper() in snapshot and (value.lower() in ("∞", "inf") if expected is None else value == str(expected))
                reply += f"\n核对第 {check[1]} 轮 dist[{vertex.upper()}]={value}：" + ("一致。" if correct else f"不一致，本轮应为 {expected_text}。")
        else:
            reply += "\n\n如需核对自己的结果，请写「核对第2轮：dist[B]=3」，轮次按上表（初始化为第0轮）。"
    return dict(base, status="answered", reply=reply, method=method,
                graph=dict(nodes=nodes, edges=edges, directed=directed, start=start, target=target), trace=steps)

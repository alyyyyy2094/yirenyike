"""公开算例的最短路径演算；解析条件、复算过程与画图数据使用同一份图。"""
import re
import unicodedata

from app.services.learning_algorithms.graph import solve_graph

__all__ = ["solve_graph", "answer_shortest_path"]

_SUBJECT = re.compile(r"最短(?:路径|路)|\b(?:Dijkstra|Floyd)\b", re.I)
_EDGE = re.compile(r"([A-Z])\s*(->|→|-)\s*([A-Z])(?:\s*[:=]\s*(-?\d{1,4}))?", re.I)
_LABEL = re.compile(r"(?:^|[\n;；])\s*(?:边|边表)\s*[:：]\s*([^\n;；]+)")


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

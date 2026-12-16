"""图算例：无权 BFS 最短路、Dijkstra/Floyd、DFS、Prim、拓扑和关键路径。"""
from __future__ import annotations

from app.services.learning_algorithms.graph import (
    critical_path_trace,
    dfs_trace,
    kruskal_trace,
    prim_trace,
    shortest_path_trace,
    topological_trace,
)


def handle(args) -> dict | None:
    if args.algorithm == "kruskal":
        if args.mode != "demonstrate" or args.prediction is not None or args.comparison or args.challenge:
            raise ValueError("Kruskal 目前只支持演示，不支持自测预测。")
        if not args.weighted_edges or any(
            value is not None for value in (
                args.weights, args.edges, args.values, args.start, args.capacity,
                args.operations, args.root, args.children,
            )
        ):
            raise ValueError("Kruskal 需要带权边 weighted_edges。")
        data = kruskal_trace(args.weighted_edges)
        return {
            "algorithm": args.algorithm,
            "description": "Kruskal 最小生成树：按权值从小到大检查每条边，不构成回路就选入。",
            "graph": {
                "nodes": data["vertices"],
                "edges": [{"source": a, "target": b, "weight": w} for a, b, w in data["edges"]],
                "directed": False,
            },
            "selected_edges": [list(edge) for edge in data["selected"]],
            "summary": data["summary"],
            "total": data["total"],
            "connected": data["connected"],
            "steps": data["steps"],
        }
    if args.algorithm == "bfs_shortest":
        if not args.edges or not args.start or not args.target_vertex:
            raise ValueError("BFS 无权最短路需要 edges、start 和 target_vertex。")
        adjacency: dict[str, list[str]] = {}
        for left, right in args.edges:
            adjacency.setdefault(left, []).append(right)
            adjacency.setdefault(right, []).append(left)
        for values in adjacency.values():
            values.sort()
        distances = {args.start: 0}
        queue = [args.start]
        steps = []
        while queue:
            node = queue.pop(0)
            for neighbor in adjacency.get(node, []):
                if neighbor not in distances:
                    distances[neighbor] = distances[node] + 1
                    queue.append(neighbor)
            steps.append({
                "active": node, "queue": list(queue), "distances": dict(distances),
                "text": (f"从队首取出 {node}（距离 {distances[node]}），"
                         f"队列：{'、'.join(queue) or '空'}。"),
            })
        if args.target_vertex not in distances:
            raise ValueError("目标顶点不在连通分量中。")
        return {
            "algorithm": args.algorithm,
            "description": f"用 BFS 求无权图最短路径，起点 {args.start}，目标 {args.target_vertex}。",
            "distance": distances[args.target_vertex],
            "distances": distances,
            "steps": steps,
        }
    if args.algorithm == "shortest_path":
        if args.weighted_edges is None or args.start is None or any(
            value is not None for value in (args.weights, args.edges, args.capacity, args.operations,
                                             args.root, args.children, args.values)
        ):
            raise ValueError("最短路径需要带权边 weighted_edges 和起点 start，可选 target_vertex。")
        data = shortest_path_trace(
            args.weighted_edges, args.start, target=args.target_vertex,
            method=args.path_method, directed=args.directed,
        )
        method_name = {"dijkstra": "Dijkstra", "floyd": "Floyd", "bfs": "BFS"}[args.path_method]
        return {
            "algorithm": args.algorithm,
            "description": (
                f"{method_name}；{'有向' if args.directed else '无向'}图；起点 {args.start}。"
            ),
            "graph": {
                "nodes": data.get("nodes", []),
                "edges": [{"source": source, "target": target_vertex, "weight": weight}
                          for source, target_vertex, weight in args.weighted_edges],
                "start": args.start,
                "target": args.target_vertex,
                "directed": args.directed,
            },
            **data,
        }
    if args.algorithm in {"dfs", "prim", "topological", "critical_path"}:
        if args.mode != "demonstrate" or args.prediction is not None or args.comparison or args.challenge:
            raise ValueError("图算法目前只支持演示，不支持自测预测。")
        if args.algorithm == "dfs":
            if args.edges is None or args.start is None or any(
                value is not None for value in (args.weights, args.weighted_edges, args.values,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("DFS 需要 edges 和 start，可选 directed。")
            data = dfs_trace(args.edges, args.start, directed=args.directed)
        elif args.algorithm == "prim":
            if args.weighted_edges is None or args.start is None or any(
                value is not None for value in (args.weights, args.edges, args.values,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("Prim 需要带权边 weighted_edges 和起点 start。")
            data = prim_trace(args.weighted_edges, args.start)
        elif args.algorithm == "topological":
            if args.edges is None or any(
                value is not None for value in (args.weights, args.weighted_edges, args.values,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("拓扑排序需要有向边 edges。")
            data = topological_trace(args.edges)
        else:
            if args.weighted_edges is None or any(
                value is not None for value in (args.weights, args.edges, args.values, args.start,
                                                 args.capacity, args.operations, args.root, args.children)
            ):
                raise ValueError("关键路径需要有向带权边 weighted_edges。")
            data = critical_path_trace(args.weighted_edges)
        return {"algorithm": args.algorithm, **data}
    return None

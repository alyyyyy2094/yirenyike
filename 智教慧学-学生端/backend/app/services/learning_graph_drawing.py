# -*- coding: utf-8 -*-
"""图算法确定性演算：DFS、Prim、拓扑排序与关键路径。

只返回步骤和节点-边图数据，不写学习账本，也不调用模型。
"""
from __future__ import annotations

from collections import defaultdict
from typing import Literal

GraphEdge = tuple[str, str]
WeightedEdge = tuple[str, str, int]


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


def _vertices(edges) -> set[str]:
    return {value for edge in edges for value in edge[:2]}


def dfs_trace(edges: list[GraphEdge], start: str, *, directed: bool = False) -> dict:
    normalized = list(edges) if directed else _sort_edges(edges)
    nodes = _vertices(normalized) | {start}
    adjacency: dict[str, list[str]] = defaultdict(list)
    for source, target in normalized:
        adjacency[source].append(target)
        if not directed:
            adjacency[target].append(source)
    for values in adjacency.values():
        values.sort()
    order: list[str] = []
    steps: list[dict] = []
    visited: set[str] = set()

    def visit(vertex: str, path: list[str]) -> None:
        if vertex in visited:
            return
        visited.add(vertex)
        order.append(vertex)
        steps.append({
            "text": f"访问 {vertex}；当前路径 {' → '.join(path + [vertex])}。",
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


def prim_trace(weighted_edges: list[WeightedEdge], start: str) -> dict:
    nodes = _vertices(weighted_edges) | {start}
    adjacency: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for source, target, weight in weighted_edges:
        adjacency[source].append((target, weight))
        adjacency[target].append((source, weight))
    for values in adjacency.values():
        values.sort()
    in_tree = {start}
    selected: list[WeightedEdge] = []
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


def topological_trace(edges: list[GraphEdge]) -> dict:
    nodes = _vertices(edges)
    adjacency: dict[str, list[str]] = defaultdict(list)
    indegree = {node: 0 for node in nodes}
    for source, target in edges:
        adjacency[source].append(target)
        indegree[target] = indegree.get(target, 0) + 1
    for values in adjacency.values():
        values.sort()
    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    order: list[str] = []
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


def critical_path_trace(weighted_edges: list[WeightedEdge]) -> dict:
    nodes = _vertices(weighted_edges)
    adjacency: dict[str, list[tuple[str, int]]] = defaultdict(list)
    indegree = {node: 0 for node in nodes}
    for source, target, weight in weighted_edges:
        adjacency[source].append((target, weight))
        indegree[target] = indegree.get(target, 0) + 1
    ready = sorted(node for node, degree in indegree.items() if degree == 0)
    order: list[str] = []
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
        if earliest[source] + weight == earliest[target] and latest[source] + weight == latest[target]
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

"""确定性图示 review：检查节点/边/标签/方向/权值，不生成式自由绘图。

只审查已有结构化数据；修复建议不直接改算法结果。
"""
from __future__ import annotations

from typing import Any


def review_graph(graph: dict[str, Any]) -> dict[str, Any]:
    issues: list[str] = []
    nodes = [str(item) for item in (graph.get("nodes") or graph.get("vertices") or [])]
    edges = list(graph.get("edges") or [])
    if not nodes:
        issues.append("缺少节点")
    if len(set(nodes)) != len(nodes):
        issues.append("节点重复")
    known = set(nodes)
    for edge in edges:
        if isinstance(edge, dict):
            source, target = edge.get("source"), edge.get("target")
            weight = edge.get("weight")
        elif isinstance(edge, (list, tuple)) and len(edge) >= 2:
            source, target = edge[0], edge[1]
            weight = edge[2] if len(edge) > 2 else None
        else:
            issues.append("边格式不合法")
            continue
        if source not in known or target not in known:
            issues.append(f"边 {source}->{target} 引用了未声明节点")
        if source == target:
            issues.append(f"自环：{source}")
        if weight is not None and (not isinstance(weight, int) or not 1 <= weight <= 99):
            issues.append(f"边 {source}->{target} 权值不合法")
        if graph.get("directed") and edge.get("directed") is False:
            issues.append("有向图出现无向边标记")
    start = graph.get("start")
    target = graph.get("target")
    if start and start not in known:
        issues.append("起点不在节点集合")
    if target and target not in known:
        issues.append("终点不在节点集合")
    return {
        "kind": "graph", "issues": issues, "ok": not issues,
        "node_count": len(nodes), "edge_count": len(edges),
        "reviewed_by": "deterministic",
    }


def review_tree(diagram: dict[str, Any]) -> dict[str, Any]:
    issues: list[str] = []
    nodes = {str(item.get("id")) for item in (diagram.get("nodes") or []) if isinstance(item, dict)}
    if not nodes:
        issues.append("缺少树节点")
    for edge in diagram.get("edges") or []:
        if not isinstance(edge, dict) or edge.get("from") not in nodes or edge.get("to") not in nodes:
            issues.append("树边引用了未声明节点")
    if diagram.get("root") and str(diagram["root"]) not in nodes:
        issues.append("根节点不在节点集合")
    return {"kind": "tree", "issues": issues, "ok": not issues,
            "node_count": len(nodes), "reviewed_by": "deterministic"}


def review_visual(visual: dict[str, Any]) -> dict[str, Any]:
    kind = str(visual.get("kind") or "")
    if kind == "graph":
        return review_graph(visual)
    if kind in {"binary_tree", "tree"}:
        return review_tree(visual)
    if kind == "table":
        rows = list(visual.get("rows") or [])
        headers = list(visual.get("headers") or [])
        issues = [] if headers else ["表格缺少表头"]
        for row in rows:
            if len(row) != len(headers):
                issues.append("表格行列数与表头不一致")
                break
        return {"kind": "table", "issues": issues, "ok": not issues,
                "row_count": len(rows), "reviewed_by": "deterministic"}
    if kind in {"timeline", "rotation"}:
        return {"kind": kind, "issues": [], "ok": True, "reviewed_by": "deterministic"}
    return {"kind": kind or "unknown", "issues": ["未知图示类型"], "ok": False,
            "reviewed_by": "deterministic"}


def review_repair(visual: dict[str, Any]) -> dict[str, Any]:
    """返回审查结果和最小修复建议；不自动制造节点/边。"""
    result = review_visual(visual)
    repairs: list[str] = []
    for issue in result["issues"]:
        if "缺少节点" in issue:
            repairs.append("补充至少一个节点")
        elif "未声明节点" in issue:
            repairs.append("把边端点加入节点集合，或删除该边")
        elif "权值" in issue:
            repairs.append("把权值改为 1～99 的整数")
        elif "根节点" in issue:
            repairs.append("把 root 指向已有节点")
        elif "表头" in issue:
            repairs.append("补充表头后再提交")
        else:
            repairs.append("按 issue 修正后重新审查")
    return {**result, "repairs": repairs}

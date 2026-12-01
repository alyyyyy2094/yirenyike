"""先修状态三态：known / unknown / none。

- known：图中至少有一条**可信**的 `依赖/前提` 边指向它（reviewed + 证据 + 非低置信）；
- none：明确的基础概念，不需要先修（如数据结构、逻辑结构、算法）；
- unknown：没有可信前置记录，不代表可以直接学。

``draft``/空证据的先修边只进待审队列，不把目标标成 known，也不用于自动解锁。
只读派生；新图可在内存图落库前写 `prereq_status`，存量图由读口现算。
"""

from __future__ import annotations

from typing import Any, Iterable

from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS
from app.kg_pipeline.edge_relations import expand_edges
from app.kg_pipeline.relation_specs import is_trusted_prerequisite_edge

FOUNDATIONAL_NAMES = {
    "数据结构",
    "数据",
    "数据元素",
    "数据项",
    "数据对象",
    "逻辑结构",
    "存储结构",
    "算法",
    "时间复杂度",
    "空间复杂度",
}


def _node_map(nodes: Any) -> dict[str, dict[str, Any]]:
    if isinstance(nodes, dict):
        return {str(k): dict(v or {}) for k, v in nodes.items()}
    return {
        str(item["id"]): dict(item)
        for item in nodes or []
        if isinstance(item, dict) and item.get("id")
    }


def derive_prerequisite_status(
    nodes: Any,
    edges: Iterable[Any],
    *,
    trusted_only: bool = True,
) -> dict[str, str]:
    node_map = _node_map(nodes)
    edge_list = []
    for edge in edges or []:
        if isinstance(edge, dict):
            edge_list.append(edge)
        elif isinstance(edge, (tuple, list)) and len(edge) >= 3:
            edge_list.append({
                "source": str(edge[0]),
                "target": str(edge[1]),
                "relationship_name": str(edge[2]),
            })
    incoming = {
        edge["target"] for edge in expand_edges(edge_list)
        if edge.get("relationship_name") in PREREQ_RELATIONS
        and (not trusted_only or is_trusted_prerequisite_edge(edge))
    }
    result: dict[str, str] = {}
    for nid, node in node_map.items():
        if str(node.get("type") or "") == "Chapter":
            continue
        if str(node.get("node_role") or "") in {"section", "note", "alias", "category", "external"}:
            # 章节标题/别名/伞概念/外部扩展不是独立知识点，不进入先修覆盖统计。
            continue
        if nid in incoming:
            result[nid] = "known"
        elif str(node.get("name") or nid) in FOUNDATIONAL_NAMES:
            result[nid] = "none"
        else:
            result[nid] = "unknown"
    return result


def apply_prerequisite_status(graph: Any) -> dict[str, str]:
    nodes = [{"id": nid, **dict(attrs)} for nid, attrs in graph.nodes(data=True)]
    edges = [
        {"source": source, "target": target, **dict(attrs)}
        for source, target, attrs in graph.edges(data=True)
    ]
    status = derive_prerequisite_status(nodes, edges)
    for nid, value in status.items():
        if nid in graph:
            graph.nodes[nid]["prereq_status"] = value
    return status

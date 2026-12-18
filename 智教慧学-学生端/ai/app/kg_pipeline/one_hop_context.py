"""受限 1-hop 上下文：只走可信边，按关系和方向过滤。

修复计划第 10.5 节要求 Agent/RAG 默认 1-hop，且：

- 先修边只有 ``fact + reviewed + 证据`` 才能当硬约束；
- ``pedagogy`` 边可作教学提示，但默认不进“事实上下文”；
- 关系方向必须保留，不能把“先修 → 依赖方”读成反向。

本模块是纯函数，不连数据库、不写图；供 Agent 工具、RAG 上下文和离线
评估共用，避免各消费方各写一套过滤逻辑。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from collections import defaultdict, deque
from typing import Any, Iterable

from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS
from app.kg_pipeline.edge_relations import expand_edges
from app.kg_pipeline.relation_specs import (
    edge_layer_of,
    evidence_of,
    is_trusted_prerequisite_edge,
    prerequisite_endpoints,
    review_status_of,
)

EXCLUDED_CLOSURE_TYPES = frozenset({
    "chapter", "section", "alias", "category", "external", "note", "unattached",
})
MAX_CLOSURE_DEPTH = 3
CLOSURE_RELATION_PRIORITY = {"依赖": 0, "前提": 1, "使用": 2, "基于": 2}

FACT_LAYERS = frozenset({"backbone", "fact"})
RELATION_PRIORITY = {
    "依赖": 0,
    "前提": 0,
    "包含": 1,
    "属于": 1,
    "组成部分": 1,
    "使用": 2,
    "实现": 2,
    "应用": 2,
    "基于": 2,
}


@dataclass(frozen=True)
class OneHopItem:
    node_id: str
    node_name: str
    node_type: str
    relationship_name: str
    direction: str  # "in" = 邻居指向中心；"out" = 中心指向邻居
    layer: str
    review_status: str
    description: str
    evidence: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _node_map(nodes: Any) -> dict[str, dict[str, Any]]:
    if isinstance(nodes, dict):
        return {str(key): dict(value or {}) for key, value in nodes.items()}
    return {
        str(item["id"]): dict(item)
        for item in nodes or []
        if isinstance(item, dict) and item.get("id")
    }


def _edge_list(edges: Iterable[Any]) -> list[dict[str, Any]]:
    result = []
    for edge in edges or []:
        if isinstance(edge, dict):
            result.append(dict(edge))
        elif isinstance(edge, (tuple, list)) and len(edge) >= 3:
            result.append({
                "source": str(edge[0]),
                "target": str(edge[1]),
                "relationship_name": str(edge[2]),
                "description": str(edge[3]) if len(edge) > 3 else "",
            })
    return expand_edges(result)


def _resolve_center(node_map: dict[str, dict[str, Any]], center: str) -> str:
    if center in node_map:
        return center
    for nid, node in node_map.items():
        if str(node.get("name") or "") == center:
            return nid
    raise ValueError(f"中心节点不存在: {center}")


def select_one_hop(
    nodes: Any,
    edges: Iterable[Any],
    center: str,
    *,
    max_items: int = 8,
    include_pedagogy: bool = False,
    direction: str = "both",
) -> list[OneHopItem]:
    """返回中心节点的 1-hop 上下文。

    ``direction``：``both`` / ``in``（邻居→中心，适合找先修）/
    ``out``（中心→邻居，适合找组成/应用）。同一邻居有多条关系时保留
    优先级最高的一条，避免上下文被重复邻居占满。
    """
    if direction not in {"both", "in", "out"}:
        raise ValueError("direction 只能是 both/in/out")
    node_map = _node_map(nodes)
    center_id = _resolve_center(node_map, center)
    items: dict[str, OneHopItem] = {}

    for edge in _edge_list(edges):
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if source == center_id:
            edge_direction = "out"
            neighbor_id = target
        elif target == center_id:
            edge_direction = "in"
            neighbor_id = source
        else:
            continue
        if direction != "both" and edge_direction != direction:
            continue
        relation = str(edge.get("relationship_name") or "")
        if not relation:
            continue
        layer = edge_layer_of(edge)
        if layer not in FACT_LAYERS and not include_pedagogy:
            continue
        if relation in PREREQ_RELATIONS and not is_trusted_prerequisite_edge(edge):
            if not include_pedagogy:
                continue
        neighbor = node_map.get(neighbor_id)
        if neighbor is None:
            continue
        candidate = OneHopItem(
            node_id=neighbor_id,
            node_name=str(neighbor.get("name") or neighbor_id),
            node_type=str(neighbor.get("type") or ""),
            relationship_name=relation,
            direction=edge_direction,
            layer=layer,
            review_status=str(edge.get("review_status") or ""),
            description=str(neighbor.get("description") or ""),
            evidence=str(
                edge.get("evidence_text")
                or edge.get("evidence")
                or edge.get("source_chunk_id")
                or ""
            ),
        )
        current = items.get(neighbor_id)
        if current is None or _rank(candidate) < _rank(current):
            items[neighbor_id] = candidate

    return sorted(items.values(), key=_rank)[:max_items]


def _rank(item: OneHopItem) -> tuple[int, int, str]:
    # 先修优先；同关系下 in 方向优先（先看“学它之前要会什么”）。
    return (
        RELATION_PRIORITY.get(item.relationship_name, 9),
        0 if item.direction == "in" else 1,
        item.node_name,
    )


def _is_gap_node(node: dict[str, Any]) -> bool:
    if str(node.get("type") or "").strip().lower() in EXCLUDED_CLOSURE_TYPES:
        return False
    return bool(str(node.get("uid") or "").strip())


def select_upstream_closure(
    nodes: Any,
    edges: Iterable[Any],
    center: str,
    *,
    max_depth: int = 2,
) -> list[dict[str, Any]]:
    """沿可信硬/软先修边回溯上游闭包（复用本模块的节点/边解析）。

    硬先修 ``依赖/前提``：source 是先修、target 是依赖方，从当前节点取 source；
    软先修 ``使用/基于``：source 是依赖方、target 是前置，从当前节点取 target。
    返回按深度、硬先修优先排序的闭合列表；调用方负责掌握度/决策。
    """
    node_map = _node_map(nodes)
    center_id = _resolve_center(node_map, center)
    depth_limit = max(1, min(MAX_CLOSURE_DEPTH, int(max_depth or 2)))
    incoming: dict[str, list[tuple[dict[str, Any], str, str]]] = defaultdict(list)
    for edge in _edge_list(edges):
        endpoints = prerequisite_endpoints(edge)
        if endpoints is None:
            continue
        dependent_id, prereq_id, strength = endpoints
        if dependent_id and prereq_id and dependent_id != prereq_id:
            incoming[dependent_id].append((edge, prereq_id, strength))

    best: dict[str, dict[str, Any]] = {}
    queue: deque[tuple[str, int, bool]] = deque([(center_id, 0, False)])
    while queue:
        dependent_id, depth, path_soft = queue.popleft()
        if depth >= depth_limit:
            continue
        for edge, prereq_id, strength in incoming.get(dependent_id, []):
            if prereq_id == center_id:
                continue
            node = node_map.get(prereq_id)
            if node is None or not _is_gap_node(node):
                continue
            item_depth = depth + 1
            item_soft = bool(path_soft or strength == "soft")
            relation = str(edge.get("relationship_name") or "").strip()
            item = {
                "node_id": prereq_id,
                "node_uid": str(node.get("uid") or "").strip(),
                "node_name": str(node.get("name") or prereq_id),
                "depth": item_depth,
                "relation": relation,
                "layer": edge_layer_of(edge),
                "review_status": review_status_of(edge),
                "description": str(edge.get("description") or "").strip(),
                "evidence_text": evidence_of(edge),
                "evidence_chunk_id": str(edge.get("source_chunk_id") or "").strip(),
                "relation_kind": strength,
                "path_soft": item_soft,
            }
            existing = best.get(prereq_id)
            better = (
                existing is None
                or item_depth < existing["depth"]
                or (
                    item_depth == existing["depth"]
                    and existing["path_soft"]
                    and not item_soft
                )
                or (
                    item_depth == existing["depth"]
                    and existing["path_soft"] == item_soft
                    and CLOSURE_RELATION_PRIORITY.get(relation, 9)
                    < CLOSURE_RELATION_PRIORITY.get(existing["relation"], 9)
                )
            )
            if better:
                best[prereq_id] = item
                queue.append((prereq_id, item_depth, item_soft))
    return sorted(
        best.values(),
        key=lambda item: (item["depth"], item["path_soft"], item["node_name"]),
    )

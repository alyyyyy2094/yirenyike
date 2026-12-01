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
from typing import Any, Iterable

from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS
from app.kg_pipeline.edge_relations import expand_edges
from app.kg_pipeline.relation_specs import (
    edge_layer_of,
    is_trusted_prerequisite_edge,
)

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

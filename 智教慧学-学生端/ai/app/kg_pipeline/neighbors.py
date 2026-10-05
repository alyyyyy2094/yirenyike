"""查询知识图谱节点的 1-hop 邻居"""

import logging
from dataclasses import dataclass

from app.kg_pipeline.queries import GraphQueryError, _escape, _strip_agtype
from app.kg_pipeline.storage import AgeStorage, AgeConnectionError

logger = logging.getLogger(__name__)


@dataclass
class NeighborInfo:
    """邻居节点信息"""
    node_id: str
    node_name: str
    node_type: str
    relation: str  # "upstream" | "downstream" | "both"
    description: str
    uid: str | None = None  # 稳定节点 UID（存量图可能尚未回填）


def get_node_neighbors(
    node_id: str,
    graph_name: str,
    max_neighbors: int = 6,
) -> list[NeighborInfo]:
    """查询指定节点的 1-hop 邻居，按信息丰富度排序取 top-N。

    Args:
        node_id: 中心节点的 ID
        graph_name: 图谱名称
        max_neighbors: 最多返回多少个邻居

    Returns:
        邻居节点列表，每个包含 node_id, node_name, node_type, relation, description。
        relation 为 "upstream"（边指向中心节点）、"downstream"（边从中心节点出发）、
        或 "both"（双向）。
    """
    storage = AgeStorage(graph_name=graph_name)
    try:
        conn = storage._get_conn()
    except AgeConnectionError as e:
        raise GraphQueryError(f"Cannot connect to AGE: {e}") from e

    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")

            # Query outgoing edges: center -> neighbor (downstream)
            cur.execute(
                f"SELECT * FROM cypher('{storage._graph_name}', $$ "
                f"MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                f"WHERE a.id = '{_escape(node_id)}' "
                f"RETURN b.id, b.name, b.type, b.description, b.uid "
                f"$$) AS (id agtype, name agtype, type agtype, description agtype, uid agtype)"
            )
            downstream_rows = cur.fetchall()

            # Query incoming edges: neighbor -> center (upstream)
            cur.execute(
                f"SELECT * FROM cypher('{storage._graph_name}', $$ "
                f"MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                f"WHERE b.id = '{_escape(node_id)}' "
                f"RETURN a.id, a.name, a.type, a.description, a.uid "
                f"$$) AS (id agtype, name agtype, type agtype, description agtype, uid agtype)"
            )
            upstream_rows = cur.fetchall()

    except Exception as e:
        logger.error(f"Neighbor query failed: {e}")
        raise GraphQueryError(str(e)) from e
    finally:
        conn.close()

    # Build neighbor map: node_id -> {name, type, description, uid, relations: set}
    neighbor_map: dict[str, dict] = {}

    for row in downstream_rows:
        nid = _strip_agtype(row[0])
        if nid == node_id:
            continue
        if nid not in neighbor_map:
            neighbor_map[nid] = {
                "name": _strip_agtype(row[1]),
                "type": _strip_agtype(row[2]),
                "description": _strip_agtype(row[3]),
                "uid": _strip_agtype(row[4]) or None,
                "relations": set(),
            }
        neighbor_map[nid]["relations"].add("downstream")

    for row in upstream_rows:
        nid = _strip_agtype(row[0])
        if nid == node_id:
            continue
        if nid not in neighbor_map:
            neighbor_map[nid] = {
                "name": _strip_agtype(row[1]),
                "type": _strip_agtype(row[2]),
                "description": _strip_agtype(row[3]),
                "uid": _strip_agtype(row[4]) or None,
                "relations": set(),
            }
        neighbor_map[nid]["relations"].add("upstream")

    # Determine final relation and build result list
    results: list[NeighborInfo] = []
    for nid, info in neighbor_map.items():
        rels = info["relations"]
        if "upstream" in rels and "downstream" in rels:
            relation = "both"
        elif "upstream" in rels:
            relation = "upstream"
        else:
            relation = "downstream"

        results.append(NeighborInfo(
            node_id=nid,
            node_name=info["name"] or nid,
            node_type=info["type"] or "Concept",
            relation=relation,
            description=info["description"] or "",
            uid=info.get("uid"),
        ))

    # Sort by description length as a proxy for information richness
    # (degree is not available from this query without extra work)
    results.sort(key=lambda n: len(n.description), reverse=True)

    return results[:max_neighbors]


def extract_neighborhood(
    full_graph: dict,
    node_id: str,
    max_neighbors: int = 40,
) -> dict | None:
    """从全量图数据中提取以 node_id 为中心的 1-hop 关联子图（知识点关联子图视图用）。

    与 get_node_neighbors（面向对话建议的 top-N 精简版）不同，本函数返回
    GraphData 同构结构（nodes/edges），且保留邻居之间的内部边——节点量小
    （全图几百节点），在 Python 层基于全图快照计算即可，无需新开 Cypher。

    Args:
        full_graph: get_full_graph 的返回（nodes 含全图度数）
        node_id: 中心节点 ID
        max_neighbors: 邻居上限，超过时按全图度数择优保留

    Returns:
        {center_id, total_neighbors, nodes, edges}；中心节点不存在返回 None。
    """
    nodes = full_graph.get("nodes", [])
    edges = full_graph.get("edges", [])
    node_map = {n.get("id"): n for n in nodes if n.get("id")}
    center = node_map.get(node_id)
    if center is None:
        return None

    neighbor_ids: set[str] = set()
    for edge in edges:
        if edge.get("source") == node_id:
            neighbor_ids.add(edge.get("target"))
        elif edge.get("target") == node_id:
            neighbor_ids.add(edge.get("source"))
    neighbor_ids.discard(node_id)
    neighbor_ids.discard(None)

    if len(neighbor_ids) > max_neighbors:
        degree_by_id: dict[str, int] = {
            n.get("id"): int(n.get("degree") or 0) for n in nodes if n.get("id")
        }
        kept = set(sorted(
            neighbor_ids,
            key=lambda nid: degree_by_id.get(nid, 0),
            reverse=True,
        )[:max_neighbors])
    else:
        kept = neighbor_ids

    sub_ids = kept | {node_id}
    sub_nodes = [node_map[nid] for nid in sub_ids if nid in node_map]
    sub_edges = [
        {
            "source": edge["source"],
            "target": edge["target"],
            "relationship_name": edge.get("relationship_name", ""),
        }
        for edge in edges
        if edge.get("source") in sub_ids and edge.get("target") in sub_ids
    ]
    return {
        "center_id": node_id,
        "total_neighbors": len(neighbor_ids),
        "nodes": sub_nodes,
        "edges": sub_edges,
    }

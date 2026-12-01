"""AGE 图数据只读查询封装"""

import logging
import json
from typing import Any, Optional

from app.kg_pipeline.age_client import execute_cypher
from app.kg_pipeline.edge_relations import relations_of
from app.kg_pipeline.prerequisite_status import derive_prerequisite_status
from app.kg_pipeline.primary_section import derive_primary_sections
from app.kg_pipeline.pruning import normalize_name
from app.kg_pipeline.storage import AgeStorage, AgeConnectionError

logger = logging.getLogger(__name__)


class GraphQueryError(Exception):
    pass

# 用来实际查找age图数据的函数
def get_full_graph(graph_name: Optional[str] = None) -> dict[str, Any]:
    """获取完整图数据（节点 + 边 + 统计），自动去重"""
    storage = AgeStorage(graph_name=graph_name) # graph_name 传入 AgeStorage，Cypher 查询对应图
    if not storage._graph_name:
        raise GraphQueryError("No knowledge graph available in database (kg_graphs is empty)")
    try:
        conn = storage._get_conn()
    except AgeConnectionError as e:
        raise GraphQueryError(f"Cannot connect to AGE: {e}") from e
    try:
        with conn.cursor() as cur:
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (n:Entity) RETURN n.id, n.name, n.type, n.description, n.uid, "
                "n.primary_section_uid, n.chapter_kind, n.node_role, n.prereq_status, n.fact_cards",
                "id agtype, name agtype, type agtype, description agtype, uid agtype, "
                "primary_section_uid agtype, chapter_kind agtype, node_role agtype, "
                "prereq_status agtype, fact_cards agtype",
            )
            rows = cur.fetchall()

            # 按 id 去重，保留第一个
            seen_ids: set[str] = set()
            nodes = []
            type_counter: dict[str, int] = {}
            for row in rows:
                (nid, name, ntype, desc, uid, primary_section_uid, chapter_kind,
                 node_role, prereq_status, fact_cards_raw) = row
                nid = _strip_agtype(nid)
                if nid in seen_ids:
                    continue
                seen_ids.add(nid)
                name = _strip_agtype(name)
                ntype = _strip_agtype(ntype)
                desc = _strip_agtype(desc)
                nodes.append({
                    "id": nid, "name": name or nid, "type": ntype or "Concept",
                    "description": desc or "", "degree": 0,
                    # 稳定节点 UID（存量图可能尚未回填，为 None）
                    "uid": _strip_agtype(uid) or None,
                    # 归属字段：新图已落库；存量图下面用 edges 现算补齐
                    "primary_section_uid": _strip_agtype(primary_section_uid) or None,
                    "chapter_kind": _strip_agtype(chapter_kind) or None,
                    "node_role": _strip_agtype(node_role) or None,
                    "prereq_status": _strip_agtype(prereq_status) or None,
                    "fact_cards": parse_fact_cards(fact_cards_raw),
                })
                t = ntype or "Concept"
                type_counter[t] = type_counter.get(t, 0) + 1

            execute_cypher(
                cur, storage._graph_name,
                "MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                "RETURN a.id, b.id, r.relationship_name, r.description, r.relations, "
                "r.edge_uid, r.source_chunk_id, r.evidence_text, r.evidence_span, "
                "r.confidence, r.review_status, r.layer, r.relation_version",
                "source agtype, target agtype, rel agtype, rel_desc agtype, relations agtype, "
                "edge_uid agtype, chunk_id agtype, evidence_text agtype, evidence_span agtype, "
                "confidence agtype, review_status agtype, layer agtype, relation_version agtype",
            )
            edge_rows = cur.fetchall()

            # 同一对端点可能有多关系（relations JSON）。读口按
            # (source, target, relationship_name) 展开，旧消费方按关系名过滤仍可用；
            # 每条边同时带 relations 数组，便于审计/前端识别冲突。
            seen_edges: set[tuple[str, str, str]] = set()
            seen_pairs: set[tuple[str, str]] = set()
            edges = []
            degree_counter: dict[str, int] = {}
            for row in edge_rows:
                (src, tgt, rel, rel_desc, rels_raw, edge_uid, chunk_id,
                 evidence_text, evidence_span, confidence, review_status,
                 layer, relation_version) = row
                src = _strip_agtype(src)
                tgt = _strip_agtype(tgt)
                rel = _strip_agtype(rel)
                rel_desc = _strip_agtype(rel_desc)
                edge_contract = {
                    "edge_uid": _strip_agtype(edge_uid) or None,
                    "source_chunk_id": _strip_agtype(chunk_id) or None,
                    "evidence_text": _strip_agtype(evidence_text) or None,
                    "evidence_span": _strip_agtype(evidence_span) or None,
                    "confidence": _strip_agtype(confidence) or None,
                    "review_status": _strip_agtype(review_status) or None,
                    "layer": _strip_agtype(layer) or None,
                    "relation_version": _strip_agtype(relation_version) or None,
                }
                relations = relations_of({
                    "relationship_name": rel,
                    "description": rel_desc,
                    "relations": _strip_agtype(rels_raw),
                    **edge_contract,
                })
                for relation in relations:
                    edge_key = (src, tgt, relation["relationship_name"])
                    if edge_key in seen_edges:
                        continue
                    seen_edges.add(edge_key)
                    edges.append({
                        **edge_contract,
                        **relation,
                        "source": src, "target": tgt,
                        "relationship_name": relation["relationship_name"],
                        "description": relation["description"] or "",
                        "relations": relations,
                        # 读口当前返回完整 relations/证据；字段先补契约，消费方可按需截断
                        "truncated": False,
                    })
                pair = (src, tgt)
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    degree_counter[src] = degree_counter.get(src, 0) + 1
                    degree_counter[tgt] = degree_counter.get(tgt, 0) + 1
            for node in nodes:
                node["degree"] = degree_counter.get(node["id"], 0)

            # 存量图没有 primary_section_uid 时，用同一套只读派生补齐；
            # 新图已落库的显式归属由 derive 优先保留。
            derived = derive_primary_sections(nodes, edges)
            for node in nodes:
                info = derived.get(node["id"], {})
                node["primary_section_uid"] = info.get("primary_section_uid")
                node["primary_section_name"] = info.get("primary_section_name")
                node["primary_chapter_uid"] = info.get("primary_chapter_uid")
                node["primary_chapter_name"] = info.get("primary_chapter_name")
                if node["type"] == "Chapter":
                    node["chapter_kind"] = node.get("chapter_kind") or info.get("chapter_kind")
            prereq_status = derive_prerequisite_status(nodes, edges)
            for node in nodes:
                if node["type"] != "Chapter":
                    node["prereq_status"] = node.get("prereq_status") or prereq_status.get(node["id"], "unknown")
    except Exception as e:
        logger.error(f"Graph query failed: {e}")
        raise GraphQueryError(str(e)) from e
    finally:
        conn.close()
    return {"nodes": nodes, "edges": edges,
            "stats": {"total_nodes": len(nodes), "total_edges": len(edges),
                      "total_edge_pairs": len(seen_pairs),
                      "node_types": type_counter}}


def search_nodes(query: str, graph_name: Optional[str] = None) -> list[dict]:
    """按名称搜索实体，自动去重"""
    storage = AgeStorage(graph_name=graph_name)
    effective_graph_name = storage._graph_name  # Use the resolved graph name from AgeStorage
    try:
        conn = storage._get_conn()
    except AgeConnectionError as e:
        raise GraphQueryError(f"Cannot connect to AGE: {e}") from e
    try:
        with conn.cursor() as cur:
            # 搜索词经协议参数下发，不拼进查询文本
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (n:Entity) "
                "WHERE toLower(n.name) CONTAINS toLower($q) "
                "RETURN n.id, n.name, n.type, n.description, n.uid LIMIT 20",
                "id agtype, name agtype, type agtype, description agtype, uid agtype",
                {"q": query},
            )
            rows = cur.fetchall()
    except Exception as e:
        logger.error(f"Graph search failed: {e}")
        raise GraphQueryError(str(e)) from e
    finally:
        conn.close()
    # 按 id 去重
    seen: set[str] = set()
    results = []
    for r in rows:
        nid = _strip_agtype(r[0])
        if nid in seen:
            continue
        seen.add(nid)
        results.append({"id": nid, "name": _strip_agtype(r[1]),
                        "type": _strip_agtype(r[2]), "description": _strip_agtype(r[3]),
                        "uid": _strip_agtype(r[4]) or None,
                        "graph_name": effective_graph_name})
    return results


def get_fact_card(concept: str, graph_name: Optional[str] = None) -> dict[str, Any]:
    """按规范名读取节点事实卡；只做精确命中，找不到时给候选名，不自动改名。

    事实卡只承载“教材已写明”的要点，不能替代教材原文；返回的每条证据都带
    ``chunk_id``/``quote``/``span``，供 Agent 同时引用事实卡和教材切片。
    """
    query_name = normalize_name(concept or "")
    if not query_name:
        raise ValueError("概念名不能为空")
    storage = AgeStorage(graph_name=graph_name)
    if not storage._graph_name:
        raise GraphQueryError("No knowledge graph available in database (kg_graphs is empty)")
    try:
        conn = storage._get_conn()
    except AgeConnectionError as e:
        raise GraphQueryError(f"Cannot connect to AGE: {e}") from e
    try:
        with conn.cursor() as cur:
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (n:Entity {name: $name}) "
                "RETURN n.id, n.name, n.uid, n.type, n.primary_section_uid, n.fact_cards",
                "id agtype, name agtype, uid agtype, type agtype, "
                "primary_section_uid agtype, fact_cards agtype",
                {"name": query_name},
            )
            rows = cur.fetchall()
            if not rows:
                # 只用于提示候选，不自动解析；避免第二套名字归一化。
                execute_cypher(
                    cur, storage._graph_name,
                    "MATCH (n:Entity) "
                    "WHERE n.fact_cards IS NOT NULL AND ("
                    "toLower(n.name) CONTAINS toLower($q) "
                    "OR toLower($q) CONTAINS toLower(n.name)) "
                    "RETURN n.name, size(n.name) ORDER BY size(n.name) DESC LIMIT 6",
                    "name agtype, name_size agtype",
                    {"q": query_name},
                )
                suggestions = []
                for row in cur.fetchall():
                    name = _strip_agtype(row[0])
                    if name and name not in suggestions:
                        suggestions.append(name)
                return {
                    "found": False,
                    "ambiguous": False,
                    "concept": concept,
                    "query_name": query_name,
                    "graph_name": storage._graph_name,
                    "cards": [],
                    "evidence": [],
                    "suggestions": suggestions,
                    "message": "图谱中没有该规范名；请从候选名中选择或使用课程小节里的规范概念名。",
                }
    except Exception as e:
        logger.error(f"Fact card query failed: {e}")
        raise GraphQueryError(str(e)) from e
    finally:
        conn.close()

    unique: dict[str, tuple] = {}
    for row in rows:
        node_id = _strip_agtype(row[0])
        if node_id:
            unique[node_id] = row
    if len(unique) > 1:
        return {
            "found": False,
            "ambiguous": True,
            "concept": concept,
            "query_name": query_name,
            "graph_name": storage._graph_name,
            "cards": [],
            "evidence": [],
            "suggestions": sorted({_strip_agtype(row[1]) for row in unique.values() if row[1]}),
            "candidates": [
                {"id": node_id, "name": _strip_agtype(row[1]), "type": _strip_agtype(row[3])}
                for node_id, row in unique.items()
            ],
            "message": "同一规范名对应多个节点，暂不能确认事实卡；请改用节点 UID 或先清理重名。",
        }

    node_id, row = next(iter(unique.items()))
    cards = parse_fact_cards(row[5])
    evidence: list[dict[str, Any]] = []
    seen_evidence: set[tuple[Any, str]] = set()
    for card in cards:
        for item in card.get("evidence") or []:
            if not isinstance(item, dict):
                continue
            key = (item.get("chunk_id"), str(item.get("quote") or ""))
            if key in seen_evidence:
                continue
            seen_evidence.add(key)
            evidence.append({
                "chunk_id": item.get("chunk_id"),
                "quote": item.get("quote") or "",
                "span": item.get("span"),
                "chapter_path": item.get("chapter_path") or "",
            })
    review_status = next(
        (str(card.get("review_status")) for card in cards if card.get("review_status")),
        "unreviewed",
    )
    return {
        "found": True,
        "ambiguous": False,
        "concept": _strip_agtype(row[1]) or query_name,
        "query_name": query_name,
        "node_id": node_id,
        "uid": _strip_agtype(row[2]) or None,
        "type": _strip_agtype(row[3]) or "",
        "primary_section_uid": _strip_agtype(row[4]) or None,
        "graph_name": storage._graph_name,
        "cards": cards,
        "evidence": evidence,
        "review_status": review_status,
        "suggestions": [],
        "message": (
            "事实卡为未审校试点，引用时须同时核对教材原文；"
            "没有事实卡时改用教材切片，不要补造。"
        ),
    }


def list_nodes(graph_name: Optional[str] = None) -> list[dict]:
    """Return every entity node in one graph for semantic-name matching.

    This fetches nodes only (rather than calling ``get_full_graph``), because
    the semantic fallback does not need edges and may run on large graphs.
    """
    storage = AgeStorage(graph_name=graph_name)
    effective_graph_name = storage._graph_name
    try:
        conn = storage._get_conn()
    except AgeConnectionError as e:
        raise GraphQueryError(f"Cannot connect to AGE: {e}") from e
    try:
        with conn.cursor() as cur:
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (n:Entity) "
                "RETURN n.id, n.name, n.type, n.description, n.uid",
                "id agtype, name agtype, type agtype, description agtype, uid agtype",
            )
            rows = cur.fetchall()
    except Exception as e:
        logger.error(f"Graph node listing failed: {e}")
        raise GraphQueryError(str(e)) from e
    finally:
        conn.close()

    seen: set[str] = set()
    results = []
    for row in rows:
        node_id = _strip_agtype(row[0])
        if node_id in seen:
            continue
        seen.add(node_id)
        results.append({
            "id": node_id,
            "name": _strip_agtype(row[1]) or node_id,
            "type": _strip_agtype(row[2]),
            "description": _strip_agtype(row[3]),
            "uid": _strip_agtype(row[4]) or None,
            "graph_name": effective_graph_name,
        })
    results.sort(key=lambda node: (node["id"], node["name"]))
    return results


def parse_fact_cards(value) -> list[dict]:
    """解析节点 ``fact_cards`` JSON 字符串；空/非法值返回空列表。"""
    text = _strip_agtype(value)
    if not text:
        return []
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        return [data]
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _strip_agtype(value) -> str:
    """去掉 AGE agtype 返回值的外层引号"""
    if value is None:
        return ""
    s = str(value)
    if s.startswith('"') and s.endswith('"'):
        # agtype strings use JSON escaping. Plain quote stripping leaves values
        # such as ``fs\\_struct`` escaped and later lookups fail to match them.
        try:
            return str(json.loads(s))
        except (json.JSONDecodeError, TypeError):
            s = s[1:-1]
    return s

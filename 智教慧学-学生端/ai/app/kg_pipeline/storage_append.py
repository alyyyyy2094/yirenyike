"""知识图谱追加合并读写层（改善项 1）

与基准图做差集（合并预览确认制）、描述融合式追加写入（MERGE upsert，
同名同关系边去重跳过）、全图计数。借鉴 LightRAG 的合并策略：
归并逻辑在 Python 层完成，AGE 只做幂等写。

说明：Apache AGE 1.5.0 的 cypher() 不支持有效的参数绑定（仅单个 params 位，
且属性 map 访问不可用，见 docs/STATUS.md 已知问题 6），故与 storage.py 一致
采用 f-string + _escape 转义内联的模式，转义层覆盖单引号与反斜杠。
"""

import logging
from typing import Dict, Set, Tuple

import networkx as nx

from app.kg_pipeline.storage import AgeStorage, _escape

logger = logging.getLogger(__name__)


def _merge_descriptions(old: str, new: str, max_parts: int = 6, max_chars: int = 1500) -> str:
    """描述融合：新旧按行拆分、精确去重后拼接（旧行在前）

    防止重复导入同一资料时描述无限膨胀（LightRAG combine-descriptions-dedup 同思路）。
    超过条数/长度上限时截断；LLM 融合摘要留待后续改善项。
    """
    parts: list = []
    for text in (old, new):
        for line in (text or "").splitlines():
            line = line.strip()
            if line and line not in parts:
                parts.append(line)
    if len(parts) > max_parts:
        parts = parts[: max_parts - 1] + ["……"]
    result = "\n".join(parts)
    if len(result) > max_chars:
        result = result[: max_chars - 2].rstrip() + "……"
    return result


def snapshot_existing(storage: AgeStorage) -> dict:
    """读取目标图全量快照，用于计算追加合并预览（差集）

    Returns:
        {
            "node_info": {id: {"name", "type", "description"}},
            "edge_keys": {(src, dst, relationship_name), ...},
        }
    """
    from app.kg_pipeline.queries import _strip_agtype

    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")
            cur.execute(
                f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                f"MATCH (n:Entity) RETURN n.id, n.name, n.type, n.description "
                f"$$) AS (id agtype, name agtype, type agtype, dsc agtype)"
            )
            node_info: Dict[str, dict] = {}
            for row in cur.fetchall():
                nid = _strip_agtype(row[0])
                node_info[nid] = {
                    "name": _strip_agtype(row[1]) or nid,
                    "type": _strip_agtype(row[2]) or "Concept",
                    "description": _strip_agtype(row[3]) or "",
                }
            cur.execute(
                f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                f"MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                f"RETURN a.id, b.id, r.relationship_name "
                f"$$) AS (src agtype, tgt agtype, rel agtype)"
            )
            edge_keys: Set[Tuple[str, str, str]] = set()
            for row in cur.fetchall():
                edge_keys.add((
                    _strip_agtype(row[0]),
                    _strip_agtype(row[1]),
                    _strip_agtype(row[2]) or "related_to",
                ))
            return {"node_info": node_info, "edge_keys": edge_keys}
    finally:
        conn.close()


def compute_append_plan(graph: nx.DiGraph, snapshot: dict) -> dict:
    """用快照与待并入图做差集，生成合并预览（不落库）"""
    node_info: dict = snapshot.get("node_info", {})
    edge_keys: set = snapshot.get("edge_keys", set())

    new_nodes, merge_nodes = [], []
    for node_id, attrs in graph.nodes(data=True):
        entry = {
            "name": attrs.get("name", node_id),
            "type": attrs.get("type", "Concept"),
            "description": (attrs.get("description", "") or "")[:60],
        }
        if node_id in node_info:
            entry["existing_type"] = node_info[node_id].get("type")
            merge_nodes.append(entry)
        else:
            new_nodes.append(entry)

    new_edges = skipped_edges = 0
    for src, dst, attrs in graph.edges(data=True):
        if (src, dst, attrs.get("relationship_name", "related_to")) in edge_keys:
            skipped_edges += 1
        else:
            new_edges += 1

    return {
        "new_nodes": new_nodes,
        "merge_nodes": merge_nodes,
        "new_edges": new_edges,
        "merge_edges": skipped_edges,
    }


def write_append(storage: AgeStorage, graph: nx.DiGraph, snapshot: dict) -> dict:
    """追加式写入：节点 MERGE 且描述去重追加，边按 (src, dst, 关系名) 去重

    Returns:
        {"created", "merged", "edges_created", "edges_skipped"}
    """
    node_info: dict = snapshot.get("node_info", {})
    edge_keys: set = set(snapshot.get("edge_keys", set()))

    # 合并前的基准顶层章（Chapter 且无 Chapter 来源的入向包含边）——浮动章节根的归位锚点
    pre_chapter_parents = {
        dst for (src, dst, rel) in edge_keys
        if rel == "包含"
        and node_info.get(src, {}).get("type") == "Chapter"
        and node_info.get(dst, {}).get("type") == "Chapter"
    }
    baseline_roots = [
        nid for nid, info in node_info.items()
        if info.get("type") == "Chapter" and nid not in pre_chapter_parents
    ]

    conn = storage._get_conn()
    created = merged = edges_created = edges_skipped = 0
    created_chapter_ids: list = []
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")

            for node_id, attrs in graph.nodes(data=True):
                name = attrs.get("name", node_id)
                ntype = attrs.get("type", "Concept")
                desc = attrs.get("description", "")

                if node_id in node_info:
                    # 已有节点：类型以基准图为准，描述去重追加（引用而不覆盖）
                    merged += 1
                    old = node_info[node_id]
                    final_desc = _merge_descriptions(old.get("description", ""), desc)
                    final_name = old.get("name") or name
                    final_type = old.get("type") or ntype
                    node_info[node_id]["description"] = final_desc
                else:
                    created += 1
                    final_name, final_type, final_desc = name, ntype, desc
                    node_info[node_id] = {
                        "name": final_name, "type": final_type, "description": final_desc,
                    }
                    if final_type == "Chapter":
                        created_chapter_ids.append(node_id)

                cur.execute(
                    f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                    f"MERGE (n:Entity {{id: '{_escape(node_id)}'}}) "
                    f"SET n.name = '{_escape(final_name)}', "
                    f"n.type = '{_escape(final_type)}', "
                    f"n.description = '{_escape(final_desc)}' "
                    f"$$) AS (n agtype);"
                )

            for src, dst, attrs in graph.edges(data=True):
                rel_name = attrs.get("relationship_name", "related_to")
                desc = attrs.get("description", "")
                key = (src, dst, rel_name)
                if key in edge_keys:
                    edges_skipped += 1
                    continue
                edge_keys.add(key)
                cur.execute(
                    f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                    f"MATCH (a:Entity {{id: '{_escape(src)}'}}) "
                    f"MATCH (b:Entity {{id: '{_escape(dst)}'}}) "
                    f"CREATE (a)-[r:RELATION {{"
                    f"relationship_name: '{_escape(rel_name)}', "
                    f"description: '{_escape(desc)}'"
                    f"}}]->(b) "
                    f"$$) AS (r agtype);"
                )
                edges_created += 1

            # 层级兜底（BGE 向量挂载到位前的降级规则）：笔记自带章节树与基准章节
            # 不同名时，其根因同名合并丢失 Chapter 身份或本就无父，会浮为顶层章、
            # 与基准结构脱节——把它们挂到基准根章节下，保证层级连通可钻取。
            chapters_attached = 0
            if created_chapter_ids and baseline_roots:
                anchor = baseline_roots[0]
                chapter_typed = {
                    nid for nid, info in node_info.items() if info.get("type") == "Chapter"
                }
                for nid in created_chapter_ids:
                    has_chapter_parent = any(
                        rel == "包含" and dst == nid and src in chapter_typed
                        for (src, dst, rel) in edge_keys
                    )
                    if has_chapter_parent:
                        continue
                    cur.execute(
                        f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                        f"MATCH (a:Entity {{id: '{_escape(anchor)}'}}) "
                        f"MATCH (b:Entity {{id: '{_escape(nid)}'}}) "
                        f"CREATE (a)-[r:RELATION {{"
                        f"relationship_name: '包含', "
                        f"description: '笔记章节自动归位（向量挂载兜底部署前的降级规则）'"
                        f"}}]->(b) "
                        f"$$) AS (r agtype);"
                    )
                    edges_created += 1
                    chapters_attached += 1
                if chapters_attached:
                    logger.info(f"[KG] Append write: attached {chapters_attached} floating chapter root(s) under '{anchor}'")
    finally:
        conn.close()

    logger.info(
        f"[KG] Append write: nodes created={created} merged={merged}, "
        f"edges created={edges_created} skipped={edges_skipped}"
    )
    return {
        "created": created,
        "merged": merged,
        "edges_created": edges_created,
        "edges_skipped": edges_skipped,
    }


def count_graph(storage: AgeStorage) -> Tuple[int, int]:
    """统计当前图的节点数与边数"""
    from app.kg_pipeline.queries import _strip_agtype

    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")
            cur.execute(
                f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                f"MATCH (n:Entity) RETURN count(n) $$) AS (cnt agtype);"
            )
            nodes = int(_strip_agtype(cur.fetchone()[0]))
            cur.execute(
                f"SELECT * FROM cypher('{_escape(storage._graph_name)}', $$ "
                f"MATCH ()-[r:RELATION]->() RETURN count(r) $$) AS (cnt agtype);"
            )
            edges = int(_strip_agtype(cur.fetchone()[0]))
            return nodes, edges
    finally:
        conn.close()

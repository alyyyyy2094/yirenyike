"""知识图谱追加合并读写层（改善项 1）

与基准图做差集（合并预览确认制）、描述融合式追加写入（MERGE upsert，
同名同关系边去重跳过）、全图计数。借鉴 LightRAG 的合并策略：
归并逻辑在 Python 层完成，AGE 只做幂等写。

写入经 age_client.execute_cypher 参数化执行（psycopg3 扩展协议）：笔记文本、
节点 id、别名 JSON 等外部值一律走协议参数，不拼进查询文本。
"""

import json
import logging
import uuid
from typing import Dict, Set, Tuple

import networkx as nx

from app.kg_pipeline.age_client import execute_cypher
from app.kg_pipeline.edge_contract import contract_fields
from app.kg_pipeline.edge_relations import (
    merge_relation_lists,
    relations_json,
    relations_of,
)
from app.kg_pipeline.storage import AgeStorage

logger = logging.getLogger(__name__)

# 向量挂载相似度阈值：实测校准（bge-small-zh-v1.5 归一化余弦）
# 相关章节 0.53~0.73，无关内容 0.38~0.41，取中间偏下 0.45（宁可挂对方向）
MOUNT_SIMILARITY_THRESHOLD = 0.45

# 别名建议相似度阈值：待新建节点与基准节点 top-1 余弦达到该值才在预览中提示
# "疑似已有"。同名不同义（如"B树"与"B+树"）相似度天然偏高，故只建议不自动合并，
# 由用户在合并预览中勾选裁决（改善项 6：向量为主、确认制兜底、裁决回写别名）。
ALIAS_SUGGEST_SIM_THRESHOLD = 0.70

# 默认并入门槛（预览自动勾选）：相似度 ≥0.75 且两名字互含。校准依据（2026-10-11
# 真实数据）：真同义"树的定义→5.1 树的定义与基本术语"原始余弦 0.7996 且互含；
# 而"树的度→树的深度"余弦高达 0.86 却是经典易混错配且互不包含——互含是比余弦
# 更可靠的确定性信号（bge-reranker 交叉编码器实测也分不开这对，全部打 0.66~0.73），
# 余弦只做下限确认（0.80 会把唯一正确的建议挡在门外）。不满足门槛的建议照常展示，
# 只是不默认勾选，裁决权留给用户。
ALIAS_DEFAULT_MERGE_SIM_THRESHOLD = 0.75


def _chapter_text(node_id: str, node_info: dict) -> str:
    """章节节点 → 用于向量化的文本（标题 + 描述首行）"""
    info = node_info.get(node_id, {})
    desc = (info.get("description") or "").splitlines()[0] if info.get("description") else ""
    return f"{info.get('name', node_id)} {desc}".strip()


def _embed_texts(texts: list[str]) -> list[list[float]] | None:
    """调用 BGE-M3 服务批量向量化（归一化向量，点积即余弦）；服务不可用返回 None"""
    from app.config import settings

    base = (settings.BGE_M3_URL or "").rstrip("/")
    if not base:
        return None
    try:
        import httpx

        # trust_env=False：本机服务调用不得走系统代理（Windows 系统代理会劫持 localhost）
        resp = httpx.post(
            f"{base}/v1/embeddings",
            json={"model": settings.BGE_M3_MODEL_NAME, "input": texts},
            timeout=30.0,
            trust_env=False,
        )
        resp.raise_for_status()
        data = sorted(resp.json()["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in data]
    except Exception as e:
        logger.warning(f"[KG] BGE 服务不可用，语义挂载跳过（将回退基准根章节）: {e}")
        return None


def _dedup_description_parts(old: str, new: str) -> list[str]:
    """新旧描述按行拆分、精确去重（旧行在前）

    追加拼接与 LLM 融合摘要共用同一份去重口径（description_fusion 亦引用此函数）。
    """
    parts: list = []
    for text in (old, new):
        for line in (text or "").splitlines():
            line = line.strip()
            if line and line not in parts:
                parts.append(line)
    return parts


def _merge_descriptions(old: str, new: str, max_parts: int = 6, max_chars: int = 1500) -> str:
    """描述融合：新旧按行拆分、精确去重后拼接（旧行在前）

    防止重复导入同一资料时描述无限膨胀（LightRAG combine-descriptions-dedup 同思路）。
    超过条数/长度上限时截断；会触发截断的候选由 description_fusion 先行 LLM 融合，
    融合失败/未命中时仍回退到本函数的纯追加行为。
    """
    parts = _dedup_description_parts(old, new)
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
            "node_info": {id: {"name", "type", "description", "uid", "aliases"}},
            "edge_keys": {(src, dst, relationship_name), ...},
            "pair_relations": {(src, dst): [{"relationship_name", "description"}, ...]},
        }
    """
    from app.kg_pipeline.queries import _strip_agtype

    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (n:Entity) RETURN n.id, n.name, n.type, n.description, n.uid, n.aliases, "
                "n.primary_section_uid, n.chapter_kind, n.prereq_status",
                "id agtype, name agtype, type agtype, dsc agtype, uid agtype, aliases agtype, "
                "primary_section_uid agtype, chapter_kind agtype, prereq_status agtype",
            )
            node_info: Dict[str, dict] = {}
            for row in cur.fetchall():
                nid = _strip_agtype(row[0])
                raw_aliases = _strip_agtype(row[5])
                try:
                    aliases = json.loads(raw_aliases) if raw_aliases else []
                except (TypeError, ValueError):
                    aliases = []
                node_info[nid] = {
                    "name": _strip_agtype(row[1]) or nid,
                    "type": _strip_agtype(row[2]) or "Concept",
                    "description": _strip_agtype(row[3]) or "",
                    "uid": _strip_agtype(row[4]) or None,
                    "aliases": aliases if isinstance(aliases, list) else [],
                    "primary_section_uid": _strip_agtype(row[6]) or None,
                    "chapter_kind": _strip_agtype(row[7]) or None,
                    "prereq_status": _strip_agtype(row[8]) or None,
                }
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                "RETURN a.id, b.id, r.relationship_name, r.relations, "
                "r.edge_uid, r.source_chunk_id, r.evidence_text, r.evidence_span, "
                "r.confidence, r.review_status, r.layer, r.relation_version",
                "src agtype, tgt agtype, rel agtype, relations agtype, "
                "edge_uid agtype, chunk_id agtype, evidence_text agtype, evidence_span agtype, "
                "confidence agtype, review_status agtype, layer agtype, relation_version agtype",
            )
            edge_keys: Set[Tuple[str, str, str]] = set()
            pair_relations: Dict[Tuple[str, str], list] = {}
            for row in cur.fetchall():
                src = _strip_agtype(row[0])
                dst = _strip_agtype(row[1])
                rel = _strip_agtype(row[2]) or "related_to"
                base_contract = {
                    "edge_uid": _strip_agtype(row[4]) or None,
                    "source_chunk_id": _strip_agtype(row[5]) or None,
                    "evidence_text": _strip_agtype(row[6]) or None,
                    "evidence_span": _strip_agtype(row[7]) or None,
                    "confidence": _strip_agtype(row[8]) or None,
                    "review_status": _strip_agtype(row[9]) or None,
                    "layer": _strip_agtype(row[10]) or None,
                    "relation_version": _strip_agtype(row[11]) or None,
                }
                relations = [
                    {**base_contract, **relation}
                    for relation in relations_of({
                        "relationship_name": rel,
                        "relations": _strip_agtype(row[3]),
                        **base_contract,
                    })
                ]
                for relation in relations:
                    edge_keys.add((src, dst, relation["relationship_name"]))
                pair_relations[(src, dst)] = merge_relation_lists(
                    pair_relations.get((src, dst), []), relations
                )
            return {
                "node_info": node_info,
                "edge_keys": edge_keys,
                "pair_relations": pair_relations,
            }
    finally:
        conn.close()


def resolve_alias_hits(graph: nx.DiGraph, snapshot: dict) -> Dict[str, str]:
    """别名命中解析：待并入图中"基准图没有同名节点、但命中基准节点别名"的部分

    Returns:
        {待并入节点id: 基准图节点id}

    纪律（AGENTS.md 红线 6）：归一化一律走 normalize_name——别名键在回写时按
    normalize_name 归一存储，本函数读取时同样先 normalize 再查表，不引入第二套
    归一化逻辑。
    """
    from app.kg_pipeline.pruning import normalize_name

    node_info: dict = snapshot.get("node_info", {})
    alias_index: Dict[str, str] = {}
    for canonical_id, info in node_info.items():
        for alias in info.get("aliases") or []:
            key = normalize_name(alias)
            if key and key not in alias_index:
                alias_index[key] = canonical_id
    resolved: Dict[str, str] = {}
    for node_id in graph.nodes:
        if node_id in node_info:
            continue
        hit = alias_index.get(normalize_name(node_id))
        if hit and hit != node_id:
            resolved[node_id] = hit
    return resolved


def resolve_user_alias_merges(graph: nx.DiGraph, snapshot: dict, pairs: list) -> tuple[Dict[str, str], list[str]]:
    """校验用户在合并预览中勾选的"疑似同义"裁决对

    Args:
        pairs: [{"alias": 待并入节点名, "target": 基准图节点名}, ...]

    Returns:
        ({待并入节点id: 基准图节点id}, [被忽略的非法对描述])
    """
    from app.kg_pipeline.pruning import normalize_name

    node_info: dict = snapshot.get("node_info", {})
    target_index: Dict[str, str] = {}
    for cid, info in node_info.items():
        target_index.setdefault(normalize_name(info.get("name") or cid), cid)
        target_index.setdefault(cid, cid)

    graph_by_key: Dict[str, str] = {}
    for node_id in graph.nodes:
        graph_by_key.setdefault(normalize_name(node_id), node_id)

    alias_map: Dict[str, str] = {}
    ignored: list[str] = []
    for pair in pairs or []:
        alias_name = (pair.get("alias") or "").strip()
        target_name = (pair.get("target") or "").strip()
        alias_id = graph_by_key.get(normalize_name(alias_name))
        target_id = target_index.get(normalize_name(target_name))
        if not alias_id or not target_id or alias_id == target_id:
            ignored.append(f"{alias_name}→{target_name}")
            continue
        alias_map[alias_id] = target_id
    return alias_map, ignored


def _node_vector_text(node_id: str, attrs: dict) -> str:
    """节点 → 用于相似度比较的文本（名字 + 描述首行）"""
    desc = (attrs.get("description") or "").splitlines()[0] if attrs.get("description") else ""
    return f"{attrs.get('name', node_id)} {desc}".strip()


def _types_compatible(new_type: str | None, base_type: str | None) -> bool:
    """建议的类型一致约束（2026-10-11 复验反馈）：类型不一致不产出并入建议。

    实测错配：Chapter 章节"结点的层次与树的深度"被建议并入 Concept"树的深度"
    （0.81）——章节并入知识点会让章节子树挂到知识点下，破坏章节树结构。
    类型缺失（存量旧数据）不设限，交给相似度与人工裁决。
    """
    if not new_type or not base_type:
        return True
    return new_type == base_type


def suggest_vector_matches(graph: nx.DiGraph, snapshot: dict, unmatched_ids: list) -> Dict[str, tuple]:
    """为待新建节点找疑似同义的基准节点（BGE 余弦 top-1，类型一致约束内择优）

    只产出预览建议，不自动合并——同名不同义（"B树" vs "B+树"）相似度天然偏高，
    自动合并会踩 E12 错融风险，裁决权留给用户（勾选后经 confirm 回写别名）。
    top-1 在类型一致的候选中选取（跨类型不建建议，而非选全局 top-1 再否决）。

    Returns:
        {待新建节点id: (基准图节点id, 相似度)}；BGE 不可用时返回空。
    """
    node_info: dict = snapshot.get("node_info", {})
    if not unmatched_ids or not node_info:
        return {}
    incoming = [(nid, graph.nodes[nid]) for nid in unmatched_ids]
    canonical = list(node_info.items())
    embeddings = _embed_texts(
        [_node_vector_text(nid, attrs) for nid, attrs in incoming]
        + [_node_vector_text(cid, info or {}) for cid, info in canonical]
    )
    if not embeddings:
        return {}
    inc_vecs = embeddings[: len(incoming)]
    can_vecs = embeddings[len(incoming):]
    suggestions: Dict[str, tuple] = {}
    for (nid, attrs), ivec in zip(incoming, inc_vecs):
        new_type = attrs.get("type")
        best_id, best_sim = None, -1.0
        for (cid, info), cvec in zip(canonical, can_vecs):
            if not _types_compatible(new_type, (info or {}).get("type")):
                continue
            sim = sum(a * b for a, b in zip(ivec, cvec))
            if sim > best_sim:
                best_id, best_sim = cid, sim
        if best_id and best_sim >= ALIAS_SUGGEST_SIM_THRESHOLD:
            suggestions[nid] = (best_id, best_sim)
    return suggestions


def compute_append_plan(graph: nx.DiGraph, snapshot: dict, suggest: bool = True) -> dict:
    """用快照与待并入图做差集，生成合并预览（不落库）

    match_type：exact 同名合并 / alias 别名命中合并（此前裁决回写的别名自动并入
    规范节点）；待新建节点与基准节点向量相似度超阈值时附 suggest_name /
    suggest_similarity，供预览页勾选"并入已有"做人工裁决。
    """
    node_info: dict = snapshot.get("node_info", {})
    edge_keys: set = snapshot.get("edge_keys", set())
    alias_hits = resolve_alias_hits(graph, snapshot)

    new_nodes, merge_nodes = [], []
    unmatched_ids: list = []
    for node_id, attrs in graph.nodes(data=True):
        entry = {
            "name": attrs.get("name", node_id),
            "type": attrs.get("type", "Concept"),
            "description": (attrs.get("description", "") or "")[:60],
        }
        if node_id in node_info:
            entry["match_type"] = "exact"
            entry["existing_type"] = node_info[node_id].get("type")
            merge_nodes.append(entry)
        elif node_id in alias_hits:
            canonical = node_info.get(alias_hits[node_id], {})
            entry["match_type"] = "alias"
            entry["canonical_name"] = canonical.get("name") or alias_hits[node_id]
            entry["existing_type"] = canonical.get("type")
            merge_nodes.append(entry)
        else:
            unmatched_ids.append(node_id)
            new_nodes.append(entry)

    if suggest and unmatched_ids:
        suggestions = suggest_vector_matches(graph, snapshot, unmatched_ids)
        for node_id, entry in zip(unmatched_ids, new_nodes):
            hit = suggestions.get(node_id)
            if hit:
                canonical_id, sim = hit
                base_name = node_info[canonical_id].get("name") or canonical_id
                entry["suggest_name"] = base_name
                entry["suggest_similarity"] = round(float(sim), 2)
                # 默认并入三重门槛：类型一致（建议源头已保证）+ 相似度足够高 + 名字互含。
                # 互含拦"树的度/树的深度"这类字面近义实为易混的高分错配；
                # 不满足仍展示建议，只是前端不默认勾选。
                entry["suggest_default"] = (
                    sim >= ALIAS_DEFAULT_MERGE_SIM_THRESHOLD
                    and (entry["name"] in base_name or base_name in entry["name"])
                )

    new_edges = skipped_edges = 0
    for src, dst, attrs in graph.edges(data=True):
        for relation in relations_of(attrs):
            if (src, dst, relation["relationship_name"]) in edge_keys:
                skipped_edges += 1
            else:
                new_edges += 1

    return {
        "new_nodes": new_nodes,
        "merge_nodes": merge_nodes,
        "new_edges": new_edges,
        "merge_edges": skipped_edges,
    }


def drop_excluded_nodes(graph: nx.DiGraph, excluded_names: list[str] | set[str]) -> int:
    """按名字剔除预览中用户删除的节点（2026-10-11 用户反馈"预览可删除节点"）。

    在 confirm 落库前从内存图移除——关联边随 NetworkX 语义一并丢弃，
    下游别名解析/收编拦截/切片实体标注天然不见这些节点。名字在图内可能对应
    多个节点 id（历史合并产物），全部剔除；未命中的名字忽略（不报错）。
    返回实际剔除的节点数（随 confirm 响应透出，前端完成面板明牌）。
    """
    wanted = {n for n in (excluded_names or []) if n}
    if not wanted:
        return 0
    remove_ids = [
        nid for nid, attrs in graph.nodes(data=True)
        if attrs.get("name", nid) in wanted
    ]
    if remove_ids:
        graph.remove_nodes_from(remove_ids)
    return len(remove_ids)


def write_append(
    storage: AgeStorage,
    graph: nx.DiGraph,
    snapshot: dict,
    fused_descriptions: dict | None = None,
    alias_map: dict | None = None,
) -> dict:
    """追加式写入：节点 MERGE 且描述去重追加，边按 (src, dst, 关系名) 去重

    Args:
        fused_descriptions: {节点id: LLM 融合描述}——命中节点用融合结果替代
            纯追加拼接（description_fusion 产出），未命中节点行为不变。
        alias_map: {待并入节点id: 基准图节点id}——别名合并重定向（自动命中 +
            用户裁决），别名回写到基准节点的 n.aliases（JSON 字符串属性），
            下次合并同名变体时经 resolve_alias_hits 自动并入。

    Returns:
        {"created", "merged", "edges_created", "edges_skipped", "aliases_written"}
    """
    node_info: dict = snapshot.get("node_info", {})
    edge_keys: set = set(snapshot.get("edge_keys", set()))
    pair_relations: Dict[Tuple[str, str], list] = {
        pair: list(relations) for pair, relations in snapshot.get("pair_relations", {}).items()
    }
    fused_map = fused_descriptions or {}
    combined: Dict[str, str] = {**resolve_alias_hits(graph, snapshot), **(alias_map or {})}
    # 合并前的基准节点集合：跨章收编拦截的判定基准（节点循环会往 node_info 里加新节点）
    baseline_node_ids: Set[str] = set(node_info.keys())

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
    annexation_blocked = 0
    created_chapter_ids: list = []
    alias_writeback: Dict[str, list] = {}
    try:
        with conn.cursor() as cur:
            cur.execute("LOAD 'age';")
            cur.execute("SET search_path TO ag_catalog, public;")

            for node_id, attrs in graph.nodes(data=True):
                name = attrs.get("name", node_id)
                ntype = attrs.get("type", "Concept")
                desc = attrs.get("description", "")
                # 别名合并：待并入节点重定向到基准图规范节点（身份延续）
                effective_id = combined.get(node_id, node_id)
                # 稳定 UID：已有节点以基准图 uid 为准（身份延续），新节点取内存图 uid 或就地生成
                node_uid = str(uuid.uuid4())

                if effective_id in node_info:
                    # 已有节点：类型与 uid 以基准图为准，描述优先用 LLM 融合摘要，否则去重追加
                    merged += 1
                    old = node_info[effective_id]
                    fused = fused_map.get(node_id)
                    final_desc = (
                        fused if fused
                        else _merge_descriptions(old.get("description", ""), desc)
                    )
                    final_name = old.get("name") or name
                    final_type = old.get("type") or ntype
                    final_uid = old.get("uid") or node_uid
                    final_psuid = old.get("primary_section_uid") or attrs.get("primary_section_uid") or ""
                    final_ckind = old.get("chapter_kind") or attrs.get("chapter_kind") or ""
                    final_prereq = old.get("prereq_status") or attrs.get("prereq_status") or ""
                    node_info[effective_id]["description"] = final_desc
                    node_info[effective_id]["uid"] = final_uid
                    node_info[effective_id]["primary_section_uid"] = final_psuid or None
                    node_info[effective_id]["chapter_kind"] = final_ckind or None
                    node_info[effective_id]["prereq_status"] = final_prereq or None
                    if effective_id != node_id:
                        alias_writeback.setdefault(effective_id, [])
                        if name not in alias_writeback[effective_id]:
                            alias_writeback[effective_id].append(name)
                else:
                    created += 1
                    final_name, final_type, final_desc = name, ntype, desc
                    final_uid = attrs.get("uid") or node_uid
                    final_psuid = attrs.get("primary_section_uid") or ""
                    final_ckind = attrs.get("chapter_kind") or ""
                    final_prereq = attrs.get("prereq_status") or ""
                    node_info[effective_id] = {
                        "name": final_name, "type": final_type,
                        "description": final_desc, "uid": final_uid,
                        "primary_section_uid": final_psuid or None,
                        "chapter_kind": final_ckind or None,
                        "prereq_status": final_prereq or None,
                    }
                    if final_type == "Chapter":
                        created_chapter_ids.append(effective_id)

                execute_cypher(
                    cur, storage._graph_name,
                    "MERGE (n:Entity {id: $id}) "
                    "SET n.name = $name, n.type = $ntype, "
                    "n.description = $desc, n.uid = $uid, "
                    "n.primary_section_uid = $psuid, n.chapter_kind = $ckind, "
                    "n.prereq_status = $prereq_status",
                    "n agtype",
                    {"id": effective_id, "name": final_name or "",
                     "ntype": final_type or "", "desc": final_desc or "",
                     "uid": final_uid or "", "psuid": final_psuid or "",
                     "ckind": final_ckind or "", "prereq_status": final_prereq or ""},
                )

            # 别名回写：裁决/命中的别名追加到基准节点 n.aliases（JSON 字符串，读取时解析），
            # 下次合并同名变体时 resolve_alias_hits 自动并入规范节点
            aliases_written = 0
            for canonical_id, names in alias_writeback.items():
                existing_aliases = node_info.get(canonical_id, {}).get("aliases") or []
                merged_aliases = list(existing_aliases)
                for nm in names:
                    if nm not in merged_aliases:
                        merged_aliases.append(nm)
                if merged_aliases == existing_aliases:
                    continue
                execute_cypher(
                    cur, storage._graph_name,
                    "MATCH (n:Entity {id: $cid}) SET n.aliases = $aliases",
                    "n agtype",
                    {"cid": canonical_id,
                     "aliases": json.dumps(merged_aliases, ensure_ascii=False)},
                )
                node_info[canonical_id]["aliases"] = merged_aliases
                aliases_written += len(merged_aliases) - len(existing_aliases)
            if aliases_written:
                logger.info(f"[KG] Append write: wrote {aliases_written} alias(es) back to base nodes")

            for src, dst, attrs in graph.edges(data=True):
                # 别名重定向：边的端点先换算到基准图规范节点，再判重
                src = combined.get(src, src)
                dst = combined.get(dst, dst)
                relations = relations_of(attrs)
                if src == dst:
                    # 自环边会破坏前端章节层级与掌握度层级建树（递归爆栈），
                    # 主建图路径在 pipeline 写库前剔除，追加合并路径在此处同规格兜底
                    logger.warning(f"[KG] Append write: skipped self-loop edge {src} -> {dst}")
                    edges_skipped += len(relations)
                    continue
                existing = pair_relations.get((src, dst), [])
                existing_names = {item["relationship_name"] for item in existing}
                incoming = []
                for relation in relations:
                    rel_name = relation["relationship_name"]
                    relation = {
                        **relation,
                        **contract_fields(
                            graph_name=storage._graph_name,
                            source=src,
                            target=dst,
                            relation=rel_name,
                            source_chunk_id=relation.get("source_chunk_id"),
                            evidence_text=relation.get("evidence_text"),
                            evidence_span=relation.get("evidence_span"),
                            confidence=relation.get("confidence"),
                            review_status=relation.get("review_status"),
                            layer=relation.get("layer"),
                            relation_version=relation.get("relation_version"),
                            edge_uid=relation.get("edge_uid"),
                        ),
                    }
                    # 跨章收编拦截（2026-10-09，题库章节污染治理）：笔记章节对基准图
                    # 已有节点的"包含"边会把已有知识点收编进笔记章节子树——该知识点在
                    # 基准章节树中本有归属，收编会让题库/复习路径按章子树并集归属时
                    # 跨章同现（实测：笔记"二叉树的退化"收编第2章"链表"，链表题混进
                    # 树章模块）。规则：章节树的"包含"边只由基准建图与章节挂载维护，
                    # 笔记对已有知识点用"使用/应用"等引用语义边不受限；新知识点不受限。
                    if (
                        rel_name == "包含"
                        and dst in baseline_node_ids
                        and node_info.get(src, {}).get("type") == "Chapter"
                    ):
                        logger.info(
                            f"[KG] Append write: blocked chapter annexation edge "
                            f"{src} -[包含]-> {dst}（已有节点不被笔记章节收编）"
                        )
                        annexation_blocked += 1
                        continue
                    if rel_name in existing_names:
                        continue
                    incoming.append(relation)
                if not incoming:
                    edges_skipped += len(relations)
                    continue
                merged_relations = merge_relation_lists(existing, incoming)
                if existing:
                    # 端点已有边：只补关系，不改主关系，避免旧消费方行为漂移。
                    execute_cypher(
                        cur, storage._graph_name,
                        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                        "SET r.relations = $relations",
                        "r agtype",
                        {"src": src, "dst": dst,
                         "relations": relations_json({"relations": merged_relations})},
                    )
                else:
                    primary = merged_relations[0]
                    execute_cypher(
                        cur, storage._graph_name,
                        "MATCH (a:Entity {id: $src}) "
                        "MATCH (b:Entity {id: $dst}) "
                        "CREATE (a)-[r:RELATION {relationship_name: $rel, description: $desc, "
                        "relations: $relations, edge_uid: $edge_uid, source_chunk_id: $chunk_id, "
                        "evidence_text: $evidence_text, evidence_span: $evidence_span, "
                        "confidence: $confidence, review_status: $review_status, layer: $layer, "
                        "relation_version: $relation_version}]->(b)",
                        "r agtype",
                        {"src": src, "dst": dst,
                         "rel": primary["relationship_name"],
                         "desc": primary["description"] or "",
                         "relations": relations_json({"relations": merged_relations}),
                         "edge_uid": primary.get("edge_uid") or "",
                         "chunk_id": primary.get("source_chunk_id") or "",
                         "evidence_text": primary.get("evidence_text") or "",
                         "evidence_span": primary.get("evidence_span") or "",
                         "confidence": primary.get("confidence") or "unknown",
                         "review_status": primary.get("review_status") or "draft",
                         "layer": primary.get("layer") or "",
                         "relation_version": primary.get("relation_version") or "1"},
                    )
                for relation in incoming:
                    edge_keys.add((src, dst, relation["relationship_name"]))
                pair_relations[(src, dst)] = merged_relations
                edges_created += len(incoming)

            # 层级兜底：笔记自带章节树与基准章节不同名时，其根因同名合并丢失
            # Chapter 身份或本就无父，会浮为顶层章、与基准结构脱节。
            # 挂载顺序：BGE 语义相似度择优（向量挂载兜底）→ 服务不可用/低于阈值时
            # 退回基准根章节（保证层级连通可钻取）。
            chapters_attached = 0
            semantic_mounted = 0
            if created_chapter_ids:
                anchor = baseline_roots[0] if baseline_roots else None
                chapter_typed = {
                    nid for nid, info in node_info.items() if info.get("type") == "Chapter"
                }
                # 挂载锚点必须为**基准已有章**（快照时刻的 Chapter）——node_info 在节点
                # 写入循环中混入了本次新建章，同批章互挂会造成主章↔子章互包环
                #（2026-10-12 实测：笔记主章"儿子-兄弟表示法实例"被 BGE 挂到同批
                # 子章"儿子-兄弟表示法"下，互包环令前端章归组递归失控卡死渲染）。
                baseline_chapter_typed = {
                    nid for nid in baseline_node_ids
                    if node_info.get(nid, {}).get("type") == "Chapter"
                }
                floating = [
                    nid for nid in created_chapter_ids
                    if not any(
                        rel == "包含" and dst == nid and src in chapter_typed
                        for (src, dst, rel) in edge_keys
                    )
                ]
                if floating and anchor:
                    # 候选父章节 = 基准已有章，排除浮动章节自身（不自挂/不与同批章互挂）
                    candidate_ids = sorted(baseline_chapter_typed - set(floating))
                    mount_map = {nid: anchor for nid in floating}
                    mount_sims: dict = {}
                    embeddings = _embed_texts([
                        _chapter_text(nid, node_info) for nid in candidate_ids + floating
                    ])
                    if embeddings and candidate_ids:
                        cand_vecs = embeddings[: len(candidate_ids)]
                        float_vecs = embeddings[len(candidate_ids):]
                        for fid, fvec in zip(floating, float_vecs):
                            best_id, best_sim = None, -1.0
                            for cid, cvec in zip(candidate_ids, cand_vecs):
                                sim = sum(a * b for a, b in zip(fvec, cvec))
                                if sim > best_sim:
                                    best_id, best_sim = cid, sim
                            if best_id and best_sim >= MOUNT_SIMILARITY_THRESHOLD:
                                mount_map[fid] = best_id
                                mount_sims[fid] = best_sim
                    for fid, target in mount_map.items():
                        if target == anchor:
                            edge_desc = "笔记章节自动归位（语义相似度不足或服务不可用，回退基准根）"
                        else:
                            semantic_mounted += 1
                            edge_desc = f"语义挂载（相似度 {mount_sims.get(fid, 0):.2f}）"
                        execute_cypher(
                            cur, storage._graph_name,
                            "MATCH (a:Entity {id: $src}) "
                            "MATCH (b:Entity {id: $dst}) "
                            "CREATE (a)-[r:RELATION {relationship_name: '包含', description: $desc}]->(b)",
                            "r agtype",
                            {"src": target, "dst": fid, "desc": edge_desc},
                        )
                        edges_created += 1
                        chapters_attached += 1
                if chapters_attached:
                    logger.info(
                        f"[KG] Append write: attached {chapters_attached} floating chapter root(s) "
                        f"(semantic={semantic_mounted}, fallback={chapters_attached - semantic_mounted})"
                    )
    finally:
        conn.close()

    if annexation_blocked:
        logger.info(f"[KG] Append write: blocked {annexation_blocked} chapter annexation edge(s)")
    logger.info(
        f"[KG] Append write: nodes created={created} merged={merged}, "
        f"edges created={edges_created} skipped={edges_skipped}"
    )
    return {
        "created": created,
        "merged": merged,
        "edges_created": edges_created,
        "edges_skipped": edges_skipped,
        "aliases_written": aliases_written,
        "annexation_blocked": annexation_blocked,
    }


def count_graph(storage: AgeStorage) -> Tuple[int, int]:
    """统计当前图的节点数与边数"""
    from app.kg_pipeline.queries import _strip_agtype

    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            execute_cypher(
                cur, storage._graph_name,
                "MATCH (n:Entity) RETURN count(n)",
                "cnt agtype",
            )
            nodes = int(_strip_agtype(cur.fetchone()[0]))
            execute_cypher(
                cur, storage._graph_name,
                "MATCH ()-[r:RELATION]->() RETURN count(r)",
                "cnt agtype",
            )
            edges = int(_strip_agtype(cur.fetchone()[0]))
            return nodes, edges
    finally:
        conn.close()

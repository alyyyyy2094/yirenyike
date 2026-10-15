"""同名异义节点拆分（改善项 6 延伸，2026-10-10）

背景：基准建图期的同名异义合并（如"头结点"同时承载链表语境与线索二叉树语境）
是合并写入层拦不住的（见 docs/plans/一人一课-图谱决策-章节子树收编拦截.md §4）。
本模块提供"分析 → 人工裁决 → 确认制拆分"链路：

- 分析（analyze_split）：读节点全部关联边，按**对端节点的顶层章**聚类成语境簇
  （规则可复算，不引入 LLM——同一概念挂同一章子树，跨章引用即异义信号）；
  连带列出按名挂接的题目与掌握度记录数（默认全部留在保留原名的簇）。
- 确认（confirm_split）：单事务新建拆分节点（挂到来源簇的顶层章）、把裁决簇的
  边逐条重定向到新节点；题目/掌握度不改（保留簇 = 原名 = 既有挂接不受影响）。

纪律：名字归一化不在此处理（节点名原样写入，红线 6 不引入第二套归一化）；
写操作全部经 age_client.execute_cypher 参数化。
"""

import json
import logging
import uuid
from typing import Any, Optional

import redis.asyncio as aioredis
from psycopg.rows import dict_row

from app.config import settings
from app.kg_pipeline.age_client import connect_age, execute_cypher
from app.kg_pipeline.queries import _strip_agtype
from app.kg_pipeline.storage import AgeStorage

logger = logging.getLogger(__name__)

SPLIT_PLAN_TTL = 3600  # 拆分计划缓存（确认制，1 小时内确认）


class NodeSplitError(Exception):
    """拆分分析/执行失败（消息面向调用方明牌）"""


def _fetch_node_edges(cur, graph_name: str, node_name: str) -> dict[str, Any]:
    """读节点属性与全部关联边（对端带 id/name/type）"""
    execute_cypher(
        cur, graph_name,
        "MATCH (n:Entity {name: $name}) RETURN n.id, n.type, n.description, n.uid",
        "id agtype, type agtype, \"desc\" agtype, uid agtype",
        {"name": node_name},
    )
    row = cur.fetchone()
    if row is None:
        raise NodeSplitError(f"节点不存在: {node_name}")
    node = {
        "id": _strip_agtype(row[0]),
        "name": node_name,
        "type": _strip_agtype(row[1]) or "Concept",
        "description": _strip_agtype(row[2]),
        "uid": _strip_agtype(row[3]) or None,
    }

    execute_cypher(
        cur, graph_name,
        "MATCH (a:Entity)-[r]->(n:Entity {name: $name}) "
        "RETURN a.id, a.name, a.type, r.relationship_name, r.description",
        "id agtype, name agtype, type agtype, rel agtype, \"desc\" agtype",
        {"name": node_name},
    )
    in_edges = [
        {"dir": "in", "peer_id": _strip_agtype(r[0]), "peer_name": _strip_agtype(r[1]) or _strip_agtype(r[0]),
         "peer_type": _strip_agtype(r[2]) or "Concept", "rel": _strip_agtype(r[3]) or "related_to",
         "desc": _strip_agtype(r[4])}
        for r in cur.fetchall()
    ]
    execute_cypher(
        cur, graph_name,
        "MATCH (n:Entity {name: $name})-[r]->(b:Entity) "
        "RETURN b.id, b.name, b.type, r.relationship_name, r.description",
        "id agtype, name agtype, type agtype, rel agtype, \"desc\" agtype",
        {"name": node_name},
    )
    out_edges = [
        {"dir": "out", "peer_id": _strip_agtype(r[0]), "peer_name": _strip_agtype(r[1]) or _strip_agtype(r[0]),
         "peer_type": _strip_agtype(r[2]) or "Concept", "rel": _strip_agtype(r[3]) or "related_to",
         "desc": _strip_agtype(r[4])}
        for r in cur.fetchall()
    ]
    node["in_edges"] = in_edges
    node["out_edges"] = out_edges
    return node


def _chapter_ancestry(full_graph: dict) -> tuple[dict[str, list[str]], dict[str, str]]:
    """从全图快照计算 节点id → [沿"包含"链的祖先 Chapter id 序列] 与 id → 顶层章 id

    返回 (ancestors, top_chapter)。多父并集归属（与题库/错题页同口径）：取"包含"
    入边全部上溯路径中最长链；**顶层章对齐题库模块口径**——唯一根章（其下有多个
    Chapter 子节点，如"数据结构"根章）自动展开，顶层取根章的直接子章。
    """
    nodes = {n["id"]: n for n in full_graph.get("nodes", [])}
    parents: dict[str, list[str]] = {}
    for e in full_graph.get("edges", []):
        if e.get("relationship_name") != "包含":
            continue
        src, dst = e.get("source"), e.get("target")
        if src in nodes and dst in nodes:
            parents.setdefault(dst, []).append(src)

    ancestors: dict[str, Optional[list[str]]] = {}

    def _walk(nid: str, chain: list[str]) -> list[str]:
        cached = ancestors.get(nid)
        if cached is not None:
            return cached
        if nid in ancestors:
            return []  # 递归中再次访问（环上）——按短链处理防死循环
        node = nodes.get(nid)
        if node is None:
            ancestors[nid] = []
            return []
        ancestors[nid] = None  # 递归中占位（防环：环上重复访问按短链处理）
        pars = [p for p in parents.get(nid, []) if p not in chain]
        if not pars:
            ancestors[nid] = [nid] if node.get("type") == "Chapter" else []
        else:
            best: list[str] = []
            for p in pars:
                up = _walk(p, chain + [nid])
                if len(up) > len(best):
                    best = up
            ancestors[nid] = best + [nid]
        return ancestors[nid]

    for nid in nodes:
        _walk(nid, [])

    # 根章判定：无父且 Chapter 子节点数 > 1（纯目录根，题库模块会将其展开为子章）
    chapter_children: dict[str, int] = {}
    for dst, pars in parents.items():
        for src in pars:
            chapter_children[src] = chapter_children.get(src, 0) + 1
    expanded_roots = {
        nid for nid, node in nodes.items()
        if node.get("type") == "Chapter"
        and not parents.get(nid)
        and chapter_children.get(nid, 0) > 1
    }

    top: dict[str, str] = {}
    for nid, chain in ancestors.items():
        if not chain:
            top[nid] = ""
        elif len(chain) >= 2 and chain[0] in expanded_roots:
            top[nid] = chain[1]
        else:
            top[nid] = chain[0]
    return {k: v for k, v in ancestors.items()}, top


def _fetch_questions(node_name: str) -> dict[str, Any]:
    """按名挂接的题目清单与掌握度记录数（默认全部留在保留原名的簇，仅列给人工裁决）"""
    from app.account_scope import current_student
    conn = connect_age()
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT question_id, question_type, question_description "
                "FROM questions WHERE kg_node_name = %s AND (is_public=true OR owner_id=%s) ORDER BY question_id",
                (node_name, current_student.get()),
            )
            questions = [
                {"id": r["question_id"], "type": r["question_type"],
                 "stem": (r["question_description"] or "")[:80]}
                for r in cur.fetchall()
            ]
            cur.execute(
                "SELECT COUNT(*) AS n FROM student_knowledge_mastery WHERE kg_node_name = %s AND stu_id=%s",
                (node_name, current_student.get()),
            )
            mastery_count = cur.fetchone()["n"]
        return {"questions": questions, "mastery_count": mastery_count}
    finally:
        conn.close()


def _cluster_senses(node: dict, top_chapter: dict[str, str], nodes_by_id: dict[str, dict]) -> list[dict]:
    """按对端顶层章把关联边聚成语境簇（边数降序 + 建议拆分名）"""
    senses: dict[str, dict[str, Any]] = {}
    for edge in node["in_edges"] + node["out_edges"]:
        chapter_id = top_chapter.get(edge["peer_id"], "")
        chapter_name = nodes_by_id.get(chapter_id, {}).get("name", "未挂接")
        key = chapter_id or "未挂接"
        sense = senses.setdefault(key, {"chapter_id": chapter_id, "chapter_name": chapter_name, "edges": []})
        edge["peer_top_chapter"] = chapter_name
        sense["edges"].append(edge)

    sense_list = sorted(senses.values(), key=lambda s: -len(s["edges"]))
    for sense in sense_list:
        # 建议名：取簇内第一个非"包含"关系的对端名（语义引用方更能代表该语境），否则第一个对端名
        peer = next((e["peer_name"] for e in sense["edges"] if e["rel"] != "包含"), None) \
            or (sense["edges"][0]["peer_name"] if sense["edges"] else "")
        sense["suggested_new_name"] = f"{node['name']}·{peer}" if peer else node["name"]
    return sense_list


def analyze_split(graph_name: str, node_name: str) -> dict[str, Any]:
    """分析同名异义：按对端顶层章聚成语境簇，产出拆分计划（不落库）"""
    storage = AgeStorage(graph_name=graph_name)
    if not storage._graph_name:
        raise NodeSplitError("没有可用的图谱")
    conn = storage._get_conn()
    try:
        with conn.cursor() as cur:
            node = _fetch_node_edges(cur, storage._graph_name, node_name)
            full = get_full_graph_snapshot(storage._graph_name)
    finally:
        conn.close()

    _, top_chapter = _chapter_ancestry(full)
    nodes_by_id = {n["id"]: n for n in full.get("nodes", [])}
    sense_list = _cluster_senses(node, top_chapter, nodes_by_id)

    questions_info = _fetch_questions(node_name)
    splittable = len(sense_list) >= 2
    return {
        "graph_name": storage._graph_name,
        "node": {k: node[k] for k in ("id", "name", "type", "description", "uid")},
        "splittable": splittable,
        "reason": "" if splittable else "全部关联边都属于同一章语境，无同名异义信号",
        "senses": sense_list,
        **questions_info,
        "edge_total": len(node["in_edges"]) + len(node["out_edges"]),
    }


def get_full_graph_snapshot(graph_name: str) -> dict:
    """全图快照（章归属计算用）"""
    from app.kg_pipeline.queries import get_full_graph
    return get_full_graph(graph_name)


async def cache_split_plan(plan: dict) -> str:
    """计划缓存 Redis（确认制），返回 task_id"""
    task_id = uuid.uuid4().hex[:16]
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        await r.set(f"kg:split:{task_id}", json.dumps(plan, ensure_ascii=False), ex=SPLIT_PLAN_TTL)
    finally:
        await r.aclose()
    return task_id


async def load_split_plan(task_id: str) -> dict:
    r = aioredis.from_url(settings.REDIS_URL)
    try:
        raw = await r.get(f"kg:split:{task_id}")
    finally:
        await r.aclose()
    if raw is None:
        raise NodeSplitError("拆分计划不存在或已过期（有效期 1 小时）")
    return json.loads(raw)


def confirm_split(plan: dict, sense_index: int, new_name: str) -> dict:
    """确认拆分：单事务新建节点 + 把裁决簇的边重定向到新节点

    题目/掌握度按名挂接且全部留在保留原名的节点——既有挂接零影响。
    """
    node = plan["node"]
    senses = plan["senses"]
    if not (0 <= sense_index < len(senses)):
        raise NodeSplitError(f"sense_index 越界: {sense_index}")
    sense = senses[sense_index]
    new_name = (new_name or "").strip()
    if not new_name:
        raise NodeSplitError("新节点名不能为空")
    if new_name == node["name"]:
        raise NodeSplitError("新节点名不能与原名相同")

    conn = connect_age()
    conn.autocommit = False
    moved = 0
    try:
        with conn.cursor() as cur:
            # 重名防御
            execute_cypher(
                cur, plan["graph_name"],
                "MATCH (n:Entity {name: $name}) RETURN n.id",
                "id agtype",
                {"name": new_name},
            )
            if cur.fetchone() is not None:
                raise NodeSplitError(f"目标名已存在: {new_name}")

            new_id = str(uuid.uuid4())
            new_uid = str(uuid.uuid4())
            execute_cypher(
                cur, plan["graph_name"],
                "CREATE (n:Entity {id: $id, name: $name, type: $type, description: $desc, uid: $uid}) "
                "RETURN n.id",
                "id agtype",
                {"id": new_id, "name": new_name, "type": node["type"],
                 "desc": f"{node['name']}在{sense['chapter_name']}语境下的独立概念（同名异义拆分）",
                 "uid": new_uid},
            )
            cur.fetchone()

            # 挂到该语境簇的顶层章（树外簇则挂根章；无章可挂则跳过挂载）
            chapter_id = sense.get("chapter_id")
            if chapter_id:
                execute_cypher(
                    cur, plan["graph_name"],
                    "MATCH (c:Entity {id: $cid}) MATCH (n:Entity {id: $nid}) "
                    "CREATE (c)-[r:RELATION {relationship_name: '包含', description: '同名异义拆分挂载'}]->(n)",
                    "r agtype",
                    {"cid": chapter_id, "nid": new_id},
                )
                cur.fetchone()

            for edge in sense["edges"]:
                if edge["dir"] == "in":
                    execute_cypher(
                        cur, plan["graph_name"],
                        "MATCH (a:Entity {id: $src})-[r:RELATION]->(old:Entity {id: $old}) DELETE r",
                        "v agtype",
                        {"src": edge["peer_id"], "old": node["id"]},
                    )
                    cur.fetchone()
                    execute_cypher(
                        cur, plan["graph_name"],
                        "MATCH (a:Entity {id: $src}) MATCH (n:Entity {id: $nid}) "
                        "CREATE (a)-[r:RELATION {relationship_name: $rel, description: $desc}]->(n)",
                        "r agtype",
                        {"src": edge["peer_id"], "nid": new_id, "rel": edge["rel"], "desc": edge["desc"]},
                    )
                else:
                    execute_cypher(
                        cur, plan["graph_name"],
                        "MATCH (old:Entity {id: $old})-[r:RELATION]->(b:Entity {id: $dst}) DELETE r",
                        "v agtype",
                        {"old": node["id"], "dst": edge["peer_id"]},
                    )
                    cur.fetchone()
                    execute_cypher(
                        cur, plan["graph_name"],
                        "MATCH (n:Entity {id: $nid}) MATCH (b:Entity {id: $dst}) "
                        "CREATE (n)-[r:RELATION {relationship_name: $rel, description: $desc}]->(b)",
                        "r agtype",
                        {"nid": new_id, "dst": edge["peer_id"], "rel": edge["rel"], "desc": edge["desc"]},
                    )
                cur.fetchone()
                moved += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    logger.info(
        "[KG] node split: '%s' -> new '%s' (%s), moved %d edge(s)",
        node["name"], new_name, sense["chapter_name"], moved,
    )
    return {
        "new_node_id": new_id,
        "new_uid": new_uid,
        "new_name": new_name,
        "chapter_name": sense["chapter_name"],
        "moved_edges": moved,
        "questions_kept": len(plan.get("questions", [])),
    }

"""按子 Agent/人工复核结果修正 AGE 关系边（默认 dry-run）。

输入 JSON 是逐条决策数组；每条至少包含：
    source, target, relation, decision
decision ∈ keep / fix_evidence / fix_relation / fix_direction / fix_target / delete / uncertain
fix_* 可带 new_relation / new_source / new_target / evidence_chunk_id / evidence_quote /
confidence / reason。

安全边界：
- 默认 dry-run；``--apply`` 才写 AGE；
- 写入前逐字核对 evidence_quote 是 chunk 原文子串，失败即中止；
- 同一对端点的多条关系仍保存在一条 AGE 边的 ``relations`` JSON 中；
- 删除只删指定关系；关系删空才删整条 AGE 边；
- 输出 before/after 日志，便于回滚。

用法：
    python scripts/archive/apply_edge_review.py --data ../tmp/edge-review.json
    python scripts/archive/apply_edge_review.py --data ../tmp/edge-review.json --apply --json-out ../tmp/apply.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.edge_contract import contract_fields  # noqa: E402
from app.kg_pipeline.edge_relations import relation_entry, relations_of  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.relation_specs import RELATION_SPECS  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402

DECISIONS = {"keep", "fix_evidence", "fix_relation", "fix_direction", "fix_target", "delete", "uncertain"}
EVIDENCE_FIELDS = ("source_chunk_id", "evidence_text", "evidence_span", "confidence",
                   "review_status", "relation_version")


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _edge_pairs(data: dict[str, Any]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """把读口边按端点对聚合，并保留 relations 的扩展字段。"""
    pairs: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for edge in data.get("edges") or []:
        source = _text(edge.get("source"))
        target = _text(edge.get("target"))
        if not source or not target:
            continue
        rels = relations_of(edge)
        for rel in rels:
            for field in EVIDENCE_FIELDS + ("description",):
                if rel.get(field) in (None, "") and edge.get(field) not in (None, ""):
                    rel[field] = edge.get(field)
        pair_rels = pairs.setdefault((source, target), [])
        # 旧图可能同一端点对存在多条物理 AGE 边；按关系名合并，不能整对覆盖。
        for rel in rels:
            if not any(_text(item.get("relationship_name")) == _text(rel.get("relationship_name"))
                       for item in pair_rels):
                pair_rels.append(rel)
    return pairs


def _find(pair_rels: list[dict[str, Any]], relation: str) -> dict[str, Any] | None:
    for rel in pair_rels:
        if _text(rel.get("relationship_name")) == relation:
            return rel
    return None


def _chunk_text(cur, chunk_id: int) -> str:
    cur.execute(
        "SELECT chunk_text FROM document_chunks WHERE id = %s",
        (chunk_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise ValueError(f"chunk {chunk_id} 不存在")
    return str(row[0])


def _validate_decision(node_ids: set[str], decision: dict[str, Any], cur) -> None:
    source = _text(decision.get("source"))
    target = _text(decision.get("target"))
    relation = _text(decision.get("relation"))
    kind = _text(decision.get("decision"))
    if kind not in DECISIONS:
        raise ValueError(f"非法 decision: {kind}")
    if source not in node_ids or target not in node_ids:
        raise ValueError(f"端点不存在: {source} --{relation}--> {target}")
    if not relation:
        raise ValueError("缺少 relation")
    new_relation = _text(decision.get("new_relation"))
    if kind == "fix_relation" and new_relation not in RELATION_SPECS:
        raise ValueError(f"new_relation 未登记: {new_relation}")
    new_source = _text(decision.get("new_source"))
    new_target = _text(decision.get("new_target"))
    if kind in {"fix_relation", "fix_direction", "fix_target"}:
        if new_source and new_source not in node_ids:
            raise ValueError(f"new_source 不存在: {new_source}")
        if new_target and new_target not in node_ids:
            raise ValueError(f"new_target 不存在: {new_target}")
    chunk_id = decision.get("evidence_chunk_id")
    if isinstance(chunk_id, str) and chunk_id.isdigit():
        chunk_id = int(chunk_id)
    quote = _text(decision.get("evidence_quote"))
    # keep/uncertain/delete 不写证据；只有 fix_* 需要校验引文。
    if quote and kind in {"fix_evidence", "fix_relation", "fix_direction", "fix_target"}:
        if not isinstance(chunk_id, int):
            raise ValueError(f"evidence_quote 缺少 chunk_id: {source} --{relation}--> {target}")
        if quote not in _chunk_text(cur, chunk_id):
            raise ValueError(f"evidence_quote 不是 chunk {chunk_id} 的逐字子串")


def _apply_one(pairs, decision: dict[str, Any], graph_name: str) -> tuple[tuple[str, str], list[str]]:
    source = _text(decision.get("source"))
    target = _text(decision.get("target"))
    relation = _text(decision.get("relation"))
    kind = _text(decision.get("decision"))
    touched: list[str] = []
    key = (source, target)
    rels = pairs.setdefault(key, [])
    if kind in {"keep", "uncertain"}:
        return key, []

    old = _find(rels, relation)
    if old is None:
        raise ValueError(f"图中找不到关系: {source} --{relation}--> {target}")

    if kind == "delete":
        rels.remove(old)
        touched.append(key[0] + "|" + key[1])
        return key, touched

    quote = _text(decision.get("evidence_quote"))
    evidence = {
        "source_chunk_id": str(decision.get("evidence_chunk_id") or old.get("source_chunk_id") or ""),
        "evidence_text": quote or _text(old.get("evidence_text")),
        "evidence_span": _text(old.get("evidence_span")),
        "confidence": _text(decision.get("confidence")) or _text(old.get("confidence")) or "high",
        # 没有逐字引文的语义修正只能保持 draft，不得因“子 Agent 看过”冒充 fact。
        "review_status": (_text(decision.get("review_status"))
                          or ("reviewed" if quote else "draft")),
        "relation_version": _text(old.get("relation_version")) or "1",
    }

    if kind == "fix_evidence":
        old.update(evidence)
        touched.append(key[0] + "|" + key[1])
        return key, touched

    new_source = _text(decision.get("new_source")) or source
    new_target = _text(decision.get("new_target")) or target
    if kind == "fix_relation" and (new_source, new_target) == (source, target):
        old.update(evidence)
        old["relationship_name"] = _text(decision.get("new_relation"))
        touched.append(key[0] + "|" + key[1])
        return key, touched

    # fix_relation 带端点迁移 / fix_direction / fix_target：从旧端点移除，再挂到新端点
    rels.remove(old)
    if kind == "fix_direction":
        new_source, new_target = target, source
    new_key = (new_source, new_target)
    new_rels = pairs.setdefault(new_key, [])
    moved = relation_entry(
        _text(decision.get("new_relation")) or relation,
        old.get("description", ""),
        **{**evidence, "edge_uid": ""},
    )
    existing = _find(new_rels, moved["relationship_name"])
    if existing is None:
        new_rels.append(moved)
    else:
        existing.update({k: v for k, v in moved.items() if k != "relationship_name"})
    touched.extend([key[0] + "|" + key[1], new_key[0] + "|" + new_key[1]])
    return key, touched


def _write_pair(cur, graph_name: str, source: str, target: str, rels: list[dict[str, Any]]) -> None:
    if not rels:
        execute_cypher(
            cur, graph_name,
            "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) DELETE r",
            "r agtype",
            {"src": source, "dst": target},
        )
        return
    payload = []
    for rel in rels:
        contract = contract_fields(
            graph_name=graph_name,
            source=source,
            target=target,
            relation=_text(rel.get("relationship_name")),
            source_chunk_id=rel.get("source_chunk_id"),
            evidence_text=rel.get("evidence_text"),
            evidence_span=rel.get("evidence_span"),
            confidence=rel.get("confidence"),
            review_status=rel.get("review_status"),
            layer=rel.get("layer"),
            relation_version=rel.get("relation_version"),
            edge_uid=rel.get("edge_uid") or None,
        )
        payload.append({**rel, **contract})
    primary = payload[0]
    rel_json = json.dumps(payload, ensure_ascii=False)
    # 同一对端点先清掉旧物理边，再写一条 relations JSON，避免旧图多条 AGE 边
    # 与新的多关系模型并存；调用方已持有完整 relations 列表。
    execute_cypher(
        cur, graph_name,
        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) DELETE r",
        "r agtype",
        {"src": source, "dst": target},
    )
    # AGE 对“MERGE + SET 带参数”会静默不写属性；拆成 MERGE + MATCH/SET 两步。
    execute_cypher(
        cur, graph_name,
        "MATCH (a:Entity {id: $src}) MATCH (b:Entity {id: $dst}) "
        "MERGE (a)-[r:RELATION]->(b)",
        "r agtype",
        {"src": source, "dst": target},
    )
    execute_cypher(
        cur, graph_name,
        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
        "SET r.relationship_name = $rel, r.description = $desc, r.relations = $relations, "
        "r.edge_uid = $edge_uid, r.source_chunk_id = $chunk_id, "
        "r.evidence_text = $evidence_text, r.evidence_span = $evidence_span, "
        "r.confidence = $confidence, r.review_status = $review_status, r.layer = $layer, "
        "r.relation_version = $relation_version",
        "r agtype",
        {"src": source, "dst": target, "rel": primary["relationship_name"],
         "desc": _text(primary.get("description")), "relations": rel_json,
         "edge_uid": primary["edge_uid"], "chunk_id": primary["source_chunk_id"],
         "evidence_text": primary["evidence_text"], "evidence_span": primary["evidence_span"],
         "confidence": primary["confidence"], "review_status": primary["review_status"],
         "layer": primary["layer"], "relation_version": primary["relation_version"]},
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="按复核结果修正 AGE 关系边")
    parser.add_argument("--data", type=Path, required=True, help="决策 JSON")
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--apply", action="store_true", help="写入 AGE；默认 dry-run")
    parser.add_argument("--json-out", help="执行日志")
    args = parser.parse_args()

    raw = json.loads(args.data.read_text(encoding="utf-8"))
    decisions = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(decisions, list) or not decisions:
        print("决策 JSON 为空")
        return 1

    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    data = get_full_graph(graph_name)
    node_ids = {str(n.get("id")) for n in data.get("nodes") or [] if n.get("id")}
    before = _edge_pairs(data)
    pairs = {key: [dict(rel) for rel in rels] for key, rels in before.items()}

    conn = connect_age()
    try:
        with conn.cursor() as cur:
            for decision in decisions:
                _validate_decision(node_ids, decision, cur)
            touched: set[tuple[str, str]] = set()
            for decision in decisions:
                key, used = _apply_one(pairs, decision, graph_name)
                if not used:
                    continue
                touched.add(key)
                for item in used:
                    src, dst = item.split("|", 1)
                    touched.add((src, dst))
            if args.apply:
                for source, target in sorted(touched):
                    _write_pair(cur, graph_name, source, target, pairs.get((source, target), []))
    finally:
        conn.close()

    after = {key: rels for key, rels in pairs.items()}
    report = {
        "graph_name": graph_name,
        "applied": bool(args.apply),
        "decisions": decisions,
        "touched_pairs": sorted(["|".join(key) for key in touched]),
        "before": {"|".join(key): rels for key, rels in before.items() if key in touched},
        "after": {"|".join(key): rels for key, rels in after.items() if key in touched},
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
    print(json.dumps({
        "graph_name": graph_name, "applied": bool(args.apply),
        "decisions": len(decisions), "touched_pairs": len(touched),
    }, ensure_ascii=False))
    if not args.apply:
        print("dry-run only; add --apply to write AGE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

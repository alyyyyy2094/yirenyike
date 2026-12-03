"""按复核决策新增 AGE 关系边（默认 dry-run）。

与 ``apply_edge_review.py`` 互补：后者只改已有边，本脚本只新增缺失关系，
不覆盖同一对端点的其它关系。每条边必须给出教材逐字引文；先修边还必须
显式 ``review_status=reviewed``，否则拒绝写入，避免把候选边当可信先修。

用法：
    python scripts/archive/add_kg_edges.py --data ../docs/audits/.../prereq-batch-*.json
    python scripts/archive/add_kg_edges.py --data ... --apply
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
from app.kg_pipeline.edge_relations import relations_of  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.relation_specs import RELATION_SPECS  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _chunk_text(cur, chunk_id: int) -> str:
    cur.execute("SELECT chunk_text FROM document_chunks WHERE id = %s", (chunk_id,))
    row = cur.fetchone()
    if row is None:
        raise ValueError(f"chunk {chunk_id} 不存在")
    return str(row[0])


def validate_edges(data: dict[str, Any], graph: dict[str, Any], cur) -> list[dict[str, Any]]:
    node_map = {
        str(node.get("id") or ""): node for node in graph.get("nodes") or []
    }
    existing = {
        (str(edge.get("source")), str(edge.get("target")), str(rel.get("relationship_name")))
        for edge in graph.get("edges") or []
        for rel in relations_of(edge)
    }
    result: list[dict[str, Any]] = []
    for item in data.get("edges") or []:
        source = _text(item.get("source")).strip()
        target = _text(item.get("target")).strip()
        relation = _text(item.get("relation")).strip()
        if source not in node_map or target not in node_map:
            raise ValueError(f"端点不存在: {source} --{relation}--> {target}")
        if source == target:
            raise ValueError(f"不允许自环: {source}")
        if relation not in RELATION_SPECS:
            raise ValueError(f"关系未登记: {relation}")
        if (source, target, relation) in existing:
            raise ValueError(f"关系已存在: {source} --{relation}--> {target}")
        chunk_id = item.get("evidence_chunk_id")
        quote = _text(item.get("evidence_quote")).strip()
        if not isinstance(chunk_id, int) or not quote:
            raise ValueError(f"缺少 evidence_chunk_id/evidence_quote: {source} --{relation}--> {target}")
        if quote not in _chunk_text(cur, chunk_id):
            raise ValueError(f"引文不是 chunk {chunk_id} 的逐字子串: {source} --{relation}--> {target}")
        review_status = _text(item.get("review_status") or "").strip()
        if relation in {"依赖", "前提"} and review_status not in {"reviewed", "approved"}:
            raise ValueError(
                f"先修边必须显式 reviewed/approved: {source} --{relation}--> {target}"
            )
        result.append({
            "source": source,
            "target": target,
            "relationship_name": relation,
            "description": _text(item.get("description")),
            "source_chunk_id": str(chunk_id),
            "evidence_text": quote,
            "confidence": _text(item.get("confidence") or "high"),
            "review_status": review_status or "reviewed",
            "reason": _text(item.get("reason")),
        })
    return result


def _write_edge(cur, graph_name: str, item: dict[str, Any]) -> None:
    source, target = item["source"], item["target"]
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
        "RETURN r.relationship_name, r.description, r.relations",
        "rel agtype, rel_desc agtype, relations agtype",
        {"src": source, "dst": target},
    )
    row = cur.fetchone() or ("", "", "")
    from app.kg_pipeline.queries import _strip_agtype  # 局部导入，避免脚本层循环

    existing = relations_of({
        "relationship_name": _strip_agtype(row[0]),
        "description": _strip_agtype(row[1]),
        "relations": _strip_agtype(row[2]),
    })
    contract = contract_fields(
        graph_name=graph_name,
        source=source,
        target=target,
        relation=item["relationship_name"],
        source_chunk_id=item["source_chunk_id"],
        evidence_text=item["evidence_text"],
        confidence=item["confidence"],
        review_status=item["review_status"],
    )
    entry = {
        "relationship_name": item["relationship_name"],
        "description": item["description"],
        **contract,
    }
    if any(rel.get("relationship_name") == entry["relationship_name"] for rel in existing):
        raise ValueError(f"关系已存在: {source} --{item['relationship_name']}--> {target}")
    existing.append(entry)
    primary = existing[0]
    execute_cypher(
        cur, graph_name,
        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
        "SET r.relationship_name = $rel, r.description = $desc, r.relations = $relations, "
        "r.edge_uid = $edge_uid, r.source_chunk_id = $chunk_id, "
        "r.evidence_text = $evidence_text, r.evidence_span = $evidence_span, "
        "r.confidence = $confidence, r.review_status = $review_status, r.layer = $layer, "
        "r.relation_version = $relation_version",
        "r agtype",
        {
            "src": source,
            "dst": target,
            "rel": primary["relationship_name"],
            "desc": _text(primary.get("description")),
            "relations": json.dumps(existing, ensure_ascii=False),
            "edge_uid": primary["edge_uid"],
            "chunk_id": primary.get("source_chunk_id") or "",
            "evidence_text": primary.get("evidence_text") or "",
            "evidence_span": primary.get("evidence_span") or "",
            "confidence": primary.get("confidence") or "",
            "review_status": primary.get("review_status") or "",
            "layer": primary.get("layer") or "",
            "relation_version": primary.get("relation_version") or "",
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="新增 AGE 关系边")
    parser.add_argument("--data", type=Path, required=True, help="新增边决策 JSON")
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--apply", action="store_true", help="写入 AGE；默认 dry-run")
    parser.add_argument("--json-out", help="执行日志输出路径")
    args = parser.parse_args()

    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    data = json.loads(args.data.read_text(encoding="utf-8"))
    graph = get_full_graph(graph_name)
    conn = connect_age()
    try:
        with conn.cursor() as cur:
            try:
                items = validate_edges(data, graph, cur)
            except ValueError as exc:
                print(f"DECISION INVALID: {exc}")
                return 1
    finally:
        conn.close()

    print(json.dumps({
        "graph_name": graph_name,
        "edges": len(items),
        "apply": bool(args.apply),
        "items": [
            f"{item['source']} --{item['relationship_name']}--> {item['target']}"
            for item in items
        ],
    }, ensure_ascii=False))

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({
                "graph_name": graph_name,
                "applied": bool(args.apply),
                "items": items,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if not args.apply:
        print("dry-run only; add --apply to write AGE")
        return 0

    conn = connect_age()
    written = 0
    try:
        with conn.cursor() as cur:
            for item in items:
                _write_edge(cur, graph_name, item)
                written += 1
    finally:
        conn.close()
    print(f"applied {written} edges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

"""回填 AGE 边合同 v2（edge_uid/出处/置信度/复核状态/layer/版本）。

只改 RELATION 边属性，不改节点/表/账本。默认 dry-run；``--apply`` 才写。
已有非空字段不覆盖；`依赖/前提` 本批已人工复核，回填为 reviewed/high；
其余语义边保持 draft/unknown；结构边 derived/high。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher
from app.kg_pipeline.edge_contract import contract_fields
from app.kg_pipeline.edge_relations import relations_of
from app.kg_pipeline.queries import _strip_agtype
from app.kg_pipeline.storage import AgeStorage


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    storage = AgeStorage()
    graph = storage._graph_name
    conn = connect_age()
    updated = 0
    counts = Counter()
    try:
        with conn.cursor() as cur:
            execute_cypher(
                cur, graph,
                "MATCH (a:Entity)-[r:RELATION]->(b:Entity) "
                "RETURN a.id, b.id, r.relationship_name, r.description, r.relations, "
                "r.edge_uid, r.source_chunk_id, r.evidence_text, r.evidence_span, "
                "r.confidence, r.review_status, r.layer, r.relation_version",
                "src agtype, tgt agtype, rel agtype, rel_desc agtype, relations agtype, "
                "edge_uid agtype, chunk_id agtype, evidence_text agtype, evidence_span agtype, "
                "confidence agtype, review_status agtype, layer agtype, relation_version agtype",
            )
            rows = cur.fetchall()
            for row in rows:
                (src, tgt, rel, rel_desc, rels_raw, edge_uid, chunk_id, evidence_text,
                 evidence_span, confidence, review_status, layer, relation_version) = row
                src, tgt, rel = _strip_agtype(src), _strip_agtype(tgt), _strip_agtype(rel)
                base = {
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
                    "description": _strip_agtype(rel_desc),
                    "relations": _strip_agtype(rels_raw),
                    **base,
                })
                payload = []
                for relation in relations:
                    name = relation["relationship_name"]
                    reviewed = name in {"依赖", "前提"}
                    payload.append({
                        **relation,
                        **contract_fields(
                            graph_name=graph,
                            source=src,
                            target=tgt,
                            relation=name,
                            source_chunk_id=relation.get("source_chunk_id") or base["source_chunk_id"],
                            evidence_text=relation.get("evidence_text") or base["evidence_text"],
                            evidence_span=relation.get("evidence_span") or base["evidence_span"],
                            confidence=relation.get("confidence") or base["confidence"]
                            or ("high" if reviewed else None),
                            review_status=relation.get("review_status") or base["review_status"]
                            or ("reviewed" if reviewed else None),
                            layer=relation.get("layer") or base["layer"],
                            relation_version=relation.get("relation_version") or base["relation_version"],
                            edge_uid=relation.get("edge_uid") or (base["edge_uid"] if name == rel else None),
                        ),
                    })
                primary = payload[0]
                counts[primary["review_status"]] += 1
                if args.apply:
                    execute_cypher(
                        cur, graph,
                        "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                        "WHERE r.relationship_name = $rel "
                        "SET r.relations = $relations, r.edge_uid = $edge_uid, "
                        "r.source_chunk_id = $chunk_id, r.evidence_text = $evidence_text, "
                        "r.evidence_span = $evidence_span, r.confidence = $confidence, "
                        "r.review_status = $review_status, r.layer = $layer, "
                        "r.relation_version = $relation_version",
                        "r agtype",
                        {"src": src, "dst": tgt, "rel": rel,
                         "relations": json.dumps(payload, ensure_ascii=False),
                         "edge_uid": primary["edge_uid"],
                         "chunk_id": primary["source_chunk_id"],
                         "evidence_text": primary["evidence_text"],
                         "evidence_span": primary["evidence_span"],
                         "confidence": primary["confidence"],
                         "review_status": primary["review_status"],
                         "layer": primary["layer"],
                         "relation_version": primary["relation_version"]},
                    )
                    updated += 1
                if updated and updated % 100 == 0:
                    print("updated", updated)
    finally:
        conn.close()
    print(f"graph={graph} edges={len(rows)} updated={updated} status={dict(counts)} apply={args.apply}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

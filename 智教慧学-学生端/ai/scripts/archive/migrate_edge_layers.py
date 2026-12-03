"""把存量 AGE 边迁移到分层合同 v2（backbone/fact/pedagogy）。

规则与 :mod:`app.kg_pipeline.edge_contract` 完全一致：

- 结构关系（包含/属于/组成部分）→ ``backbone``；
- 语义/先修边同时满足“有逐字证据 + review_status=reviewed/approved” → ``fact``；
- 其余语义/先修边 → ``pedagogy``；旧图的 structure/prerequisite/semantic
  统一迁移，不把模型抽取直接冒充教材事实。

默认 dry-run；``--apply`` 才写 AGE。只改边属性，不改节点、表或学习账本。
输出 before/after 计数，便于回滚和审计。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.edge_contract import CONTRACT_VERSION, layer_for  # noqa: E402
from app.kg_pipeline.edge_relations import relations_of  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.relation_specs import evidence_of  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def build_updates(data: dict[str, Any]) -> list[dict[str, Any]]:
    """纯函数：返回需要写的边及其 before/after 分层。"""
    updates: list[dict[str, Any]] = []
    for edge in data.get("edges") or []:
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if not source or not target:
            continue
        relations = relations_of(edge)
        if not relations:
            continue
        before = [str(item.get("layer") or "") for item in relations]
        for item in relations:
            name = str(item.get("relationship_name") or "")
            review_status = str(item.get("review_status") or edge.get("review_status") or "")
            new_layer = layer_for(
                name,
                evidence=evidence_of({**edge, **item}),
                review_status=review_status,
            )
            item["layer"] = new_layer
            item["relation_version"] = CONTRACT_VERSION
        primary = relations[0]
        after = [str(item.get("layer") or "") for item in relations]
        if (
            before == after
            and str(edge.get("layer") or "") == str(primary.get("layer") or "")
            and str(edge.get("relation_version") or "") == CONTRACT_VERSION
        ):
            continue
        updates.append({
            "source": source,
            "target": target,
            "relation": str(edge.get("relationship_name") or primary.get("relationship_name") or ""),
            "before_layers": before,
            "after_layers": after,
            "layer": primary.get("layer") or "",
            "relation_version": CONTRACT_VERSION,
            "relations": relations,
        })
    return updates


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移 AGE 边分层到合同 v2")
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--apply", action="store_true", help="写入 AGE；默认 dry-run")
    parser.add_argument("--json-out", help="完整迁移日志输出路径")
    args = parser.parse_args()

    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    data = get_full_graph(graph_name)
    updates = build_updates(data)
    before = Counter()
    after = Counter()
    for edge in data.get("edges") or []:
        for item in relations_of(edge):
            before[str(item.get("layer") or "unknown")] += 1
    for item in updates:
        for layer in item["after_layers"]:
            after[layer] += 1

    print(json.dumps({
        "graph_name": graph_name,
        "edges": len(data.get("edges") or []),
        "updates": len(updates),
        "before": dict(sorted(before.items())),
        "after": dict(sorted(after.items())),
        "apply": bool(args.apply),
    }, ensure_ascii=False))

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({
                "graph_name": graph_name,
                "applied": bool(args.apply),
                "before": dict(sorted(before.items())),
                "after": dict(sorted(after.items())),
                "updates": updates,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if not args.apply:
        print("dry-run only; add --apply to write AGE")
        return 0
    if not updates:
        print("没有需要迁移的边")
        return 0

    conn = connect_age()
    written = 0
    try:
        with conn.cursor() as cur:
            for item in updates:
                execute_cypher(
                    cur, graph_name,
                    "MATCH (a:Entity {id: $src})-[r:RELATION]->(b:Entity {id: $dst}) "
                    "WHERE r.relationship_name = $rel "
                    "SET r.relations = $relations, r.layer = $layer, "
                    "r.relation_version = $version",
                    "r agtype",
                    {
                        "src": item["source"],
                        "dst": item["target"],
                        "rel": item["relation"],
                        "relations": json.dumps(item["relations"], ensure_ascii=False),
                        "layer": item["layer"],
                        "version": item["relation_version"],
                    },
                )
                written += 1
    finally:
        conn.close()
    print(f"applied {written} edges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

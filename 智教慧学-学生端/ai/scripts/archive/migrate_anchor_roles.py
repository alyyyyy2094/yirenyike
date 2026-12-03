"""给 AGE 的“包含”边补 anchor_role（primary/mention/hierarchy/composition）。

背景：多锚点不一定是错误，很多是跨章提及。真正要保证的是“每个知识点最多
一个主归属”。本脚本不删边、不重排章节树，只把：

- 指向该知识点主归属章的 ``包含`` 边标 ``primary``；
- 其他章/节指向它的 ``包含`` 边标 ``mention``；
- 章→章层级标 ``hierarchy``；
- 概念→概念的“主题组成”标 ``composition``。

读口/审计默认只把 ``primary``（或旧图无 role）的边当主归属锚点，
``mention`` 保留为跨章引用，不参与主归属竞争。

默认 dry-run；``--apply`` 才写 AGE。只改边属性，不改节点、表或学习账本。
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
from app.kg_pipeline.edge_relations import relations_of  # noqa: E402
from app.kg_pipeline.primary_section import derive_primary_sections  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def build_updates(data: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = list(data.get("nodes") or [])
    node_map = {str(node.get("id")): node for node in nodes}
    id_by_name = {
        str(node.get("name") or ""): nid for nid, node in node_map.items()
    }
    chapter_ids = {
        nid for nid, node in node_map.items()
        if str(node.get("type") or "") == "Chapter"
    }
    derived = derive_primary_sections(nodes, data.get("edges") or [])
    updates = []
    for edge in data.get("edges") or []:
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if not source or not target:
            continue
        relations = relations_of(edge)
        if not relations:
            continue
        changed = False
        for relation in relations:
            if str(relation.get("relationship_name") or "") != "包含":
                continue
            role = "composition"
            if source in chapter_ids and target in chapter_ids:
                role = "hierarchy"
            elif source in chapter_ids:
                primary = (
                    str(node_map.get(target, {}).get("primary_section_uid") or "").strip()
                    or str(derived.get(target, {}).get("primary_section_uid") or "").strip()
                )
                primary_id = id_by_name.get(primary, primary)
                role = "primary" if primary_id and source == primary_id else "mention"
            if str(relation.get("anchor_role") or "") != role:
                relation["anchor_role"] = role
                changed = True
        if not changed:
            continue
        primary = relations[0]
        updates.append({
            "source": source,
            "target": target,
            "relation": str(edge.get("relationship_name") or primary.get("relationship_name") or ""),
            "relations": relations,
            "anchor_role": str(primary.get("anchor_role") or ""),
        })
    return updates


def main() -> int:
    parser = argparse.ArgumentParser(description="补包含边 anchor_role")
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
    roles = Counter()
    for item in updates:
        for relation in item["relations"]:
            if str(relation.get("relationship_name") or "") == "包含":
                roles[str(relation.get("anchor_role") or "")] += 1
    print(json.dumps({
        "graph_name": graph_name,
        "edges": len(data.get("edges") or []),
        "updates": len(updates),
        "roles": dict(sorted(roles.items())),
        "apply": bool(args.apply),
    }, ensure_ascii=False))

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({
                "graph_name": graph_name,
                "applied": bool(args.apply),
                "roles": dict(sorted(roles.items())),
                "updates": [
                    {
                        "source": item["source"],
                        "target": item["target"],
                        "relation": item["relation"],
                        "anchor_role": item["anchor_role"],
                        "relations": item["relations"],
                    }
                    for item in updates
                ],
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    if not args.apply:
        print("dry-run only; add --apply to write AGE")
        return 0
    if not updates:
        print("没有需要更新的边")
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
                    "SET r.relations = $relations, r.anchor_role = $role",
                    "r agtype",
                    {
                        "src": item["source"],
                        "dst": item["target"],
                        "rel": item["relation"],
                        "relations": json.dumps(item["relations"], ensure_ascii=False),
                        "role": item["anchor_role"],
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

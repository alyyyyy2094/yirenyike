"""给 AGE 节点写 node_role（section/note/...），默认 dry-run。

用于把“章节标题型节点”从知识点先修覆盖统计中排除：它们仍可被检索，
但不是独立知识点，不需要单独的先修记录。

用法：
    python scripts/archive/set_kg_node_roles.py --data ../docs/audits/.../node-roles.json
    python scripts/archive/set_kg_node_roles.py --data ... --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="设置 AGE 节点 node_role")
    parser.add_argument("--data", required=True)
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    graph = get_full_graph(graph_name)
    by_name = {str(node.get("name")): node for node in graph.get("nodes") or []}
    updates = []
    for item in data.get("nodes") or []:
        name = str(item.get("name") or "").strip()
        role = str(item.get("node_role") or "").strip()
        node = by_name.get(name)
        if node is None:
            print(f"MISSING {name}")
            return 1
        if not role:
            print(f"INVALID role {name}")
            return 1
        updates.append({
            "id": str(node.get("id")),
            "name": name,
            "node_role": role,
            "reason": str(item.get("reason") or ""),
        })
    print(json.dumps({
        "graph_name": graph_name,
        "nodes": len(updates),
        "apply": bool(args.apply),
        "roles": updates,
    }, ensure_ascii=False))
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps({"graph_name": graph_name, "applied": bool(args.apply),
                        "nodes": updates}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if not args.apply:
        print("dry-run only; add --apply to write AGE")
        return 0

    conn = connect_age()
    written = 0
    try:
        with conn.cursor() as cur:
            for item in updates:
                execute_cypher(
                    cur, graph_name,
                    "MATCH (n:Entity {id: $id}) SET n.node_role = $role",
                    "n agtype",
                    {"id": item["id"], "role": item["node_role"]},
                )
                written += 1
    finally:
        conn.close()
    print(f"applied {written} nodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

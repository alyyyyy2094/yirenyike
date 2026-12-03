"""按复核决策迁移 AGE 节点类型（默认 dry-run）。

用途：把历史上被标成 ``Chapter`` 的概念节点改回 ``Concept``，避免出现
“章节点指向概念/概念指向章节点”的假方向异常；不做同名合并、不删节点、
不重排章节树。每条决策必须写清 ``from_type``，当前类型不匹配时中止。

用法：
    python scripts/archive/migrate_kg_node_types.py --data ../docs/audits/.../node-types-*.json
    python scripts/archive/migrate_kg_node_types.py --data ... --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def build_updates(data: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, Any]]:
    """校验决策与当前图一致，返回待写节点；不匹配直接抛 ValueError。"""
    node_map: dict[str, dict[str, Any]] = {
        str(node.get("name") or ""): node for node in graph.get("nodes") or []
    }
    updates: list[dict[str, Any]] = []
    for item in data.get("nodes") or []:
        name = str(item.get("name") or "").strip()
        from_type = str(item.get("from_type") or "").strip()
        to_type = str(item.get("to_type") or "").strip()
        if not name or not from_type or not to_type:
            raise ValueError(f"节点决策缺少 name/from_type/to_type: {item}")
        node = node_map.get(name)
        if node is None:
            raise ValueError(f"节点不存在: {name}")
        if str(node.get("type") or "") != from_type:
            raise ValueError(
                f"节点 {name} 当前类型为 {node.get('type')}，与决策 from_type={from_type} 不一致"
            )
        updates.append({
            "id": str(node.get("id") or ""),
            "name": name,
            "from_type": from_type,
            "to_type": to_type,
            "reason": str(item.get("reason") or ""),
        })
    return updates


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移 AGE 节点类型")
    parser.add_argument("--data", required=True, help="节点类型决策 JSON")
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--apply", action="store_true", help="写入 AGE；默认 dry-run")
    parser.add_argument("--json-out", help="执行日志输出路径")
    args = parser.parse_args()

    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    graph = get_full_graph(graph_name)
    try:
        updates = build_updates(data, graph)
    except ValueError as exc:
        print(f"DECISION INVALID: {exc}")
        return 1

    print(json.dumps({
        "graph_name": graph_name,
        "updates": len(updates),
        "apply": bool(args.apply),
        "nodes": [
            {"name": item["name"], "from": item["from_type"], "to": item["to_type"]}
            for item in updates
        ],
    }, ensure_ascii=False))

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({
                "graph_name": graph_name,
                "applied": bool(args.apply),
                "updates": updates,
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
            for item in updates:
                execute_cypher(
                    cur, graph_name,
                    "MATCH (n:Entity {id: $id}) SET n.type = $type",
                    "n agtype",
                    {"id": item["id"], "type": item["to_type"]},
                )
                written += 1
    finally:
        conn.close()
    print(f"applied {written} nodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

"""从 base AGE 图删除指定节点及其全部关系（默认 dry-run）。

用于治理用户笔记章：base 图只保留课程骨架与课程知识点，个人笔记应留在
个人资料层。删除前必须备份；``--apply`` 才写 AGE，输出节点/边计数日志。

用法：
    python scripts/archive/delete_kg_nodes.py --data ../docs/audits/.../delete-notes.json
    python scripts/archive/delete_kg_nodes.py --data ... --apply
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
    parser = argparse.ArgumentParser(description="删除 AGE 节点及其关系")
    parser.add_argument("--data", required=True, help="删除决策 JSON：{nodes:[{name,reason}]}")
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
    nodes = {str(node.get("name")): node for node in graph.get("nodes") or []}
    targets = []
    for item in data.get("nodes") or []:
        name = str(item.get("name") or "").strip()
        node = nodes.get(name)
        if node is None:
            print(f"MISSING {name}")
            return 1
        targets.append({
            "id": str(node.get("id")),
            "name": name,
            "type": str(node.get("type") or ""),
            "reason": str(item.get("reason") or ""),
        })
    print(json.dumps({
        "graph_name": graph_name,
        "nodes": len(targets),
        "apply": bool(args.apply),
        "targets": targets,
    }, ensure_ascii=False))

    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({"graph_name": graph_name, "applied": bool(args.apply), "nodes": targets},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if not args.apply:
        print("dry-run only; add --apply to write AGE")
        return 0

    conn = connect_age()
    deleted = 0
    try:
        with conn.cursor() as cur:
            for item in targets:
                execute_cypher(
                    cur, graph_name,
                    "MATCH (n:Entity {id: $id}) DETACH DELETE n",
                    "n agtype",
                    {"id": item["id"]},
                )
                deleted += 1
    finally:
        conn.close()
    print(f"deleted {deleted} nodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

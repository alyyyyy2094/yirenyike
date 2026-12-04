"""按复核决策修正知识点主归属（默认 dry-run）。

只改节点的 ``primary_section_uid``（以及可选的 ``primary_chapter_uid``），
不删锚点、不重排章节树、不改边。用于修正旧 ``min()`` 派生把
“最早提及章”误当主章的情况。

用法：
    python scripts/archive/migrate_primary_sections.py --data ../docs/audits/.../primary-overrides-*.json
    python scripts/archive/migrate_primary_sections.py --data ... --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.primary_section import derive_primary_sections, is_canonical_chapter  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def build_updates(data: dict[str, Any], graph: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = list(graph.get("nodes") or [])
    by_name: dict[str, dict[str, Any]] = {
        str(node.get("name") or ""): node for node in nodes
    }
    derived = derive_primary_sections(nodes, graph.get("edges") or [])
    updates: list[dict[str, Any]] = []
    for item in data.get("nodes") or []:
        name = str(item.get("name") or "").strip()
        section_name = str(item.get("primary_section_uid") or "").strip()
        node = by_name.get(name)
        if node is None:
            raise ValueError(f"节点不存在: {name}")
        section = by_name.get(section_name)
        if section is None:
            raise ValueError(f"主归属章节不存在: {section_name}")
        if str(section.get("type") or "") != "Chapter" or not is_canonical_chapter(section_name):
            raise ValueError(f"主归属必须是规范章/节: {section_name}")
        top = derived.get(str(section.get("id")), {}).get("primary_chapter_uid")
        updates.append({
            "id": str(node.get("id") or ""),
            "name": name,
            "from": str(node.get("primary_section_uid") or ""),
            "to": section_name,
            "primary_chapter_uid": top or "",
            "reason": str(item.get("reason") or ""),
        })
    return updates


def main() -> int:
    parser = argparse.ArgumentParser(description="修正知识点主归属")
    parser.add_argument("--data", required=True, help="主归属决策 JSON")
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
        "items": [
            f"{item['name']}: {item['from'] or '(空)'} -> {item['to']}"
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
                    "MATCH (n:Entity {id: $id}) "
                    "SET n.primary_section_uid = $section, n.primary_chapter_uid = $chapter",
                    "n agtype",
                    {
                        "id": item["id"],
                        "section": item["to"],
                        "chapter": item["primary_chapter_uid"],
                    },
                )
                written += 1
    finally:
        conn.close()
    print(f"applied {written} nodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

"""把章节归属派生字段回填到 AGE 节点（默认 dry-run）。

- ``primary_section_uid``：知识点/小节的主归属（规范章，多锚点取教材序最小）；
- ``chapter_kind``：root/canonical/note/section/unattached；
- 不删除任何“包含”边，不重排章节树；存量图仍可读口现算，本脚本只把同一口径持久化。

用法：
    python scripts/archive/backfill_primary_sections.py
    python scripts/archive/backfill_primary_sections.py --apply
    python scripts/archive/backfill_primary_sections.py --graph kg_xxx --json-out ../tmp/ps.json --apply

边界：归属是程序派生，不是人工语义审校；笔记/专题章只标记，不并入共享事实层。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.primary_section import derive_primary_sections  # noqa: E402
from app.kg_pipeline.queries import get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402


def build_updates(nodes: list[dict], edges: list[dict]) -> list[dict]:
    """纯函数：返回需要写入的节点字段，便于离线/测试复用。"""
    derived = derive_primary_sections(nodes, edges)
    updates = []
    for node in nodes:
        node_id = str(node.get("id") or "")
        if not node_id:
            continue
        info = derived.get(node_id) or {}
        updates.append({
            "id": node_id,
            "name": node.get("name") or node_id,
            "type": node.get("type") or "",
            "primary_section_uid": info.get("primary_section_uid") or "",
            "chapter_kind": info.get("chapter_kind") or "",
            "primary_section_name": info.get("primary_section_name") or "",
            "primary_chapter_uid": info.get("primary_chapter_uid") or "",
            "primary_chapter_name": info.get("primary_chapter_name") or "",
        })
    return updates


def main() -> int:
    parser = argparse.ArgumentParser(description="回填 primary_section_uid/chapter_kind")
    parser.add_argument("--graph", help="AGE 图名；不传用默认图")
    parser.add_argument("--apply", action="store_true", help="写入 AGE；默认只 dry-run")
    parser.add_argument("--json-out", help="报告输出路径")
    args = parser.parse_args()

    graph_name = args.graph or AgeStorage()._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    data = get_full_graph(graph_name)
    nodes = data.get("nodes") or []
    edges = data.get("edges") or []
    updates = build_updates(nodes, edges)

    kind_counts = Counter(item["chapter_kind"] or "concept" for item in updates)
    primary_count = sum(1 for item in updates if item["primary_section_uid"])
    multi_anchor_examples = [
        item for item in updates
        if item["type"] != "Chapter" and not item["primary_section_uid"]
    ][:10]
    report = {
        "graph_name": graph_name,
        "applied": bool(args.apply),
        "nodes": len(updates),
        "primary_section_filled": primary_count,
        "chapter_kind": dict(sorted(kind_counts.items())),
        "without_primary_examples": multi_anchor_examples,
        "updates": updates,
    }
    if args.json_out:
        target = Path(args.json_out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "graph_name": graph_name,
        "applied": bool(args.apply),
        "nodes": len(updates),
        "primary_section_filled": primary_count,
        "chapter_kind": dict(sorted(kind_counts.items())),
        "without_primary": len([item for item in updates if not item["primary_section_uid"]]),
    }, ensure_ascii=False))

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
                    "SET n.primary_section_uid = $psuid, n.chapter_kind = $ckind",
                    "n agtype",
                    {"id": item["id"], "psuid": item["primary_section_uid"],
                     "ckind": item["chapter_kind"]},
                )
                written += 1
    finally:
        conn.close()
    print(f"applied {written} nodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

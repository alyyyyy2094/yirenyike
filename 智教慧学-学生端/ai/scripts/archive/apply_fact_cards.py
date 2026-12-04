"""把事实卡写入 AGE 节点 `fact_cards` JSON 属性（默认 dry-run）。

事实卡必须能回到教材 chunk：本脚本会逐条核对 `quote` 是否为
`document_chunks.chunk_text` 的逐字子串，并计算 `span`；核对失败即中止，
避免把改写过的“引文”当成教材证据写进图。

用法：
    python scripts/archive/apply_fact_cards.py --data ../docs/audits/.../fact-cards-core-2026-11-30.json
    python scripts/archive/apply_fact_cards.py --data ... --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher
from app.kg_pipeline.queries import _strip_agtype
from app.kg_pipeline.storage import AgeStorage

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA = REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-core-2026-11-30.json"


def _enrich_evidence(cur, card: dict) -> list[dict]:
    """逐字核对引文并补 span/chapter_path；失败抛 ValueError。"""
    enriched = []
    for evidence in card.get("evidence") or []:
        chunk_id = evidence.get("chunk_id")
        quote = str(evidence.get("quote") or "")
        if not isinstance(chunk_id, int) or not quote:
            raise ValueError(f"{card.get('node')}: evidence 缺少 chunk_id/quote")
        cur.execute(
            "SELECT chunk_text, metadata->>'chapter_path' FROM document_chunks WHERE id = %s",
            (chunk_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(f"{card.get('node')}: chunk {chunk_id} 不存在")
        chunk_text, chapter_path = row
        start = chunk_text.find(quote)
        if start < 0:
            raise ValueError(f"{card.get('node')}: chunk {chunk_id} 中找不到逐字引文")
        enriched.append({
            **evidence,
            "chunk_id": chunk_id,
            "quote": quote,
            "span": [start, start + len(quote)],
            "chapter_path": chapter_path or "",
        })
    return enriched


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--allow-missing", action="store_true",
        help="节点缺失时跳过而不是中止（默认中止，避免部分写入）",
    )
    args = parser.parse_args()

    data = json.loads(args.data.read_text(encoding="utf-8"))
    cards = data.get("cards") or []
    source_fields = {
        key: data[key] for key in ("source_kind", "source_note") if data.get(key)
    }
    if not cards:
        print("没有事实卡可写")
        return 1

    storage = AgeStorage()
    if not storage._graph_name:
        print("没有可用的知识图谱")
        return 1
    print(f"graph={storage._graph_name} cards={len(cards)}")

    conn = connect_age()
    grouped: dict[str, list[dict]] = defaultdict(list)
    missing: list[str] = []
    try:
        with conn.cursor() as cur:
            for card in cards:
                node_name = str(card.get("node") or "").strip()
                if not node_name:
                    print("INVALID 缺少 node")
                    return 1
                execute_cypher(
                    cur, storage._graph_name,
                    "MATCH (n:Entity {name: $name}) RETURN n.id",
                    "id agtype",
                    {"name": node_name},
                )
                row = cur.fetchone()
                if not row:
                    missing.append(node_name)
                    print("MISSING", node_name)
                    continue
                proof = _enrich_evidence(cur, card)
                grouped[node_name].append({
                    **source_fields,
                    **card,
                    "evidence": proof,
                    "review_status": card.get("review_status") or data.get("review_status") or "unreviewed",
                })
    finally:
        conn.close()

    if missing and not args.allow_missing:
        print("存在未命中的节点，已中止；确认节点名或加 --allow-missing")
        return 1
    if not grouped:
        print("没有可写入的节点")
        return 1

    results = []
    conn = connect_age()
    try:
        with conn.cursor() as cur:
            for node_name, node_cards in grouped.items():
                execute_cypher(
                    cur, storage._graph_name,
                    "MATCH (n:Entity {name: $name}) RETURN n.id",
                    "id agtype",
                    {"name": node_name},
                )
                node_id = _strip_agtype(cur.fetchone()[0])
                print(("APPLY " if args.apply else "DRY   ") + node_name + " -> " + node_id)
                if args.apply:
                    execute_cypher(
                        cur, storage._graph_name,
                        "MATCH (n:Entity {id: $id}) SET n.fact_cards = $cards",
                        "n agtype",
                        {
                            "id": node_id,
                            "cards": json.dumps(node_cards, ensure_ascii=False),
                        },
                    )
                results.append({
                    "node": node_name,
                    "node_id": node_id,
                    "cards": len(node_cards),
                })
    finally:
        conn.close()

    if args.apply:
        log = args.data.with_name(f"{args.data.stem}-apply.json")
        log.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("applied", len(results), "nodes; log", log)
    else:
        print("dry-run only; add --apply to write")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

"""为缺少证据的语义边自动挑选教材/笔记原文窗口。

只处理 `使用/实现/应用/基于` 等语义边，且要求源/目标名出现在同一 chunk；
证据窗口只是机器候选，`review_status` 保持 `draft`，不自动当已审。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import psycopg

from app.config import get_pgvector_dsn
from app.kg_pipeline.queries import get_full_graph
from app.kg_pipeline.storage import AgeStorage

SEMANTIC_RELATIONS = {"使用", "实现", "应用", "基于"}
CUE = re.compile(r"使用|采用|借助|通过|基于|实现|应用|用于|依赖|调用|构成|组成")


def _window(text: str, source: str, target: str) -> str | None:
    ps, pt = text.find(source), text.find(target)
    if ps < 0 or pt < 0:
        return None
    start = max(0, min(ps, pt) - 45)
    end = min(len(text), max(ps + len(source), pt + len(target)) + 85)
    snippet = re.sub(r"\s+", " ", text[start:end]).strip()
    return snippet or None


def _score(text: str, source: str, target: str) -> tuple[int, int]:
    ps, pt = text.find(source), text.find(target)
    distance = abs(ps - pt)
    cue = 1 if CUE.search(text) else 0
    return cue, -distance


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    data = get_full_graph()
    nodes = {n["id"]: n for n in data["nodes"]}
    missing = [
        edge for edge in data["edges"]
        if edge["relationship_name"] in SEMANTIC_RELATIONS
        and not (edge.get("evidence_text") or "").strip()
    ]
    if args.limit:
        missing = missing[:args.limit]

    conn = psycopg.connect(get_pgvector_dsn())
    cur = conn.cursor()
    cur.execute("SELECT id, chunk_text, metadata->>'chapter_path', metadata->>'source' FROM document_chunks")
    chunks = cur.fetchall()
    conn.close()

    plan = []
    for edge in missing:
        source = nodes[edge["source"]]["name"]
        target = nodes[edge["target"]]["name"]
        hits = []
        for cid, text, chapter, origin in chunks:
            window = _window(text, source, target)
            if window:
                hits.append((_score(text, source, target), cid, chapter, origin, window))
        if not hits:
            continue
        hits.sort(reverse=True)
        _, cid, chapter, origin, window = hits[0]
        plan.append({
            "source": source,
            "target": target,
            "relation": edge["relationship_name"],
            "source_chunk_id": str(cid),
            "chapter": chapter,
            "origin": origin,
            "evidence": window[:240],
        })

    print(f"semantic missing={len(missing)} candidates={len(plan)}")
    print(Counter(item["relation"] for item in plan))
    for item in plan[:8]:
        print(" ", item["relation"], item["source"], "->", item["target"], "|", item["chapter"], "|", item["evidence"][:90])
    if not args.apply:
        print("dry-run only; add --apply to write")
        return 0

    storage = AgeStorage()
    for item in plan:
        storage.update_edge_contract(
            item["source"], item["target"], item["relation"],
            evidence_text=item["evidence"],
            source_chunk_id=item["source_chunk_id"],
            confidence="medium",
            review_status="draft",
        )
    out = Path(r"G:\数媒\智教慧学-学生端\docs\audits\kg-baseline-2026-11-29\semantic-evidence-backfill-2026-11-30.json")
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"applied {len(plan)}; log={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

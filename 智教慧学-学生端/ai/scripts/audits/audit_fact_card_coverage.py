"""知识图谱事实卡覆盖率只读盘点。

用法（ai 目录下）：
    .venv/Scripts/python.exe scripts/audits/audit_fact_card_coverage.py
    .venv/Scripts/python.exe scripts/audits/audit_fact_card_coverage.py --graph kg_xxx --out ../docs/.../inventory.json
    .venv/Scripts/python.exe scripts/audits/audit_fact_card_coverage.py --verify-evidence

只读，不写 AGE 或业务表。输出盘点 JSON（默认到
``docs/audits/fact-cards-full-2026-12-17/inventory.json``），包含每个节点的分层、
存量卡片与候选讲义切片 ID；``--verify-evidence`` 回读全部 evidence 逐字校验。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age  # noqa: E402
from app.kg_pipeline.fact_card_contract import (  # noqa: E402
    CARD_TIERS,
    classify_card_tier,
    validate_evidence,
)
from app.kg_pipeline.primary_section import chapter_order  # noqa: E402
from app.kg_pipeline.queries import GraphQueryError, get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO_ROOT / "docs/audits/fact-cards-full-2026-12-17/inventory.json"
MAX_CANDIDATE_CHUNKS = 6
_KEYWORD_RE = re.compile(r"[A-Za-z0-9\u4e00-\u9fff]{2,}")


def _load_graph_meta(cur, graph_name: str) -> dict[str, Any]:
    cur.execute(
        "SELECT id, updated_at, node_count, edge_count FROM kg_graphs WHERE graph_name = %s",
        (graph_name,),
    )
    row = cur.fetchone()
    if not row:
        return {"id": None, "updated_at": None, "node_count": None, "edge_count": None}
    updated = row[1]
    return {
        "id": row[0],
        "updated_at": updated.isoformat() if hasattr(updated, "isoformat") else updated,
        "node_count": row[2],
        "edge_count": row[3],
    }


def _parse_metadata(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def load_lecture_chunks(cur, graph_id: int | None) -> list[dict[str, Any]]:
    """读取可作讲义证据的公开基准语料切片（排除 exam/video_note 与私有切片）。"""
    sql = (
        "SELECT id, chunk_text, metadata FROM document_chunks "
        "WHERE is_public = true AND COALESCE(metadata->>'source_type', '') = ''"
    )
    params: list[Any] = []
    if graph_id is not None:
        sql += " AND kg_graph_id = %s"
        params.append(graph_id)
    sql += " ORDER BY id ASC"
    cur.execute(sql, tuple(params))
    chunks: list[dict[str, Any]] = []
    for chunk_id, text, metadata in cur.fetchall():
        meta = _parse_metadata(metadata)
        headings = meta.get("heading_path") or []
        if not isinstance(headings, list):
            headings = []
        chunks.append({
            "id": int(chunk_id),
            "text": str(text or ""),
            "chapter_path": str(meta.get("chapter_path") or ""),
            "heading_path": [str(item).strip() for item in headings if str(item).strip()],
        })
    return chunks


def _chunk_in_section(chunk: dict[str, Any], section_name: str) -> bool:
    if not section_name:
        return False
    if section_name in chunk["heading_path"]:
        return True
    parts = [part.strip() for part in chunk["chapter_path"].split(">") if part.strip()]
    return section_name in parts


def _terms(text: Any, *, max_terms: int = 96) -> list[str]:
    terms: list[str] = []
    for token in _KEYWORD_RE.findall(str(text or "")):
        if len(token) >= 2 and token not in terms:
            terms.append(token)
        if len(token) >= 2:
            upper = min(4, len(token))
            for size in range(2, upper + 1):
                for index in range(0, len(token) - size + 1):
                    window = token[index:index + size]
                    if window not in terms:
                        terms.append(window)
        if len(terms) >= max_terms:
            break
    return terms[:max_terms]


def _keywords(node: dict[str, Any]) -> list[str]:
    return _terms(node.get("description") or "")


def _name_terms(name: str) -> list[str]:
    return _terms(name)


def _neighbor_sections(node: dict[str, Any], edges: list[dict[str, Any]],
                       nodes_by_id: dict[str, dict[str, Any]]) -> list[str]:
    node_id = str(node.get("id") or "")
    if not node_id:
        return []
    prioritized: list[tuple[int, str]] = []
    for edge in edges:
        source = str(edge.get("source") or "")
        target = str(edge.get("target") or "")
        if source == node_id and target != node_id:
            other_id = target
            priority = 1 if edge.get("relationship_name") == "包含" else 2
        elif target == node_id and source != node_id:
            other_id = source
            priority = 0 if edge.get("relationship_name") == "包含" else 2
        else:
            continue
        other = nodes_by_id.get(other_id) or {}
        section = str(other.get("primary_section_name") or other.get("primary_chapter_name") or "")
        if section:
            prioritized.append((priority, section))
    sections: list[str] = []
    for _, section in sorted(prioritized, key=lambda item: item[0]):
        if section not in sections:
            sections.append(section)
    return sections


def select_candidate_chunks(
    node: dict[str, Any],
    chunks: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
) -> list[int]:
    """为节点挑 2～6 个候选讲义切片：名称/描述命中优先，兼顾所属小节与邻居小节。"""
    name = str(node.get("name") or "").strip()
    name_terms = _name_terms(name)
    keywords = _keywords(node)
    section_name = str(node.get("primary_section_name") or "")
    chapter_name = str(node.get("primary_chapter_name") or "")
    neighbor_sections = _neighbor_sections(node, edges, nodes_by_id)
    scored: list[tuple[int, int, int]] = []
    for chunk in chunks:
        text = chunk["text"]
        score = 0
        if name and name in text:
            score += 1000
        name_matched = sum(
            min(20, len(term) * 5) for term in name_terms if term != name and term in text
        )
        score += name_matched
        keyword_score = 0
        for term in keywords:
            if term in text:
                keyword_score += min(6, len(term))
        score += min(30, keyword_score * 2)
        in_section = bool(section_name) and _chunk_in_section(chunk, section_name)
        in_chapter = bool(chapter_name) and _chunk_in_section(chunk, chapter_name)
        in_neighbor = any(_chunk_in_section(chunk, sec) for sec in neighbor_sections)
        if in_section:
            score += 25
        elif in_chapter:
            score += 16
        if in_neighbor:
            score += 12
        if score <= 0:
            continue
        tie = 0 if in_section else (1 if in_chapter else (2 if in_neighbor else 3))
        scored.append((-score, tie, chunk["id"]))
    scored.sort()
    return [chunk_id for _, _, chunk_id in scored[:MAX_CANDIDATE_CHUNKS]]


def _chapter_for_node(node: dict[str, Any]) -> str:
    for key in ("primary_chapter_name", "primary_section_name"):
        value = str(node.get(key) or "").strip()
        if value:
            return value
    if node.get("type") == "Chapter":
        return str(node.get("name") or "")
    return "数据结构"


def _sort_key(entry: dict[str, Any]) -> tuple[Any, ...]:
    chapter = str(entry.get("chapter") or "")
    if entry.get("chapter_kind") == "root" or chapter == "数据结构":
        order = -1
    else:
        order = chapter_order(chapter)
    return (order, str(entry.get("primary_section_name") or ""), str(entry.get("name") or ""),
            str(entry.get("uid") or ""), str(entry.get("id") or ""))


def build_inventory(
    data: dict[str, Any],
    graph_name: str,
    graph_meta: dict[str, Any],
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    nodes = data.get("nodes") or []
    edges = data.get("edges") or []
    nodes_by_id = {str(n.get("id")): n for n in nodes if n.get("id")}
    entries: list[dict[str, Any]] = []
    no_candidate: list[dict[str, Any]] = []
    for node in nodes:
        tier, reason = classify_card_tier(node)
        cards = node.get("fact_cards") or []
        candidates = select_candidate_chunks(node, chunks, edges, nodes_by_id)
        entry = {
            "uid": node.get("uid"),
            "id": node.get("id"),
            "name": node.get("name"),
            "type": node.get("type"),
            "node_role": node.get("node_role"),
            "chapter_kind": node.get("chapter_kind"),
            "primary_section_uid": node.get("primary_section_uid"),
            "primary_section_name": node.get("primary_section_name"),
            "primary_chapter_name": node.get("primary_chapter_name"),
            "description": node.get("description") or "",
            "chapter": _chapter_for_node(node),
            "has_card": bool(cards),
            "existing_count": len(cards),
            "tier": tier,
            "tier_reason": reason,
            "candidate_chunk_ids": candidates,
        }
        entries.append(entry)
        if not candidates:
            no_candidate.append({
                "name": entry["name"], "uid": entry["uid"], "tier": tier,
                "tier_reason": reason,
            })
    entries.sort(key=_sort_key)
    has_card = sum(1 for item in entries if item["has_card"])
    by_tier = {tier: sum(1 for item in entries if item["tier"] == tier) for tier in CARD_TIERS}
    by_tier_missing = {
        tier: sum(1 for item in entries if item["tier"] == tier and not item["has_card"])
        for tier in CARD_TIERS
    }
    return {
        "graph_name": graph_name,
        "graph_id": graph_meta.get("id"),
        "graph_updated_at": graph_meta.get("updated_at"),
        "total_nodes": len(entries),
        "total_edges": len(edges),
        "has_card": has_card,
        "missing": len(entries) - has_card,
        "by_tier": by_tier,
        "by_tier_missing": by_tier_missing,
        "evidence_pool_size": len(chunks),
        "no_candidate_chunks": no_candidate,
        "nodes": entries,
    }


def verify_all_evidence(cur, data: dict[str, Any]) -> dict[str, Any]:
    """回读图中所有卡片 evidence：逐字、span、chapter_path 三项校验。"""
    nodes = data.get("nodes") or []
    checked_cards = 0
    checked_evidence = 0
    failures: list[dict[str, Any]] = []
    for node in nodes:
        cards = node.get("fact_cards") or []
        for card_index, card in enumerate(cards):
            checked_cards += 1
            raw_evidence = card.get("evidence") or []
            try:
                enriched = validate_evidence(cur, card)
            except ValueError as exc:
                failures.append({
                    "node": node.get("name"),
                    "card_index": card_index,
                    "chunk_id": None,
                    "reason": str(exc),
                })
                continue
            if len(raw_evidence) != len(enriched):
                failures.append({
                    "node": node.get("name"),
                    "card_index": card_index,
                    "chunk_id": None,
                    "reason": "evidence 数量不一致",
                })
                continue
            for index, (original, computed) in enumerate(zip(raw_evidence, enriched)):
                checked_evidence += 1
                reason = None
                if not isinstance(original, dict):
                    reason = "evidence 项不是对象"
                elif original.get("span") != computed.get("span"):
                    reason = (
                        f"span 不匹配: 存储 {original.get('span')} != 计算 {computed.get('span')}"
                    )
                elif original.get("chapter_path") != computed.get("chapter_path"):
                    reason = (
                        f"chapter_path 不匹配: 存储 {original.get('chapter_path')!r} "
                        f"!= 计算 {computed.get('chapter_path')!r}"
                    )
                elif original.get("quote") != computed.get("quote"):
                    reason = "quote 不一致"
                if reason:
                    failures.append({
                        "node": node.get("name"),
                        "card_index": card_index,
                        "evidence_index": index,
                        "chunk_id": computed.get("chunk_id"),
                        "reason": reason,
                    })
    return {
        "checked_cards": checked_cards,
        "checked_evidence": checked_evidence,
        "failure_count": len(failures),
        "failures": failures,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="知识图谱事实卡覆盖率只读盘点")
    parser.add_argument("--graph-name", "--graph", dest="graph_name", help="AGE 图名；省略时用默认图")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="盘点 JSON 输出路径")
    parser.add_argument("--verify-evidence", action="store_true", help="只读回读全部 evidence 并逐字校验")
    parser.add_argument("--verify-out", type=Path, help="evidence 校验结果 JSON 输出路径")
    args = parser.parse_args()

    try:
        storage = AgeStorage(graph_name=args.graph_name)
    except Exception as exc:  # noqa: BLE001
        print(f"图初始化失败: {exc}")
        return 1
    graph_name = storage._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    try:
        data = get_full_graph(graph_name)
    except GraphQueryError as exc:
        print(f"读取图谱失败: {exc}")
        return 1

    conn = connect_age()
    try:
        with conn.cursor() as cur:
            if args.verify_evidence:
                report = verify_all_evidence(cur, data)
                report["graph_name"] = graph_name
                if args.verify_out:
                    _write_json(args.verify_out, report)
                print(
                    f"graph={graph_name} cards={report['checked_cards']} "
                    f"evidence={report['checked_evidence']} failures={report['failure_count']}"
                )
                for item in report["failures"][:20]:
                    print(f"FAIL {item['node']} chunk={item.get('chunk_id')}: {item['reason']}")
                return 1 if report["failure_count"] else 0
            graph_meta = _load_graph_meta(cur, graph_name)
            chunks = load_lecture_chunks(cur, graph_meta.get("id"))
    finally:
        conn.close()

    inventory = build_inventory(data, graph_name, graph_meta, chunks)
    _write_json(args.out, inventory)
    print(
        f"graph={graph_name} nodes={inventory['total_nodes']} edges={inventory['total_edges']} "
        f"has_card={inventory['has_card']} missing={inventory['missing']}"
    )
    print(
        f"by_tier full={inventory['by_tier']['full']} light={inventory['by_tier']['light']} "
        f"missing_full={inventory['by_tier_missing']['full']} "
        f"missing_light={inventory['by_tier_missing']['light']} "
        f"evidence_pool={inventory['evidence_pool_size']} "
        f"no_candidate={len(inventory['no_candidate_chunks'])}"
    )
    print(f"out={args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

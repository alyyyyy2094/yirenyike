"""把事实卡写入 AGE 节点 `fact_cards` JSON 属性（默认 dry-run）。

事实卡必须能回到教材 chunk：本脚本复用 `fact_card_contract` 校验卡片字段与
逐字引文（并重算 span/chapter_path）；默认保留节点已有卡，只有显式
`--upgrade-existing` 才替换（写前生成 `--backup-out` 备份）。写入后 bump
`kg_graphs.updated_at`，让后端图快照缓存换 key 回源。

用法：
    python scripts/archive/apply_fact_cards.py --data ../docs/audits/.../fact-cards-core-2026-11-30.json
    python scripts/archive/apply_fact_cards.py --data ... --apply
    python scripts/archive/apply_fact_cards.py --data ... --dry-run 动作 + --backup-out ...
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.kg_pipeline.age_client import connect_age, execute_cypher  # noqa: E402
from app.kg_pipeline.fact_card_contract import (  # noqa: E402
    CARD_TIERS,
    REVIEW_STATUS,
    SOURCE_KIND,
    SOURCE_NOTE,
    validate_card_shape,
    validate_evidence,
)
from app.kg_pipeline.queries import _strip_agtype, parse_fact_cards  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA = REPO_ROOT / "docs/audits/kg-baseline-2026-11-29/fact-cards-core-2026-11-30.json"
LEGACY_SOURCE_KIND = "课程讲义/基准语料"
LEGACY_SOURCE_NOTES = {
    "引文逐字来自 corpus/数据结构教材.md 的 document_chunks；不是出版教材，也不是教师审校。",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def prepare_card(card: dict[str, Any], source_fields: dict[str, Any] | None = None) -> dict[str, Any]:
    """补齐旧数据文件的 card_tier 与来源元信息，不改变卡片要点内容。"""
    if not isinstance(card, dict):
        raise ValueError("卡片必须是对象")
    prepared = {**(source_fields or {}), **card}
    tier = prepared.get("card_tier")
    if not tier:
        prepared["card_tier"] = "full"
    if prepared.get("source_kind") in (None, "", LEGACY_SOURCE_KIND):
        prepared["source_kind"] = SOURCE_KIND
    if prepared.get("source_note") in (None, "") or prepared.get("source_note") in LEGACY_SOURCE_NOTES:
        prepared["source_note"] = SOURCE_NOTE
    if not prepared.get("review_status"):
        prepared["review_status"] = REVIEW_STATUS
    return prepared


def prepare_cards(data: dict[str, Any]) -> list[dict[str, Any]]:
    source_fields = {
        key: data[key]
        for key in ("source_kind", "source_note", "review_status")
        if data.get(key) is not None
    }
    return [prepare_card(card, source_fields) for card in (data.get("cards") or [])]


def decide_node_action(existing_cards: list[dict[str, Any]],
                       incoming_cards: list[dict[str, Any]], *, overwrite: bool) -> str:
    if not incoming_cards:
        return "SKIP"
    if existing_cards and not overwrite:
        return "KEEP"
    return "APPLY"


def load_nodes_state(cur, graph_name: str) -> dict[str, list[tuple[str, list[dict[str, Any]]]]]:
    """按节点名聚合 `(node_id, fact_cards)`；用于检测缺失/撞名与读取已有卡。"""
    execute_cypher(
        cur, graph_name,
        "MATCH (n:Entity) RETURN n.id, n.name, n.fact_cards",
        "id agtype, name agtype, fact_cards agtype",
    )
    rows = cur.fetchall()
    state: dict[str, list[tuple[str, list[dict[str, Any]]]]] = defaultdict(list)
    seen_ids: set[str] = set()
    for node_id, name, raw_cards in rows:
        nid = _strip_agtype(node_id)
        if nid in seen_ids:
            continue
        seen_ids.add(nid)
        node_name = _strip_agtype(name) or nid
        state[node_name].append((nid, parse_fact_cards(raw_cards)))
    return dict(state)


def build_backup_payload(state: dict[str, list[tuple[str, list[dict[str, Any]]]]]) -> dict[str, list[dict[str, Any]]]:
    backup: dict[str, list[dict[str, Any]]] = {}
    for name, entries in state.items():
        if entries:
            backup[name] = entries[0][1]
    return backup


def bump_graph_updated_at(cur, graph_name: str) -> tuple[str, str]:
    cur.execute("SELECT updated_at FROM kg_graphs WHERE graph_name = %s", (graph_name,))
    old_row = cur.fetchone()
    if not old_row:
        raise RuntimeError(f"kg_graphs 中找不到图 {graph_name}")
    old_value = old_row[0]
    cur.execute("UPDATE kg_graphs SET updated_at = now() WHERE graph_name = %s", (graph_name,))
    cur.execute("SELECT updated_at FROM kg_graphs WHERE graph_name = %s", (graph_name,))
    new_row = cur.fetchone()
    if not new_row:
        raise RuntimeError(f"kg_graphs 更新后找不到图 {graph_name}")

    def fmt(value: Any) -> str:
        return value.isoformat() if hasattr(value, "isoformat") else str(value)

    return fmt(old_value), fmt(new_row[0])


def _validate_incoming(cur, card: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    tier = str(card.get("card_tier") or "")
    if tier not in CARD_TIERS:
        return None, [f"未知 card_tier: {tier!r}"]
    errors = validate_card_shape(card, tier=tier)
    if errors:
        return None, errors
    try:
        enriched = validate_evidence(cur, card)
    except ValueError as exc:
        return None, [str(exc)]
    updated = {**card, "evidence": enriched}
    errors = validate_card_shape(updated, tier=tier)
    if errors:
        return None, errors
    return updated, []


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="把事实卡写入 AGE 节点 fact_cards（默认 dry-run）")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--allow-missing", action="store_true",
        help="节点缺失时跳过而不是中止（默认中止，避免部分写入）",
    )
    parser.add_argument("--graph-name", "--graph", dest="graph_name", help="AGE 图名；省略时用默认图")
    parser.add_argument("--backup-out", type=Path, help="写入前备份所有节点 fact_cards 原值的 JSON 路径")
    parser.add_argument(
        "--upgrade-existing", action="store_true",
        help="允许替换已有卡（默认保留已有卡；写入前必须先备份）",
    )
    return parser


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    args = build_parser().parse_args()

    data = json.loads(args.data.read_text(encoding="utf-8"))
    cards = prepare_cards(data)
    if not cards:
        print("没有事实卡可写")
        return 1

    storage = AgeStorage(graph_name=args.graph_name)
    graph_name = storage._graph_name
    if not graph_name:
        print("没有可用的知识图谱")
        return 1
    print(f"graph={graph_name} cards={len(cards)}")

    conn = connect_age()
    try:
        with conn.cursor() as cur:
            state = load_nodes_state(cur, graph_name)
            grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
            invalid_entries: list[dict[str, Any]] = []
            missing: list[str] = []
            for card in cards:
                node_name = str(card.get("node") or "").strip()
                if not node_name:
                    print("INVALID 缺少 node")
                    return 1
                nodes = state.get(node_name) or []
                if not nodes:
                    missing.append(node_name)
                    print(f"SKIP    {node_name} (missing)")
                    continue
                if len(nodes) > 1:
                    reason = f"同名节点冲突: {[nid for nid, _ in nodes]}"
                    print(f"INVALID {node_name} {reason}")
                    invalid_entries.append({
                        "node": node_name, "node_id": None, "action": "INVALID",
                        "cards": 0, "card_tier": card.get("card_tier"), "reason": reason,
                    })
                    continue
                updated, errors = _validate_incoming(cur, card)
                if errors:
                    reason = "；".join(errors)
                    print(f"INVALID {node_name} {reason}")
                    invalid_entries.append({
                        "node": node_name, "node_id": nodes[0][0], "action": "INVALID",
                        "cards": 0, "card_tier": card.get("card_tier"), "reason": reason,
                    })
                    continue
                grouped[node_name].append(updated)

            if missing and not args.allow_missing:
                print("存在未命中的节点，已中止；确认节点名或加 --allow-missing")
                return 1
            if invalid_entries:
                print("存在无效卡片或冲突节点，已中止；未写入任何节点")
                return 1
            if not grouped:
                print("没有可写入的节点")
                return 1

            actions: list[dict[str, Any]] = []
            for node_name, node_cards in grouped.items():
                node_id, existing_cards = state[node_name][0]
                action = decide_node_action(
                    existing_cards, node_cards, overwrite=args.upgrade_existing,
                )
                tiers = sorted({str(card.get("card_tier")) for card in node_cards})
                print(
                    f"{action:7} {node_name} -> {node_id} "
                    f"tier={','.join(tiers)} cards={len(node_cards)}"
                )
                actions.append({
                    "node": node_name,
                    "node_id": node_id,
                    "action": action,
                    "cards": len(node_cards),
                    "card_tier": tiers[0] if len(tiers) == 1 else tiers,
                    "timestamp": _now_iso(),
                })

            apply_entries = [item for item in actions if item["action"] == "APPLY"]
            if not args.apply:
                print("dry-run only; add --apply to write")
                return 0

            backup_path = args.backup_out or args.data.with_name("backup-before-apply.json")
            _atomic_write_json(backup_path, build_backup_payload(state))
            print(f"backup={backup_path}")

            old_updated = new_updated = None
            if apply_entries:
                with conn.transaction():
                    with conn.cursor() as write_cur:
                        for item in apply_entries:
                            node_name = item["node"]
                            node_id = item["node_id"]
                            node_cards = grouped[node_name]
                            execute_cypher(
                                write_cur, graph_name,
                                "MATCH (n:Entity {id: $id}) SET n.fact_cards = $cards RETURN n.id",
                                "id agtype",
                                {
                                    "id": node_id,
                                    "cards": json.dumps(node_cards, ensure_ascii=False),
                                },
                            )
                            rows = write_cur.fetchall()
                            if not rows:
                                raise RuntimeError(f"写入节点失败: {node_name}")
                        old_updated, new_updated = bump_graph_updated_at(write_cur, graph_name)
            log = args.data.with_name(f"{args.data.stem}-apply.json")
            _atomic_write_json(log, actions)
            print(
                f"applied={len(apply_entries)} kept={sum(1 for a in actions if a['action'] == 'KEEP')} "
                f"updated_at_before={old_updated} updated_at_after={new_updated}"
            )
            print(f"log={log}")
            if not apply_entries:
                print("没有 APPLY 节点；未修改 fact_cards，也未 bump 版本")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。

"""写入脚本管理的纯函数回归（不连真实库）。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "archive"))

import apply_fact_cards as apply  # noqa: E402
from app.kg_pipeline.fact_card_contract import (  # noqa: E402
    REVIEW_STATUS,
    SOURCE_KIND,
    SOURCE_NOTE,
)


class _FakeCursor:
    def __init__(self):
        self.queries = []
        self.updated = False
        self._rows = []

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        if sql.startswith("SELECT updated_at"):
            value = datetime(2026, 10, 1) if not self.updated else datetime(2026, 12, 17)
            self._rows = [(value,)]
        elif sql.startswith("UPDATE kg_graphs"):
            self.updated = True
            self._rows = []
        else:
            self._rows = []

    def fetchone(self):
        return self._rows[0] if self._rows else None


def test_prepare_cards_defaults_and_legacy_metadata():
    data = {
        "source_kind": SOURCE_KIND,
        "source_note": SOURCE_NOTE,
        "review_status": REVIEW_STATUS,
        "cards": [
            {
                "node": "旧卡", "summary": "原要点", "conditions": [], "complexity": {},
                "steps": [], "invariants": [], "common_errors": [], "exam_tips": [],
                "evidence": [{"chunk_id": 1, "quote": "原文"}],
            },
            {
                "node": "旧元数据卡", "summary": "原要点", "conditions": [], "complexity": {},
                "steps": [], "invariants": [], "common_errors": [], "exam_tips": [],
                "source_kind": "课程讲义/基准语料",
                "source_note": "引文逐字来自 corpus/数据结构教材.md 的 document_chunks；不是出版教材，也不是教师审校。",
                "evidence": [{"chunk_id": 1, "quote": "原文"}],
            },
        ],
    }
    cards = apply.prepare_cards(data)
    assert cards[0]["card_tier"] == "full"
    assert cards[0]["source_kind"] == SOURCE_KIND
    assert cards[0]["source_note"] == SOURCE_NOTE
    assert cards[0]["review_status"] == REVIEW_STATUS
    assert cards[1]["card_tier"] == "full"
    assert cards[1]["source_kind"] == SOURCE_KIND
    assert cards[1]["source_note"] == SOURCE_NOTE
    assert cards[0]["summary"] == "原要点"


def test_decide_node_action():
    card = [{"node": "x"}]
    assert apply.decide_node_action([], card, overwrite=False) == "APPLY"
    assert apply.decide_node_action([{"node": "x"}], card, overwrite=False) == "KEEP"
    assert apply.decide_node_action([{"node": "x"}], card, overwrite=True) == "APPLY"
    assert apply.decide_node_action([], [], overwrite=False) == "SKIP"


def test_build_backup_payload_and_write(tmp_path):
    state = {
        "快速排序": [("id-1", [{"node": "快速排序", "summary": "old"}])],
        "无卡节点": [("id-2", [])],
    }
    payload = apply.build_backup_payload(state)
    assert payload == {
        "快速排序": [{"node": "快速排序", "summary": "old"}],
        "无卡节点": [],
    }
    path = tmp_path / "backup-before-apply.json"
    apply._atomic_write_json(path, payload)
    assert json.loads(path.read_text(encoding="utf-8")) == payload


def test_bump_graph_updated_at_executes_update_and_returns_before_after():
    cursor = _FakeCursor()
    before, after = apply.bump_graph_updated_at(cursor, "kg_test")
    assert before == "2026-10-01T00:00:00"
    assert after == "2026-12-17T00:00:00"
    updates = [(sql, params) for sql, params in cursor.queries if sql.startswith("UPDATE kg_graphs")]
    assert updates == [("UPDATE kg_graphs SET updated_at = now() WHERE graph_name = %s", ("kg_test",))]


def test_build_parser_supports_legacy_and_new_flags():
    parser = apply.build_parser()
    legacy = parser.parse_args(["--data", "cards.json", "--apply", "--allow-missing"])
    assert legacy.apply and legacy.allow_missing and not legacy.upgrade_existing
    assert legacy.backup_out is None and legacy.graph_name is None
    new = parser.parse_args([
        "--data", "cards.json", "--apply", "--upgrade-existing",
        "--backup-out", "backup.json", "--graph-name", "kg_test",
    ])
    assert new.upgrade_existing
    assert new.backup_out == Path("backup.json")
    assert new.graph_name == "kg_test"

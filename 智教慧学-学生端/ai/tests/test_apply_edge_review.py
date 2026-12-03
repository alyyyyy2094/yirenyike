"""关系边复核应用脚本的纯函数回归。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "archive"))

import apply_edge_review as review  # noqa: E402


def _pair():
    return {("a", "b"): [{
        "relationship_name": "使用", "description": "A 使用 B",
        "source_chunk_id": "12", "evidence_text": "旧证据",
        "confidence": "medium", "review_status": "draft", "relation_version": "1",
    }]}


def test_fix_evidence_updates_quote_and_review_status():
    pairs = _pair()
    review._apply_one(pairs, {
        "source": "a", "target": "b", "relation": "使用",
        "decision": "fix_evidence", "evidence_chunk_id": 12,
        "evidence_quote": "新证据", "confidence": "high", "review_status": "reviewed",
    }, "kg_test")
    rel = pairs[("a", "b")][0]
    assert rel["evidence_text"] == "新证据"
    assert rel["review_status"] == "reviewed"
    assert rel["confidence"] == "high"


def test_fix_relation_renames_same_pair():
    pairs = _pair()
    review._apply_one(pairs, {
        "source": "a", "target": "b", "relation": "使用",
        "decision": "fix_relation", "new_relation": "基于",
        "evidence_chunk_id": 12, "evidence_quote": "新证据",
    }, "kg_test")
    assert pairs[("a", "b")][0]["relationship_name"] == "基于"


def test_fix_relation_without_quote_stays_draft():
    pairs = _pair()
    review._apply_one(pairs, {
        "source": "a", "target": "b", "relation": "使用",
        "decision": "fix_relation", "new_relation": "基于",
    }, "kg_test")
    rel = pairs[("a", "b")][0]
    assert rel["relationship_name"] == "基于"
    assert rel["review_status"] == "draft"


def test_fix_relation_can_move_endpoints():
    pairs = _pair()
    review._apply_one(pairs, {
        "source": "a", "target": "b", "relation": "使用",
        "decision": "fix_relation", "new_relation": "包含",
        "new_source": "b", "new_target": "a",
        "evidence_chunk_id": 12, "evidence_quote": "新证据",
    }, "kg_test")
    assert pairs[("a", "b")] == []
    moved = pairs[("b", "a")][0]
    assert moved["relationship_name"] == "包含"


def test_delete_removes_only_named_relation():
    pairs = _pair()
    pairs[("a", "b")].append({"relationship_name": "包含", "description": ""})
    review._apply_one(pairs, {
        "source": "a", "target": "b", "relation": "使用", "decision": "delete",
    }, "kg_test")
    assert [rel["relationship_name"] for rel in pairs[("a", "b")]] == ["包含"]


def test_fix_direction_moves_relation_to_reversed_pair():
    pairs = _pair()
    review._apply_one(pairs, {
        "source": "a", "target": "b", "relation": "使用",
        "decision": "fix_direction",
    }, "kg_test")
    assert pairs[("a", "b")] == []
    moved = pairs[("b", "a")][0]
    assert moved["relationship_name"] == "使用"
    assert moved["evidence_text"] == "旧证据"

"""事实卡合同模块单元测试（纯逻辑 + 假游标，不连真实库）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.fact_card_contract import (  # noqa: E402
    CARD_TIERS,
    FULL_REQUIRED,
    LIGHT_REQUIRED,
    REVIEW_STATUS,
    SOURCE_KIND,
    SOURCE_NOTE,
    classify_card_tier,
    merge_node_cards,
    resolve_card_tier,
    validate_card_shape,
    validate_evidence,
)


def _full_card(**overrides):
    card = {
        "node": "快速排序",
        "chapter": "第8章 排序",
        "card_tier": "full",
        "summary": "基于分治和划分的交换排序。",
        "conditions": ["可比较元素"],
        "complexity": {"time": "平均 O(n log n)", "space": "O(log n)"},
        "steps": ["选枢轴", "划分", "递归"],
        "invariants": ["枢轴就位"],
        "common_errors": ["划分边界写错"],
        "exam_tips": ["先画一趟划分"],
        "evidence": [{"chunk_id": 201, "quote": "快速排序原文"}],
        "source_kind": SOURCE_KIND,
        "source_note": SOURCE_NOTE,
        "review_status": REVIEW_STATUS,
    }
    card.update(overrides)
    return card


def _light_card(**overrides):
    card = {
        "node": "第3章 栈和队列",
        "chapter": "第3章 栈和队列",
        "card_tier": "light",
        "summary": "本章介绍栈与队列两种受限线性表。",
        "conditions": [],
        "complexity": {},
        "steps": [],
        "invariants": [],
        "common_errors": [],
        "exam_tips": [],
        "evidence": [{"chunk_id": 60, "quote": "栈和队列原文"}],
        "source_kind": SOURCE_KIND,
        "source_note": SOURCE_NOTE,
        "review_status": REVIEW_STATUS,
    }
    card.update(overrides)
    return card


class _FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.executed = []
        self._row = None

    def execute(self, sql, params):
        self.executed.append((sql, params))
        self._row = self.rows.get(params[0])

    def fetchone(self):
        return self._row


def test_constants_and_required_fields():
    assert CARD_TIERS == ("full", "light")
    assert FULL_REQUIRED == LIGHT_REQUIRED
    for field in (
        "node", "chapter", "card_tier", "summary", "conditions", "complexity",
        "steps", "invariants", "common_errors", "exam_tips", "evidence",
        "source_kind", "source_note", "review_status",
    ):
        assert field in FULL_REQUIRED
    assert REVIEW_STATUS == "unreviewed"
    assert SOURCE_KIND == "course_corpus"
    assert "不是带出版社" in SOURCE_NOTE


@pytest.mark.parametrize(
    "node, expected",
    [
        ({"type": "Chapter", "name": "第3章 栈和队列"}, "light"),
        ({"type": "Concept", "node_role": "section", "name": "任意"}, "light"),
        ({"type": "Concept", "node_role": "note", "name": "任意"}, "light"),
        ({"type": "Concept", "node_role": "alias", "name": "BFS"}, "light"),
        ({"type": "DataStructure", "node_role": "category", "name": "图"}, "light"),
        ({"type": "Concept", "node_role": "external", "name": "布隆过滤器"}, "light"),
        (
            {"type": "Concept", "chapter_kind": "canonical", "name": "3.1 栈"},
            "light",
        ),
        (
            {"type": "Concept", "chapter_kind": "root", "name": "数据结构"},
            "full",
        ),
        (
            {"type": "Concept", "chapter_kind": "canonical", "node_role": "section", "name": "3.1 栈"},
            "light",
        ),
        ({"type": "Concept", "name": "栈"}, "full"),
        ({"type": "Algorithm", "name": "快速排序"}, "full"),
        ({"type": "DataStructure", "name": "队列"}, "full"),
        ({"type": "Principle", "name": "时间复杂度"}, "full"),
        ({"type": "Technology", "name": "哈希"}, "full"),
        ({"type": "Term", "name": "噪声"}, "light"),
        ({"type": "Unknown", "name": "未知"}, "light"),
    ],
)
def test_classify_card_tier_priority(node, expected):
    tier, reason = classify_card_tier(node)
    assert tier == expected
    assert reason


def test_classify_chapter_by_name_only_when_role_missing():
    node = {"type": "Concept", "chapter_kind": "canonical", "node_role": "external", "name": "第1章 绪论"}
    assert classify_card_tier(node)[0] == "light"
    node2 = {"type": "Concept", "chapter_kind": "canonical", "node_role": "other", "name": "第1章 绪论"}
    assert classify_card_tier(node2)[0] == "full"
    node3 = {"type": "Concept", "chapter_kind": "canonical", "node_role": None, "name": "第1章 绪论"}
    assert classify_card_tier(node3)[0] == "light"


def test_full_card_shape_passes_and_reports_problems():
    card = _full_card()
    assert validate_card_shape(card, tier="full") == []
    bad = _full_card(summary="x" * 121, review_status="reviewed", source_kind="book")
    errors = validate_card_shape(bad, tier="full")
    assert any("summary" in err for err in errors)
    assert any("review_status" in err for err in errors)
    assert any("source_kind" in err for err in errors)
    missing = _full_card()
    del missing["steps"]
    assert any("缺少字段" in err for err in validate_card_shape(missing, tier="full"))
    wrong_tier = _full_card(card_tier="light")
    assert validate_card_shape(wrong_tier, tier="full")


def test_light_card_shape_rejects_filled_fields_and_long_summary():
    card = _light_card()
    assert validate_card_shape(card, tier="light") == []
    bad = _light_card(summary="x" * 81, steps=["硬凑一步"], complexity={"time": "O(1)"})
    errors = validate_card_shape(bad, tier="light")
    assert any("summary" in err for err in errors)
    assert any("steps" in err for err in errors)
    assert any("complexity" in err for err in errors)
    assert validate_card_shape(_light_card(common_errors=["x"]), tier="light")
    assert validate_card_shape(_light_card(card_tier="full"), tier="light")


def test_evidence_list_and_span_shape():
    assert validate_card_shape(_full_card(evidence=[]), tier="full")
    assert validate_card_shape(_full_card(evidence=[{"chunk_id": True, "quote": "x"}]), tier="full")
    assert validate_card_shape(
        _full_card(evidence=[{"chunk_id": 1, "quote": "x", "span": [5, 3]}]), tier="full"
    )
    assert validate_card_shape(
        _full_card(evidence=[{"chunk_id": 1, "quote": "x", "span": [0, 1]}]), tier="full"
    ) == []


def test_validate_evidence_computes_span_and_chapter_path():
    cursor = _FakeCursor({7: ("前面的文字 逐字引文 后面的文字", "数据结构 > 第3章 栈和队列")})
    card = _light_card(evidence=[{"chunk_id": 7, "quote": "逐字引文", "span": [0, 0]}])
    enriched = validate_evidence(cursor, card)
    assert enriched == [{
        "chunk_id": 7,
        "quote": "逐字引文",
        "span": [6, 10],
        "chapter_path": "数据结构 > 第3章 栈和队列",
    }]
    assert cursor.executed[0][1] == (7,)


def test_validate_evidence_fails_on_missing_chunk_or_quote():
    card = _light_card(evidence=[{"chunk_id": 99, "quote": "逐字引文"}])
    with pytest.raises(ValueError, match="不存在"):
        validate_evidence(_FakeCursor({}), card)
    cursor = _FakeCursor({7: ("原文里没有这句话", "章节")})
    with pytest.raises(ValueError, match="找不到逐字引文"):
        validate_evidence(cursor, _light_card(evidence=[{"chunk_id": 7, "quote": "改写引文"}]))


def test_validate_evidence_rejects_empty_or_too_many():
    cursor = _FakeCursor({})
    with pytest.raises(ValueError):
        validate_evidence(cursor, _light_card(evidence=[]))
    with pytest.raises(ValueError):
        validate_evidence(cursor, _light_card(evidence=[
            {"chunk_id": i, "quote": "x"} for i in range(4)
        ]))


def test_merge_node_cards_keeps_existing_unless_overwrite():
    existing = [_full_card(node="旧卡")]
    incoming = [_full_card(node="新卡")]
    assert merge_node_cards(existing, incoming, overwrite=False) == existing
    assert merge_node_cards(existing, incoming, overwrite=True) == incoming
    assert merge_node_cards([], incoming, overwrite=False) == incoming
    assert merge_node_cards(None, incoming, overwrite=False) == incoming
    assert merge_node_cards(existing, [], overwrite=True) == []


def test_resolve_card_tier_legacy_compat():
    legacy = _full_card()
    legacy.pop("card_tier")
    assert resolve_card_tier(legacy) == "full"
    assert resolve_card_tier(legacy, {"type": "Concept"}) == "full"
    assert resolve_card_tier(legacy, {"type": "Chapter", "name": "第1章"}) == "light"
    assert resolve_card_tier({"card_tier": "light"}) == "light"

"""章节归属只读派生回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "archive"))

import backfill_primary_sections as backfill  # noqa: E402

from app.kg_pipeline.primary_section import derive_primary_sections  # noqa: E402


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter"},
        {"id": "ch1", "name": "第1章 绪论", "type": "Chapter"},
        {"id": "s11", "name": "1.1 基本概念", "type": "Chapter"},
        {"id": "note", "name": "我的排序笔记", "type": "Chapter"},
        {"id": "a", "name": "A", "type": "Concept"},
        {"id": "b", "name": "B", "type": "Concept"},
        {"id": "c", "name": "C", "type": "Concept"},
    ]
    edges = [
        ("root", "ch1", "包含"),
        ("ch1", "s11", "包含"),
        ("root", "note", "包含"),
        ("s11", "a", "包含"),
        ("ch1", "a", "包含"),
        ("note", "b", "包含"),
        ("ch1", "c", "包含"),
    ]
    return nodes, edges


def test_chapter_kinds_and_primary_section():
    nodes, edges = _graph()
    derived = derive_primary_sections(nodes, edges)

    assert derived["root"]["chapter_kind"] == "root"
    assert derived["ch1"]["chapter_kind"] == "canonical"
    assert derived["s11"]["chapter_kind"] == "canonical"
    assert derived["note"]["chapter_kind"] == "note"

    # A 同时挂 1.1 和第1章，主归属取教材序更小的 1.1
    assert derived["a"]["primary_section_uid"] == "s11"
    assert derived["a"]["primary_chapter_uid"] == "ch1"
    # B 只挂笔记章，笔记章上溯不到规范章 → 无主归属
    assert derived["b"]["primary_section_uid"] is None
    # C 直接挂第1章
    assert derived["c"]["primary_chapter_uid"] == "ch1"


def test_explicit_primary_section_wins():
    nodes, edges = _graph()
    nodes[4]["primary_section_uid"] = "ch1"
    derived = derive_primary_sections(nodes, edges)
    assert derived["a"]["primary_section_uid"] == "ch1"


def test_cycle_safe():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter"},
        {"id": "x", "name": "第1章 甲", "type": "Chapter"},
        {"id": "y", "name": "第2章 乙", "type": "Chapter"},
        {"id": "a", "name": "A", "type": "Concept"},
    ]
    edges = [
        ("root", "x", "包含"),
        ("root", "y", "包含"),
        ("x", "y", "包含"),
        ("y", "x", "包含"),
        ("x", "a", "包含"),
    ]
    derived = derive_primary_sections(nodes, edges)
    assert derived["a"]["primary_chapter_uid"] in {"x", "y"}


def test_backfill_build_updates_reuses_same_derivation():
    nodes, edges = _graph()
    updates = {item["id"]: item for item in backfill.build_updates(nodes, edges)}
    assert updates["a"]["primary_section_uid"] == "s11"
    assert updates["note"]["chapter_kind"] == "note"
    assert updates["root"]["chapter_kind"] == "root"

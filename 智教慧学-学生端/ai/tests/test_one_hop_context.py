"""受限 1-hop 上下文过滤回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.neighbors import extract_neighborhood
from app.kg_pipeline.one_hop_context import select_one_hop


def _nodes():
    return {
        "tree": {"id": "tree", "name": "树", "type": "DataStructure"},
        "bt": {"id": "bt", "name": "二叉树", "type": "DataStructure"},
        "bst": {"id": "bst", "name": "二叉排序树", "type": "DataStructure"},
        "ch5": {"id": "ch5", "name": "第5章 树和二叉树", "type": "Chapter", "chapter_kind": "canonical"},
        "note": {"id": "note", "name": "二叉树笔记", "type": "Concept"},
    }


def _edge(source, target, relation, **extra):
    return {"source": source, "target": target, "relationship_name": relation, **extra}


def test_selects_fact_and_backbone_but_skips_pedagogy_by_default():
    edges = [
        _edge("tree", "bt", "依赖", layer="fact", review_status="reviewed",
              confidence="high", source_chunk_id="12", evidence_text="先学树再学二叉树"),
        _edge("ch5", "bt", "包含", layer="backbone"),
        _edge("note", "bt", "基于", layer="pedagogy", review_status="draft"),
    ]
    items = select_one_hop(_nodes(), edges, "bt")
    assert [item.node_id for item in items] == ["tree", "ch5"]
    assert items[0].relationship_name == "依赖"
    assert items[0].direction == "in"
    assert items[0].evidence == "先学树再学二叉树"
    assert items[1].relationship_name == "包含"


def test_include_pedagogy_and_direction_filter():
    edges = [
        _edge("tree", "bt", "依赖", layer="fact", review_status="reviewed",
              confidence="high", source_chunk_id="12", evidence_text="先学树"),
        _edge("bt", "bst", "依赖", layer="fact", review_status="reviewed",
              confidence="high", source_chunk_id="13", evidence_text="先学二叉树"),
        _edge("note", "bt", "基于", layer="pedagogy", review_status="draft"),
    ]
    out_items = select_one_hop(_nodes(), edges, "bt", direction="out")
    assert [item.node_id for item in out_items] == ["bst"]
    in_items = select_one_hop(_nodes(), edges, "bt", direction="in")
    assert [item.node_id for item in in_items] == ["tree"]
    all_items = select_one_hop(_nodes(), edges, "bt", include_pedagogy=True)
    assert {item.node_id for item in all_items} == {"tree", "bst", "note"}


def test_untrusted_prerequisite_is_not_hard_context():
    edges = [
        _edge("tree", "bt", "依赖", layer="pedagogy", review_status="draft",
              source_chunk_id="12", evidence_text="候选但未复核"),
    ]
    assert select_one_hop(_nodes(), edges, "bt") == []
    assert len(select_one_hop(_nodes(), edges, "bt", include_pedagogy=True)) == 1


def test_neighborhood_marks_only_fact_prerequisites():
    full = {
        "nodes": [
            {"id": "tree", "name": "树", "type": "Concept"},
            {"id": "bt", "name": "二叉树", "type": "Concept"},
            {"id": "note", "name": "笔记", "type": "Concept"},
        ],
        "edges": [
            _edge("tree", "bt", "依赖", layer="fact", review_status="reviewed"),
            _edge("note", "bt", "依赖", layer="pedagogy", review_status="draft"),
        ],
    }
    sub = extract_neighborhood(full, "bt", 10)
    edges = {edge["source"]: edge for edge in sub["edges"]}
    assert edges["tree"]["layer"] == "fact" and edges["tree"]["prerequisite"] is True
    assert edges["note"]["layer"] == "pedagogy" and edges["note"]["prerequisite"] is False


def test_center_can_be_name_and_unknown_raises():
    edges = [_edge("ch5", "bt", "包含", layer="backbone")]
    items = select_one_hop(_nodes(), edges, "二叉树")
    assert [item.node_id for item in items] == ["ch5"]
    try:
        select_one_hop(_nodes(), edges, "不存在")
    except ValueError as exc:
        assert "不存在" in str(exc)
    else:
        raise AssertionError("未知中心节点应报错")

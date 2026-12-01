"""边合同 v2 字段回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.edge_contract import (
    contract_fields,
    contract_for_kgedge,
    layer_for,
    make_edge_uid,
)
from app.kg_pipeline.models import EntityType, KGEdge


def test_contract_defaults_and_layer():
    structure = contract_fields(
        graph_name="g", source="章", target="知识点", relation="包含",
    )
    assert structure["layer"] == "backbone"
    assert structure["confidence"] == "high"
    assert structure["review_status"] == "derived"
    assert structure["relation_version"] == "2"

    dependency = contract_fields(
        graph_name="g", source="A", target="B", relation="依赖",
        evidence_text="教材原句", source_chunk_index=12,
    )
    assert dependency["layer"] == "pedagogy"
    assert dependency["source_chunk_id"] == "12"
    assert dependency["evidence_text"] == "教材原句"
    assert dependency["review_status"] == "draft"

    fact = contract_fields(
        graph_name="g", source="A", target="B", relation="依赖",
        evidence_text="教材原句", source_chunk_id="12",
        confidence="high", review_status="reviewed",
    )
    assert fact["layer"] == "fact"
    assert fact["confidence"] == "high"


def test_edge_uid_is_stable_and_relation_specific():
    a = make_edge_uid("g", "A", "B", "依赖")
    b = make_edge_uid("g", "A", "B", "依赖")
    c = make_edge_uid("g", "A", "B", "包含")
    assert a == b
    assert a != c


def test_contract_for_kgedge_preserves_fields():
    edge = KGEdge(
        source_node_id="A",
        target_node_id="B",
        relationship_name="使用",
        description="A 使用 B",
        source_chunk_index=3,
        evidence_text="原文",
        confidence="medium",
        review_status="reviewed",
    )
    contract = contract_for_kgedge(edge, "g")
    assert contract["source_chunk_id"] == "3"
    assert contract["evidence_text"] == "原文"
    assert contract["confidence"] == "medium"
    assert contract["review_status"] == "reviewed"
    assert contract["layer"] == "fact"
    assert layer_for("使用") == "pedagogy"

"""关系级合同与先修可信门禁回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.edge_contract import layer_for
from app.kg_pipeline.relation_specs import (
    CORE_CONTRACT_FIELDS,
    RELATION_SPECS,
    audit_relation_contract,
    is_trusted_prerequisite_edge,
    validate_relation_edge,
)


def _nodes():
    return {
        "root": {"id": "root", "name": "数据结构", "type": "Chapter"},
        "ch1": {"id": "ch1", "name": "第1章 绪论", "type": "Chapter"},
        "a": {"id": "a", "name": "A", "type": "Concept"},
        "b": {"id": "b", "name": "B", "type": "Concept"},
    }


def _edge(source, target, relation, **extra):
    return {"source": source, "target": target, "relationship_name": relation, **extra}


def _complete(edge):
    """补核心合同字段，避免合同完整度噪声干扰关系校验。"""
    return {
        "edge_uid": f"uid:{edge['source']}:{edge['target']}:{edge['relationship_name']}",
        "confidence": "high",
        "review_status": "reviewed",
        "layer": layer_for(
            edge["relationship_name"],
            evidence=edge.get("evidence_text") or edge.get("source_chunk_id"),
            review_status=edge.get("review_status", "reviewed"),
        ),
        "relation_version": "2",
        **edge,
    }


def test_specs_cover_known_relations_and_reuse_layer_mapping():
    expected = {"包含", "属于", "组成部分", "依赖", "前提", "使用", "实现", "应用", "基于"}
    assert set(RELATION_SPECS) == expected
    for name, spec in RELATION_SPECS.items():
        assert spec.name == name
        assert spec.layer == layer_for(name)
        assert spec.reversible is False
    assert RELATION_SPECS["依赖"].can_be_prerequisite is True
    assert RELATION_SPECS["包含"].can_be_prerequisite is False


def test_trusted_prerequisite_requires_review_evidence_and_confidence():
    base = _edge("a", "b", "依赖", review_status="reviewed", confidence="high",
                 source_chunk_id="12", evidence_text="原文")
    assert is_trusted_prerequisite_edge(base) is True
    assert is_trusted_prerequisite_edge({**base, "review_status": "draft"}) is False
    assert is_trusted_prerequisite_edge({**base, "source_chunk_id": "",
                                         "evidence_text": ""}) is False
    assert is_trusted_prerequisite_edge({**base, "confidence": "low"}) is False
    assert is_trusted_prerequisite_edge(_edge("a", "b", "使用", **{
        key: base[key] for key in ("review_status", "confidence", "source_chunk_id", "evidence_text")
    })) is False


def test_validate_flags_domain_range_direction_and_evidence():
    nodes = _nodes()
    cases = [
        (_edge("ch1", "a", "属于"), "direction_source_chapter"),
        (_edge("a", "ch1", "依赖"), "direction_target_chapter"),
        (_edge("a", "a", "使用"), "self_loop"),
        (_edge("a", "b", "应用"), "pedagogy_only"),
        (_edge("a", "b", "应用", layer="fact"), "semantic_missing_evidence"),
        (_edge("a", "b", "不存在的关"), "unknown_relation"),
    ]
    for edge, code in cases:
        codes = [item["code"] for item in validate_relation_edge(edge, nodes)]
        assert code in codes, (edge, codes)

    pedagogy = validate_relation_edge(_edge("a", "b", "应用"), nodes)
    assert all(item["severity"] == "medium" for item in pedagogy)


def test_contains_allows_topic_composition_between_concepts():
    """包含不再只限章→知识点；概念间主题组成是合法的，不报 domain 错。"""
    nodes = _nodes()
    codes = [
        item["code"]
        for item in validate_relation_edge(_edge("a", "b", "包含"), nodes)
    ]
    assert codes == []


def test_audit_counts_contract_and_review_queue():
    nodes = _nodes()
    edges = [
        _complete(_edge("ch1", "a", "包含")),
        _complete(_edge("a", "b", "依赖", source_chunk_id="12", evidence_text="原文")),
        _edge("a", "b", "使用"),  # 缺合同字段 + 缺证据
    ]
    report = audit_relation_contract(nodes, edges)
    assert report["relations"]["包含"] == 1
    assert report["contract"]["edges"] == 3
    assert report["contract"]["missing"] == 1
    assert report["contract"]["missing_fields"]
    assert report["prerequisite_gate"] == {
        "edges": 1, "trusted": 1, "untrusted": 0, "trusted_ratio": 1.0,
    }
    assert report["by_severity"]["medium"] >= 1
    assert any(item["relation"] == "使用" for item in report["review_queue"])


def test_audit_expands_multi_relation_edges_and_tuple_input():
    nodes = _nodes()
    edges = [{
        "source": "a", "target": "b", "relationship_name": "包含",
        **{field: "x" for field in CORE_CONTRACT_FIELDS},
        "relations": [
            {"relationship_name": "包含", "description": ""},
            {"relationship_name": "依赖", "review_status": "reviewed",
             "confidence": "high", "source_chunk_id": "12",
             "evidence_text": "原文", "layer": "fact"},
        ],
    }]
    report = audit_relation_contract(nodes, edges)
    assert report["relations"] == {"依赖": 1, "包含": 1}
    assert report["prerequisite_gate"]["trusted"] == 1

    tuple_report = audit_relation_contract(nodes, [("ch1", "a", "包含")])
    assert tuple_report["relations"] == {"包含": 1}
    assert tuple_report["contract"]["missing"] == 1

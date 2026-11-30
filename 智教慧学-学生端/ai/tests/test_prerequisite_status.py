"""先修三态派生回归：只有可信先修边才算 known。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.prerequisite_status import derive_prerequisite_status


def test_known_unknown_none():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter"},
        {"id": "base", "name": "逻辑结构", "type": "Concept"},
        {"id": "a", "name": "线性表", "type": "DataStructure"},
        {"id": "b", "name": "栈", "type": "DataStructure"},
        {"id": "c", "name": "图的遍历", "type": "Concept"},
    ]
    edges = [
        ("root", "a", "包含"),
        {
            "source": "a", "target": "b", "relationship_name": "依赖",
            "review_status": "reviewed", "confidence": "high",
            "source_chunk_id": "12", "evidence_text": "栈是线性表的特例",
        },
    ]
    status = derive_prerequisite_status(nodes, edges)
    assert status["base"] == "none"
    assert status["b"] == "known"
    assert status["a"] == "unknown"
    assert status["c"] == "unknown"
    assert "root" not in status


def test_draft_or_evidence_missing_does_not_unlock():
    nodes = [
        {"id": "a", "name": "A", "type": "Concept"},
        {"id": "b", "name": "B", "type": "Concept"},
    ]
    # 只有 draft、没有证据：只能进待审队列，不能标 known。
    assert derive_prerequisite_status(
        nodes,
        [{"source": "a", "target": "b", "relationship_name": "依赖",
          "review_status": "draft", "source_chunk_id": "12",
          "evidence_text": "原文"}],
    )["b"] == "unknown"
    # 已复核但无证据：仍不算可信先修。
    assert derive_prerequisite_status(
        nodes,
        [{"source": "a", "target": "b", "relationship_name": "依赖",
          "review_status": "reviewed", "confidence": "high"}],
    )["b"] == "unknown"
    # 已复核 + 证据 + 非低置信：才可信。
    assert derive_prerequisite_status(
        nodes,
        [{"source": "a", "target": "b", "relationship_name": "依赖",
          "review_status": "reviewed", "confidence": "medium",
          "source_chunk_id": "12", "evidence_text": "原文"}],
    )["b"] == "known"


def test_expands_multi_relation_edges():
    nodes = [
        {"id": "a", "name": "A", "type": "Concept"},
        {"id": "b", "name": "B", "type": "Concept"},
    ]
    edges = [{
        "source": "a", "target": "b", "relationship_name": "包含",
        "review_status": "reviewed", "confidence": "high",
        "source_chunk_id": "12", "evidence_text": "原文",
        "relations": [
            {"relationship_name": "包含", "description": ""},
            {"relationship_name": "依赖", "description": ""},
        ],
    }]
    status = derive_prerequisite_status(nodes, edges)
    assert status["b"] == "known"

"""先修三态派生回归。"""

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
        ("a", "b", "依赖"),
    ]
    status = derive_prerequisite_status(nodes, edges)
    assert status["base"] == "none"
    assert status["b"] == "known"
    assert status["a"] == "unknown"
    assert status["c"] == "unknown"
    assert "root" not in status


def test_expands_multi_relation_edges():
    nodes = [
        {"id": "a", "name": "A", "type": "Concept"},
        {"id": "b", "name": "B", "type": "Concept"},
    ]
    edges = [{
        "source": "a", "target": "b", "relationship_name": "包含",
        "relations": [
            {"relationship_name": "包含", "description": ""},
            {"relationship_name": "依赖", "description": ""},
        ],
    }]
    status = derive_prerequisite_status(nodes, edges)
    assert status["b"] == "known"

"""边分层迁移与节点类型迁移的纯函数回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.archive.migrate_edge_layers import build_updates
from scripts.archive.migrate_kg_node_types import build_updates as build_node_updates


def _edge(source, target, relation, **extra):
    return {"source": source, "target": target, "relationship_name": relation, **extra}


def test_build_updates_backbone_fact_and_pedagogy():
    data = {
        "edges": [
            _edge("第1章 绪论", "数据结构", "包含", layer="structure"),
            _edge(
                "栈", "线性表", "依赖", layer="prerequisite",
                source_chunk_id="58", evidence_text="栈是操作受限的线性表",
                review_status="reviewed", confidence="high",
            ),
            _edge(
                "队列", "线性表", "依赖", layer="prerequisite",
                source_chunk_id="58", evidence_text="队列是操作受限的线性表",
                review_status="draft", confidence="unknown",
            ),
            _edge("KMP算法", "串", "应用", layer="semantic"),
        ]
    }
    updates = build_updates(data)
    assert len(updates) == 4
    by_pair = {(item["source"], item["target"]): item for item in updates}
    assert by_pair[("第1章 绪论", "数据结构")]["layer"] == "backbone"
    assert by_pair[("栈", "线性表")]["layer"] == "fact"
    assert by_pair[("队列", "线性表")]["layer"] == "pedagogy"
    assert by_pair[("KMP算法", "串")]["layer"] == "pedagogy"
    assert all(item["relation_version"] == "2" for item in updates)


def test_build_updates_keeps_multi_relation_layers_independent():
    data = {
        "edges": [{
            "source": "图的遍历", "target": "深度优先搜索",
            "relationship_name": "包含", "layer": "structure",
            "relations": [
                {"relationship_name": "包含", "layer": "structure"},
                {
                    "relationship_name": "依赖", "layer": "prerequisite",
                    "source_chunk_id": "150", "evidence_text": "DFS 是图的遍历",
                    "review_status": "reviewed", "confidence": "high",
                },
            ],
        }]
    }
    updates = build_updates(data)
    assert len(updates) == 1
    assert updates[0]["after_layers"] == ["backbone", "fact"]
    assert updates[0]["layer"] == "backbone"


def test_build_node_updates_matches_type_and_rejects_drift():
    graph = {
        "nodes": [
            {"id": "n1", "name": "完美二叉树", "type": "Chapter"},
            {"id": "n2", "name": "布隆过滤器", "type": "Chapter"},
        ]
    }
    data = {"nodes": [
        {"name": "完美二叉树", "from_type": "Chapter", "to_type": "Concept"},
        {"name": "布隆过滤器", "from_type": "Chapter", "to_type": "Concept"},
    ]}
    updates = build_node_updates(data, graph)
    assert [item["to_type"] for item in updates] == ["Concept", "Concept"]

    graph["nodes"][0]["type"] = "Concept"
    try:
        build_node_updates(data, graph)
    except ValueError as exc:
        assert "不一致" in str(exc)
    else:
        raise AssertionError("类型漂移应中止")

"""anchor_role 归一化与主归属过滤回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.primary_section import derive_primary_sections
from scripts.archive.migrate_anchor_roles import build_updates


def _nodes():
    return {
        "ch1": {"id": "ch1", "name": "第1章 绪论", "type": "Chapter", "chapter_kind": "canonical"},
        "ch2": {"id": "ch2", "name": "第2章 线性表", "type": "Chapter", "chapter_kind": "canonical"},
        "a": {"id": "a", "name": "A", "type": "Concept"},
        "b": {"id": "b", "name": "B", "type": "Concept"},
    }


def _edge(source, target, relation="包含", **extra):
    return {"source": source, "target": target, "relationship_name": relation, **extra}


def test_build_updates_marks_primary_mention_hierarchy_and_composition():
    data = {
        "nodes": list(_nodes().values()),
        "edges": [
            _edge("ch1", "a"),
            _edge("ch2", "a"),
            _edge("ch1", "ch2"),
            _edge("b", "a"),
        ],
    }
    # 先给 a 一个显式主归属，避免依赖派生顺序
    data["nodes"][2]["primary_section_uid"] = "第1章 绪论"
    updates = build_updates(data)
    roles = {}
    for item in updates:
        for relation in item["relations"]:
            if relation.get("relationship_name") == "包含":
                roles[(item["source"], item["target"])] = relation.get("anchor_role")
    assert roles[("ch1", "a")] == "primary"
    assert roles[("ch2", "a")] == "mention"
    assert roles[("ch1", "ch2")] == "hierarchy"
    assert roles[("b", "a")] == "composition"


def test_derive_primary_sections_ignores_mention_anchor():
    nodes = list(_nodes().values())
    edges = [
        _edge("ch1", "a", anchor_role="mention"),
        _edge("ch2", "a", anchor_role="primary"),
    ]
    derived = derive_primary_sections(nodes, edges)
    assert derived["a"]["primary_section_uid"] == "ch2"

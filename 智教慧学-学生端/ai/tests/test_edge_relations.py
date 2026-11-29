"""同一对节点多关系保留/展开回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import networkx as nx

from app.kg_pipeline.edge_relations import (
    add_edge_relation,
    expand_edges,
    relations_json,
    relations_of,
)


def test_same_pair_keeps_all_relations_and_primary_stable():
    graph = nx.DiGraph()
    graph.add_node("a", name="A")
    graph.add_node("b", name="B")

    assert add_edge_relation(graph, "a", "b", "包含", "A包含B") is True
    assert add_edge_relation(graph, "a", "b", "依赖", "先学A再学B") is True
    assert add_edge_relation(graph, "a", "b", "包含", "重复") is False

    attrs = graph.edges["a", "b"]
    assert attrs["relationship_name"] == "包含"
    assert [item["relationship_name"] for item in relations_of(attrs)] == ["包含", "依赖"]
    assert len(expand_edges([{"source": "a", "target": "b", **attrs}])) == 2


def test_relations_of_reads_json_string_and_falls_back_to_primary():
    attrs = {
        "relationship_name": "依赖",
        "description": "旧边",
        "relations": '[{"relationship_name": "包含", "description": "包含"}]',
    }
    # 主关系在前：旧边的 relationship_name 是权威主关系
    assert [item["relationship_name"] for item in relations_of(attrs)] == ["依赖", "包含"]
    assert "包含" in relations_json(attrs)


def test_expand_edges_deduplicates_same_relation():
    edges = [
        {"source": "a", "target": "b", "relationship_name": "依赖", "description": "1"},
        {"source": "a", "target": "b", "relationship_name": "依赖", "description": "2"},
    ]
    assert len(expand_edges(edges)) == 1

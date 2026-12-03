"""全量建图写边幂等：同一对端点只 MERGE 一条 RELATION，不重复 CREATE。"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.storage import AgeStorage  # noqa: E402


class _FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeTransaction:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeConn:
    def cursor(self):
        return _FakeCursor()

    def transaction(self):
        return _FakeTransaction()

    def close(self):
        return None


def _graph():
    graph = nx.DiGraph()
    graph.add_node("ch", name="第1章 绪论", type="Chapter", description="")
    graph.add_node("a", name="A", type="Concept", description="")
    graph.add_node("b", name="B", type="Concept", description="")
    graph.add_edge(
        "a", "b",
        relationship_name="使用",
        description="A 使用 B",
        relations=[
            {"relationship_name": "使用", "description": "A 使用 B"},
            {"relationship_name": "基于", "description": "A 基于 B"},
        ],
        edge_uid="uid:a:b",
        confidence="high",
        review_status="reviewed",
        layer="semantic",
        relation_version="1",
    )
    return graph


def test_write_graph_merges_edge_by_endpoints():
    storage = object.__new__(AgeStorage)
    storage._graph_name = "kg_test_merge"
    storage._dsn = None
    storage._get_conn = lambda **_: _FakeConn()
    calls = []

    def fake_execute(cur, graph_name, query, columns, params=None):
        calls.append((query, params or {}))

    with patch("app.kg_pipeline.storage.execute_cypher", side_effect=fake_execute):
        storage.write_graph(_graph())
        storage.write_graph(_graph())

    merge_calls = [
        (query, params) for query, params in calls
        if "MERGE (a)-[r:RELATION]->(b)" in query
    ]
    assert len(merge_calls) == 2  # 两次写入都走 MERGE，而不是新增 CREATE
    assert all("CREATE (a)-[r" not in query for query, _ in merge_calls)
    set_calls = [
        (query, params) for query, params in calls
        if "SET r.relationship_name" in query
    ]
    assert len(set_calls) == 2
    query, params = set_calls[0]
    assert params["src"] == "a" and params["dst"] == "b"
    assert '"relationship_name": "使用"' in params["relations"]
    assert '"relationship_name": "基于"' in params["relations"]

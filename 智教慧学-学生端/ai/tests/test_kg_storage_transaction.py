"""建图写入单事务回归：成功提交、失败回滚、连接关闭。"""
from __future__ import annotations

from unittest.mock import patch

import networkx as nx
import pytest

from app.kg_pipeline.storage import AgeConnectionError, AgeStorage


class FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeTransaction:
    def __init__(self):
        self.entered = False
        self.exit_exc = None

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, exc_type, exc, tb):
        self.exit_exc = exc_type
        return False


class FakeConn:
    def __init__(self):
        self.tx = FakeTransaction()
        self.closed = False

    def transaction(self):
        return self.tx

    def cursor(self):
        return FakeCursor()

    def close(self):
        self.closed = True


def make_storage() -> AgeStorage:
    storage = object.__new__(AgeStorage)
    storage._graph_name = "kg_transaction_test"
    storage._dsn = "unused"
    return storage


def graph(nodes: int, edge: bool = True) -> nx.DiGraph:
    result = nx.DiGraph()
    for index in range(nodes):
        result.add_node(f"n{index}", name=f"N{index}", type="Concept", description="")
    if edge and nodes >= 2:
        result.add_edge("n0", "n1", relationship_name="使用", description="")
    return result


def test_write_graph_commits_single_transaction_and_closes():
    storage = make_storage()
    conn = FakeConn()
    calls = []

    def execute(cur, graph_name, query, columns, params=None):
        calls.append(query)

    with patch("app.kg_pipeline.storage.connect_age", return_value=conn) as connect, \
         patch("app.kg_pipeline.storage.execute_cypher", side_effect=execute):
        assert storage.write_graph(graph(2)) == 1

    assert connect.call_args.kwargs["autocommit"] is False
    assert conn.tx.entered is True
    assert conn.tx.exit_exc is None
    assert conn.closed is True
    assert any("MERGE (n:Entity" in query for query in calls)
    assert any("MERGE (a)-[r:RELATION]->(b)" in query for query in calls)


def test_write_graph_rolls_back_and_closes_on_mid_write_failure():
    storage = make_storage()
    conn = FakeConn()
    count = {"value": 0}

    def execute(*args, **kwargs):
        count["value"] += 1
        if count["value"] == 2:
            raise RuntimeError("mid-write failure")

    with patch("app.kg_pipeline.storage.connect_age", return_value=conn), \
         patch("app.kg_pipeline.storage.execute_cypher", side_effect=execute):
        with pytest.raises(AgeConnectionError):
            storage.write_graph(graph(3))

    assert conn.tx.entered is True
    assert conn.tx.exit_exc is RuntimeError
    assert conn.closed is True

"""KG 批量写图事务：成功提交，中途失败回滚，不留下半张图。"""
from unittest.mock import patch

import networkx as nx
import pytest

from app.kg_pipeline.storage import AgeConnectionError, AgeStorage


class _FakeCursor:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return _FakeCursor()

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def _graph() -> nx.DiGraph:
    graph = nx.DiGraph()
    graph.add_node("a", name="A", type="Concept", description="")
    graph.add_node("b", name="B", type="Concept", description="")
    graph.add_edge("a", "b", relationship_name="depends_on", description="")
    return graph


def test_write_graph_commits_once_and_closes_connection():
    conn = _FakeConnection()
    with patch("app.kg_pipeline.storage.connect_age", return_value=conn) as connect, \
            patch("app.kg_pipeline.storage.execute_cypher", return_value=None):
        storage = AgeStorage(dsn="host=test", graph_name="kg_test")
        assert storage.write_graph(_graph()) == 1

    assert connect.call_args.kwargs["autocommit"] is False
    assert conn.commits == 1
    assert conn.rollbacks == 0
    assert conn.closed is True


def test_write_graph_rolls_back_when_cypher_fails_midway():
    conn = _FakeConnection()
    with patch("app.kg_pipeline.storage.connect_age", return_value=conn), \
            patch("app.kg_pipeline.storage.execute_cypher",
                  side_effect=[None, RuntimeError("write interrupted")]):
        storage = AgeStorage(dsn="host=test", graph_name="kg_test")
        with pytest.raises(AgeConnectionError):
            storage.write_graph(_graph())

    assert conn.commits == 0
    assert conn.rollbacks == 1
    assert conn.closed is True


def test_write_graph_rolls_back_when_commit_fails():
    conn = _FakeConnection()
    conn.commit = lambda: (_ for _ in ()).throw(RuntimeError("commit failed"))
    with patch("app.kg_pipeline.storage.connect_age", return_value=conn), \
            patch("app.kg_pipeline.storage.execute_cypher", return_value=None):
        storage = AgeStorage(dsn="host=test", graph_name="kg_test")
        with pytest.raises(AgeConnectionError):
            storage.write_graph(_graph())

    assert conn.rollbacks == 1
    assert conn.closed is True

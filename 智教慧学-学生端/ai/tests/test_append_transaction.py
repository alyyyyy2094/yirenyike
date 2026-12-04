"""追加合并单事务回归（AM-01）

- 写入使用 autocommit=False，节点/边/别名/挂载边在同一事务内；
- 最后一条边失败时事务收到异常并回滚，连接关闭；
- 图名 advisory lock 在写入前获取；
- 浮动章节的 BGE 挂载计算在事务之外（避免长事务占用数据库锁）。
"""
from __future__ import annotations

from unittest.mock import patch

import networkx as nx
import pytest

from app.kg_pipeline import storage_append
from app.kg_pipeline.storage import AgeConnectionError
from app.kg_pipeline.storage_append import write_append


class _FakeCursor:
    def __init__(self, statements: list[tuple[str, object]]):
        self.statements = statements
        self.fetchall_result: list = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement, params=None):
        self.statements.append((str(statement), params))

    def fetchall(self):
        return self.fetchall_result

    def fetchone(self):
        return None


class _FakeTransaction:
    def __init__(self):
        self.entered = False
        self.exit_exc = None

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, exc_type, exc, tb):
        self.exit_exc = exc_type
        return False


class _FakeConnection:
    def __init__(self):
        self.statements: list[tuple[str, object]] = []
        self.cursor_obj = _FakeCursor(self.statements)
        self.tx = _FakeTransaction()
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cursor_obj

    def transaction(self):
        return self.tx

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


class _FakeStorage:
    _graph_name = "kg_append_tx_test"

    def __init__(self):
        self.conn = _FakeConnection()
        self.autocommit = None

    def _get_conn(self, **kwargs):
        self.autocommit = kwargs.get("autocommit")
        return self.conn


def _snapshot() -> dict:
    return {
        "node_info": {
            "第1章 绪论": {
                "name": "第1章 绪论", "type": "Chapter", "description": "基准章",
                "uid": "u-ch1", "aliases": [],
            },
            "链表": {
                "name": "链表", "type": "DataStructure", "description": "链式存储",
                "uid": "u-list", "aliases": [],
            },
        },
        "edge_keys": {("第1章 绪论", "链表", "包含")},
        "pair_relations": {},
    }


def _graph_with_two_edges() -> nx.DiGraph:
    graph = nx.DiGraph()
    graph.add_node("A", name="A", type="Concept", description="")
    graph.add_node("B", name="B", type="Concept", description="")
    graph.add_node("C", name="C", type="Concept", description="")
    graph.add_edge("A", "B", relationship_name="使用", description="")
    graph.add_edge("B", "C", relationship_name="使用", description="")
    return graph


def test_last_edge_failure_rolls_back_whole_transaction():
    storage = _FakeStorage()
    created_edges = {"count": 0}

    def fake_execute(cur, graph_name, body, columns, params=None):
        if "CREATE (a)-[r:RELATION" in body:
            created_edges["count"] += 1
            if created_edges["count"] == 2:
                raise RuntimeError("last edge failure")

    with patch("app.kg_pipeline.storage_append.execute_cypher", side_effect=fake_execute):
        with pytest.raises(AgeConnectionError, match="append write failed"):
            write_append(storage, _graph_with_two_edges(), _snapshot())

    assert storage.autocommit is False
    assert storage.conn.tx.entered is True
    # 单事务上下文收到异常 → psycopg 回滚，而不是逐条 autocommit
    assert storage.conn.tx.exit_exc is RuntimeError
    assert storage.conn.closed is True
    # 失败发生在第二条边，说明节点与第一条边也处于同一未提交事务中
    assert created_edges["count"] == 2


def test_write_append_takes_graph_advisory_lock_before_writes():
    storage = _FakeStorage()
    with patch("app.kg_pipeline.storage_append.execute_cypher"):
        write_append(storage, nx.DiGraph(), _snapshot())

    lock_calls = [
        (statement, params) for statement, params in storage.conn.statements
        if "pg_advisory_lock" in statement
    ]
    assert len(lock_calls) == 1
    assert lock_calls[0][1] == (_FakeStorage._graph_name,)


def test_chapter_embedding_runs_outside_transaction(monkeypatch):
    storage = _FakeStorage()
    embedded = {"called": False}

    def fake_embed(texts):
        embedded["called"] = True
        assert storage.conn.tx.entered is False, "BGE 调用不得进入写入事务"
        return None

    monkeypatch.setattr(storage_append, "_embed_texts", fake_embed)

    graph = nx.DiGraph()
    graph.add_node("笔记章", name="笔记章", type="Chapter", description="笔记章节")

    with patch("app.kg_pipeline.storage_append.execute_cypher"):
        write_append(storage, graph, _snapshot())

    assert embedded["called"] is True
    assert storage.conn.tx.entered is True


def test_missing_snapshot_is_refreshed_after_lock_and_before_write():
    storage = _FakeStorage()

    # 不替身 execute_cypher：假游标直接记录真实拼装后的 SQL，验证加锁先于快照读取
    stats = write_append(storage, nx.DiGraph())

    statements = [statement for statement, _ in storage.conn.statements]
    lock_index = next(i for i, text in enumerate(statements) if "pg_advisory_lock" in text)
    snapshot_index = next(
        i for i, text in enumerate(statements) if "MATCH (n:Entity) RETURN n.id" in text
    )
    assert lock_index < snapshot_index
    assert stats["created"] == 0 and stats["merged"] == 0

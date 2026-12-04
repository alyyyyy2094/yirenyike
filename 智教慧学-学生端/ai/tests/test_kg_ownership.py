"""图谱读写归属与题目作答工具边界；数据库连接全部替身。"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.account_scope import current_student
from app.graph_access import _lookup_graph_name, require_graph_access


class FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params):
        self.queries.append((sql, params))

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None


class FakeConn:
    def __init__(self, rows):
        self.cursor_obj = FakeCursor(rows)
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def close(self):
        self.closed = True


def test_named_graph_read_and_write_use_owner_or_public():
    read_conn = FakeConn([("g1",)])
    with patch("app.graph_access.get_connection", return_value=read_conn):
        assert _lookup_graph_name("g1", 7, False) == "g1"
    read_sql, read_params = read_conn.cursor_obj.queries[0]
    assert "is_public = true OR owner_id" in read_sql
    assert read_params == ("g1", 7)
    assert not read_conn.closed  # 连接按线程复用，不在单次查询后关闭

    write_conn = FakeConn([])
    with patch("app.graph_access.get_connection", return_value=write_conn):
        assert _lookup_graph_name("g1", 7, True) is None
    write_sql, write_params = write_conn.cursor_obj.queries[0]
    assert "owner_id = %s AND is_public = false" in write_sql
    assert write_params == ("g1", 7)


def test_default_read_falls_back_only_within_visible_graphs():
    conn = FakeConn([])
    with patch("app.graph_access.get_connection", return_value=conn):
        assert _lookup_graph_name(None, 7, False) is None
    assert len(conn.cursor_obj.queries) == 2
    assert "status = 'completed'" in conn.cursor_obj.queries[0][0]
    assert "is_public = true OR owner_id" in conn.cursor_obj.queries[1][0]


def test_default_read_returns_first_completed_visible_graph():
    conn = FakeConn([("g-base",)])
    with patch("app.graph_access.get_connection", return_value=conn):
        assert _lookup_graph_name(None, 7, False) == "g-base"
    assert len(conn.cursor_obj.queries) == 1


@pytest.mark.asyncio
async def test_require_graph_access_rejects_write_without_name_and_denies_missing():
    token = current_student.set(7)
    try:
        with pytest.raises(HTTPException) as error:
            await require_graph_access(None, write=True)
        assert error.value.status_code == 400

        with patch("app.graph_access._lookup_graph_name", return_value=None):
            with pytest.raises(HTTPException) as error:
                await require_graph_access("foreign", write=False)
        assert error.value.status_code == 404

        with patch("app.graph_access._lookup_graph_name", return_value="mine"):
            assert await require_graph_access("mine", write=True) == "mine"
    finally:
        current_student.reset(token)


@pytest.mark.asyncio
async def test_require_graph_access_fails_closed_on_database_error():
    token = current_student.set(7)
    try:
        with patch("app.graph_access._lookup_graph_name", side_effect=RuntimeError("db down")):
            with pytest.raises(HTTPException) as error:
                await require_graph_access("g1", write=False)
        assert error.value.status_code == 503
    finally:
        current_student.reset(token)


def test_student_answer_tool_rejects_foreign_student_before_db():
    from app.agent.tools import question_analysis_db

    token = current_student.set(7)
    try:
        with patch.object(question_analysis_db, "_get_conn", side_effect=AssertionError("不应连库")):
            with pytest.raises(PermissionError):
                question_analysis_db.query_student_answer(8, 1)
    finally:
        current_student.reset(token)

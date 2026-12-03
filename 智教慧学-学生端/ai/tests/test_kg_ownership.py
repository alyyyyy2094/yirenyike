"""KG 图所有权与题目分析学生上下文边界。"""
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException

from app.account_scope import current_student
from app.kg_pipeline.graph_access import (
    GraphAccess,
    require_graph_access,
    require_graph_id_access,
)


class _FakeCursor:
    def __init__(self, row):
        self._row = row

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, *args, **kwargs):
        return None

    def fetchone(self):
        return self._row


class _FakeConnection:
    def __init__(self, row):
        self._row = row

    def cursor(self):
        return _FakeCursor(self._row)

    def close(self):
        return None


def test_missing_student_is_rejected():
    token = current_student.set(None)
    try:
        with pytest.raises(HTTPException) as context:
            require_graph_access("graph")
    finally:
        current_student.reset(token)
    assert context.value.status_code == 403


def test_public_graph_read_allowed_but_write_rejected():
    token = current_student.set(1)
    try:
        with patch("app.kg_pipeline.graph_access.lookup_graph_access",
                   return_value=GraphAccess("shared", owner_id=2, is_public=True)):
            assert require_graph_access("shared") == "shared"
            with pytest.raises(HTTPException) as context:
                require_graph_access("shared", write=True)
        assert context.value.status_code == 403
    finally:
        current_student.reset(token)


def test_owner_can_read_and_write():
    token = current_student.set(7)
    try:
        with patch("app.kg_pipeline.graph_access.lookup_graph_access",
                   return_value=GraphAccess("mine", owner_id=7, is_public=False)):
            assert require_graph_access("mine", write=True) == "mine"
    finally:
        current_student.reset(token)


def test_other_private_graph_is_rejected():
    token = current_student.set(7)
    try:
        with patch("app.kg_pipeline.graph_access.lookup_graph_access",
                   return_value=GraphAccess("private", owner_id=8, is_public=False)):
            with pytest.raises(HTTPException) as context:
                require_graph_access("private")
        assert context.value.status_code == 403
    finally:
        current_student.reset(token)


def test_missing_graph_is_404():
    token = current_student.set(7)
    try:
        with patch("app.kg_pipeline.graph_access.lookup_graph_access", return_value=None):
            with pytest.raises(HTTPException) as context:
                require_graph_access("ghost")
        assert context.value.status_code == 404
    finally:
        current_student.reset(token)


def test_graph_id_record_owner_and_name_must_match():
    token = current_student.set(7)
    try:
        with patch("app.kg_pipeline.graph_access._connect",
                   return_value=_FakeConnection(("mine", 7, False))):
            assert require_graph_id_access(1, "mine", write=True) == "mine"
            with pytest.raises(HTTPException) as mismatch:
                require_graph_id_access(1, "other", write=True)
            assert mismatch.value.status_code == 409
        with patch("app.kg_pipeline.graph_access._connect",
                   return_value=_FakeConnection(("theirs", 8, False))):
            with pytest.raises(HTTPException) as denied:
                require_graph_id_access(2, None, write=True)
            assert denied.value.status_code == 403
    finally:
        current_student.reset(token)


def test_student_answer_query_never_reads_another_student():
    from app.agent.tools.question_analysis_db import query_student_answer

    token = current_student.set(7)
    try:
        with patch("app.agent.tools.question_analysis_db._get_conn") as connect:
            assert query_student_answer(8, 1) is None
        connect.assert_not_called()
    finally:
        current_student.reset(token)


@pytest.mark.asyncio
async def test_question_analysis_rejects_other_student_id():
    from app.config import settings
    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/analysis/question",
            params={"question_id": 1, "stu_id": 8},
            headers={"X-Service-Token": settings.SERVICE_TOKEN, "X-Student-ID": "7"},
        )
    assert response.status_code == 403

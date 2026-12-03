"""做题页自由提问"未提交不剧透"守卫回归：question_id → answer_guard 判定与转发。

mock DB 会话与 httpx 转发，不发真实请求、不调模型（ASGI 模式同 test_guided_gateway）。
"""
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

import httpx
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app

QUESTION = SimpleNamespace(
    course_id=1, kg_id=2, kg_node_name="栈", question_id=15,
    question_type="single_choice",
)


def _db_session(execute_results):
    """async_session 替身：db.execute 按 side_effect 依次返回结果对象。"""
    db = MagicMock()
    db.execute = AsyncMock(side_effect=execute_results)
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=db)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx


def _question_result(question):
    return SimpleNamespace(scalar_one_or_none=lambda: question)


def _record_result(row):
    record = None if row is None else SimpleNamespace(
        course_id=1, kg_id=2, kg_node_name="栈", do_isTrue=row[0], do_score=row[1])
    return SimpleNamespace(scalar_one_or_none=lambda: record)


def _capture_stream(captured):
    class Response:
        async def aiter_bytes(self):
            yield b'data: {"content":"hi"}\n\n'
            yield b"data: [DONE]\n\n"

    stream_context = MagicMock()
    stream_context.__aenter__ = AsyncMock(return_value=Response())
    stream_context.__aexit__ = AsyncMock(return_value=False)

    def stream(*args, **kwargs):
        captured.append({"args": args, **kwargs})
        return stream_context

    client_context = MagicMock()
    client_context.__aenter__ = AsyncMock(return_value=SimpleNamespace(stream=stream))
    client_context.__aexit__ = AsyncMock(return_value=False)
    return client_context


class QuickAnswerGuardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    async def _post(self, payload, execute_results):
        captured = []
        db_ctx = _db_session(execute_results)
        with patch("app.core.database.async_session", return_value=db_ctx), \
             patch("app.api.ai_gateway._build_reader_profile", new=AsyncMock(return_value={})), \
             patch("app.api.ai_gateway._build_stuck_context", new=AsyncMock(return_value=[])), \
             patch("app.api.ai_gateway._build_mistake_context", new=AsyncMock(return_value=[])), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=_capture_stream(captured)):
            response = await self.client.post("/api/ai/chat/quick", json=payload)
        return response, captured

    async def test_unsubmitted_sets_guard_and_strips_question_id(self):
        """未提交本题 → answer_guard=True，且 question_id 不转发给 ai。"""
        response, captured = await self._post(
            {"message": "没思路", "question_id": 15},
            [_question_result(QUESTION), _record_result(None)],
        )
        self.assertEqual(response.status_code, 200)
        payload = captured[0]["json"]
        self.assertTrue(payload["answer_guard"])
        self.assertNotIn("question_id", payload)

    async def test_submitted_clears_guard(self):
        """已提交（有最新有效判分）→ 不加约束，正常直答。"""
        response, captured = await self._post(
            {"message": "为什么", "question_id": 15},
            [_question_result(QUESTION), _record_result((False, None))],
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(captured[0]["json"]["answer_guard"])

    async def test_question_id_absent_no_guard_no_query(self):
        """通用对话页（无 question_id）→ 不加约束，且不查库。"""
        response, captured = await self._post({"message": "什么是栈"}, [])
        self.assertEqual(response.status_code, 200)
        payload = captured[0]["json"]
        self.assertFalse(payload["answer_guard"])
        self.assertNotIn("question_id", payload)

    async def test_invalid_question_id_no_guard(self):
        for bad in ("15", -1, 0, True, None):
            response, captured = await self._post({"message": "x", "question_id": bad}, [])
            self.assertEqual(response.status_code, 200)
            self.assertFalse(captured[0]["json"]["answer_guard"])

    async def test_status_query_failure_fails_closed(self):
        """判分状态查不到时保守加约束（不剧透），但仍照常返回、不阻断。"""
        db_ctx = MagicMock()
        db_ctx.__aenter__ = AsyncMock(return_value=MagicMock(
            execute=AsyncMock(side_effect=RuntimeError("db down"))))
        db_ctx.__aexit__ = AsyncMock(return_value=False)
        captured = []
        with patch("app.core.database.async_session", return_value=db_ctx), \
             patch("app.api.ai_gateway._build_reader_profile", new=AsyncMock(return_value={})), \
             patch("app.api.ai_gateway._build_stuck_context", new=AsyncMock(return_value=[])), \
             patch("app.api.ai_gateway._build_mistake_context", new=AsyncMock(return_value=[])), \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=_capture_stream(captured)):
            response = await self.client.post("/api/ai/chat/quick", json={"message": "x", "question_id": 15})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(captured[0]["json"]["answer_guard"])

    async def test_requires_login(self):
        app.dependency_overrides.pop(get_current_user, None)
        response = await self.client.post("/api/ai/chat/quick", json={"message": "x"})
        self.assertIn(response.status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()

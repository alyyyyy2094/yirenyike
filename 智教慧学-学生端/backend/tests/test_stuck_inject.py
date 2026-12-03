"""卡点消费注入回归：服务端注入覆盖伪造、查库失败降级空、agent 按图身份过滤。"""
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

import httpx
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.api.ai_gateway import _build_stuck_context


class BuildStuckContextTests(unittest.IsolatedAsyncioTestCase):
    def _db(self, rows):
        db = MagicMock()
        db.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: rows))
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=db)
        ctx.__aexit__ = AsyncMock(return_value=False)
        return ctx

    async def test_returns_rows_as_dicts(self):
        rows = [("栈", "混淆队满"), ("B树", None)]
        with patch("app.core.database.async_session", return_value=self._db(rows)):
            points = await _build_stuck_context(7)
        self.assertEqual(points, [{"kg_node_name": "栈", "description": "混淆队满"},
                                  {"kg_node_name": "B树", "description": None}])

    async def test_graph_ids_filter_applied(self):
        db = MagicMock()
        db.execute = AsyncMock(return_value=SimpleNamespace(all=lambda: []))
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(return_value=db)
        ctx.__aexit__ = AsyncMock(return_value=False)
        with patch("app.core.database.async_session", return_value=ctx):
            await _build_stuck_context(7, graph_ids=[6])
        sql = str(db.execute.call_args.args[0])
        self.assertIn("kg_id", sql)

    async def test_db_failure_degrades_to_empty(self):
        ctx = MagicMock()
        ctx.__aenter__ = AsyncMock(side_effect=RuntimeError("db down"))
        ctx.__aexit__ = AsyncMock(return_value=False)
        with patch("app.core.database.async_session", return_value=ctx):
            self.assertEqual(await _build_stuck_context(7), [])


class InjectGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    def _capture_stream(self, captured):
        class Response:
            async def aiter_bytes(self):
                yield b"data: [DONE]\n\n"
        stream_ctx = MagicMock()
        stream_ctx.__aenter__ = AsyncMock(return_value=Response())
        stream_ctx.__aexit__ = AsyncMock(return_value=False)

        def stream(*args, **kwargs):
            captured.append(kwargs["json"])
            return stream_ctx

        client_ctx = MagicMock()
        client_ctx.__aenter__ = AsyncMock(return_value=SimpleNamespace(stream=stream))
        client_ctx.__aexit__ = AsyncMock(return_value=False)
        return client_ctx

    async def test_quick_deep_forward_server_stuck_points(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        points = [{"kg_node_name": "栈", "description": "混淆队满"}]
        captured = []
        with patch("app.api.ai_gateway._build_reader_profile", new=AsyncMock(return_value={})), \
             patch("app.api.ai_gateway._build_stuck_context", new=AsyncMock(return_value=points)) as build, \
             patch("app.services.ai_client.httpx.AsyncClient", return_value=self._capture_stream(captured)):
            for path, payload in (
                ("/api/ai/chat/quick", {"message": "栈是什么", "stuck_points": [{"kg_node_name": "伪造"}]}),
                ("/api/ai/chat/deep", {"question": "栈是什么"}),
            ):
                resp = await self.client.post(path, json=payload)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(captured[-1]["stuck_points"], points)
        self.assertEqual(build.call_args.args, (7,))


if __name__ == "__main__":
    unittest.main()

"""快速/深度对话画像注入回归：身份强制、服务端覆盖与失败降级。"""
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

import httpx
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.services.reader_profile_service import ReaderProfileService


class ChatProfileGatewayTests(unittest.IsolatedAsyncioTestCase):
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
        stream_context = MagicMock()
        stream_context.__aenter__ = AsyncMock(return_value=Response())
        stream_context.__aexit__ = AsyncMock(return_value=False)

        def stream(*args, **kwargs):
            captured.append(kwargs["json"])
            return stream_context

        client_context = MagicMock()
        client_context.__aenter__ = AsyncMock(return_value=SimpleNamespace(stream=stream))
        client_context.__aexit__ = AsyncMock(return_value=False)
        return client_context

    async def test_quick_deep_require_login(self):
        for path in ("/api/ai/chat/quick", "/api/ai/chat/deep"):
            response = await self.client.post(path, json={"message": "栈是什么"})
            self.assertIn(response.status_code, (401, 403))

    async def test_profile_built_server_side_and_failure_fallback(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        actual = {"g": {"栈": {"mastery": 0, "answered_count": 1}}}
        cases = (
            ("/api/ai/chat/quick", {"message": "栈是什么", "reader_profile": {"伪造": {}}}),
            ("/api/ai/chat/deep", {"question": "栈是什么", "reader_profile": {"伪造": {}}}),
        )
        for path, payload in cases:
            captured = []
            db_context = MagicMock()
            db_context.__aenter__ = AsyncMock(return_value=MagicMock())
            db_context.__aexit__ = AsyncMock(return_value=False)
            with patch("app.core.database.async_session", return_value=db_context), \
                 patch("app.services.kg_graph_service.KgGraphService.list_graphs", new=AsyncMock(
                     return_value=[SimpleNamespace(id=12)])), \
                 patch("app.services.ai_client.httpx.AsyncClient", return_value=self._capture_stream(captured)), \
                 patch.object(ReaderProfileService, "build", new=AsyncMock(return_value=actual)) as build:
                response = await self.client.post(path, json=payload)
                self.assertEqual(response.status_code, 200)
                # 客户端传入的画像被服务端结果覆盖；画像范围=全部图谱。
                self.assertEqual(captured[-1]["reader_profile"], actual)
                self.assertEqual(build.call_args.args[:2], (7, [12]))

            # 画像失败：安静降级为普通回答，不阻断对话。
            with patch("app.core.database.async_session", return_value=db_context), \
                 patch("app.services.kg_graph_service.KgGraphService.list_graphs", new=AsyncMock(
                     return_value=[SimpleNamespace(id=12)])), \
                 patch("app.services.ai_client.httpx.AsyncClient", return_value=self._capture_stream(captured)), \
                 patch.object(ReaderProfileService, "build", new=AsyncMock(side_effect=RuntimeError("测试查询失败"))):
                response = await self.client.post(path, json=payload)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(captured[-1]["reader_profile"], {})

            # 两段查询各自不到 2 秒，但合计超预算，仍应降级。
            async def slow_graphs(*args):
                await asyncio.sleep(1.2)
                return [SimpleNamespace(id=12)]

            async def slow_build(*args):
                await asyncio.sleep(1.2)
                return actual

            with patch("app.core.database.async_session", return_value=db_context), \
                 patch("app.services.kg_graph_service.KgGraphService.list_graphs",
                       new=AsyncMock(side_effect=slow_graphs)), \
                 patch("app.services.ai_client.httpx.AsyncClient", return_value=self._capture_stream(captured)), \
                 patch.object(ReaderProfileService, "build", new=AsyncMock(side_effect=slow_build)):
                response = await self.client.post(path, json=payload)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(captured[-1]["reader_profile"], {})

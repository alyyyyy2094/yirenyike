"""统一 AI client 的 URL/令牌/错误映射回归；不连接真实 AI。"""
from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

from app.core.config import settings
from app.services import ai_client


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = str(self._payload)

    def json(self):
        return self._payload


class AIClientTests(unittest.IsolatedAsyncioTestCase):
    def client(self, response: FakeResponse):
        fake = MagicMock()
        fake.request = AsyncMock(return_value=response)
        fake.aclose = AsyncMock()
        return fake

    async def test_post_uses_service_token_and_maps_success(self):
        fake = self.client(FakeResponse(200, {"ok": True}))
        with patch.object(ai_client.httpx, "AsyncClient", return_value=fake):
            result = await ai_client.ai_post("/video/notes/parse", {"url": "x"})
        self.assertEqual(result, {"ok": True})
        headers = fake.request.await_args.kwargs["headers"]
        self.assertEqual(headers["X-Service-Token"], settings.AI_SERVICE_TOKEN)

    async def test_error_detail_is_preserved_and_client_closed(self):
        fake = self.client(FakeResponse(400, {"detail": "参数无效"}))
        with patch.object(ai_client.httpx, "AsyncClient", return_value=fake):
            with self.assertRaises(HTTPException) as caught:
                await ai_client.ai_get("/exam/parse/status/x")
        self.assertEqual(caught.exception.status_code, 400)
        self.assertEqual(caught.exception.detail, "参数无效")
        fake.aclose.assert_awaited_once()

"""统一 AI 客户端：服务令牌、错误映射与 SSE 状态检查。"""
import json
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services import ai_client


class AiClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_headers_add_student_scope(self):
        with patch("app.services.ai_client.service_headers", return_value={"X-Service-Token": "s"}):
            self.assertEqual(ai_client.headers(7), {"X-Service-Token": "s", "X-Student-ID": "7"})
            self.assertEqual(ai_client.headers(), {"X-Service-Token": "s"})

    async def test_post_json_maps_upstream_detail(self):
        async def respond(request):
            self.assertEqual(request.url.path, "/analysis/question")
            self.assertEqual(request.headers["X-Student-ID"], "7")
            return httpx.Response(422, json={"detail": "参数无效"})

        original = httpx.AsyncClient

        def factory(**kwargs):
            return original(transport=httpx.MockTransport(respond), **kwargs)

        with patch("app.services.ai_client.httpx.AsyncClient", factory):
            with self.assertRaises(HTTPException) as ctx:
                await ai_client.post_json("/analysis/question", {}, student_id=7)
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (422, "参数无效"))

    async def test_stream_sse_non_2xx_emits_error_and_done(self):
        async def respond(request):
            return httpx.Response(502, json={"detail": "上游挂了"})

        original = httpx.AsyncClient

        def factory(**kwargs):
            return original(transport=httpx.MockTransport(respond), **kwargs)

        with patch("app.services.ai_client.httpx.AsyncClient", factory):
            chunks = [chunk async for chunk in ai_client.stream_sse("POST", "/rag/query/stream")]
        text = b"".join(chunks).decode()
        payload = json.loads(text.split("data: ", 1)[1].split("\n", 1)[0])
        self.assertEqual(payload["error"], "AI 服务暂不可用，请稍后重试")
        self.assertIn("data: [DONE]", text)

    async def test_stream_sse_passes_bytes_on_success(self):
        async def respond(request):
            return httpx.Response(200, content=b"data: [DONE]\n\n")

        original = httpx.AsyncClient

        def factory(**kwargs):
            return original(transport=httpx.MockTransport(respond), **kwargs)

        with patch("app.services.ai_client.httpx.AsyncClient", factory):
            chunks = [chunk async for chunk in ai_client.stream_sse("POST", "/rag/query/stream")]
        self.assertEqual(b"".join(chunks), b"data: [DONE]\n\n")

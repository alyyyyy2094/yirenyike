"""AI 网关 SSE 上游状态与错误帧回归；不连接真实 AI 服务。"""
from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import httpx

from app.api.ai_gateway import _sse_error_frame, _stream_upstream


class FakeResponse:
    def __init__(self, status_code: int, body: bytes = b"", chunks: list[bytes] | None = None):
        self.status_code = status_code
        self.body = body
        self.chunks = chunks or []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def aread(self) -> bytes:
        return self.body

    async def aiter_bytes(self):
        for chunk in self.chunks:
            yield chunk


class FakeClient:
    def __init__(self, response: FakeResponse):
        self.response = response
        self.calls = []

    def stream(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.response


class SSEStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_upstream_error_is_converted_to_sse_error_frame(self):
        client = FakeClient(FakeResponse(500, body=json.dumps({"detail": "上游坏了"}).encode()))
        frames = [chunk async for chunk in _stream_upstream(client, "POST", "http://ai/test")]
        text = b"".join(frames).decode()
        self.assertIn("data: ", text)
        self.assertEqual(json.loads(text.removeprefix("data: "))["error"], "上游坏了")
        self.assertNotIn('{"detail"', text)

    async def test_upstream_success_passes_through_bytes(self):
        client = FakeClient(FakeResponse(200, chunks=[b"data: a\n\n", b"data: [DONE]\n\n"]))
        frames = [chunk async for chunk in _stream_upstream(client, "POST", "http://ai/test")]
        self.assertEqual(b"".join(frames), b"data: a\n\ndata: [DONE]\n\n")

    def test_error_frame_is_valid_sse_and_keeps_chinese(self):
        frame = _sse_error_frame("服务暂不可用")
        self.assertTrue(frame.startswith("data: {"))
        self.assertTrue(frame.endswith("\n\n"))
        self.assertEqual(json.loads(frame[6:])["error"], "服务暂不可用")

    async def test_chat_quick_route_emits_sse_error_when_upstream_unreachable(self):
        """路由级闸门：上游连接失败也必须返回可解析的 SSE error 帧，而不是 JSON 500。"""
        import app.api.ai_gateway as gateway
        from app.core.deps import get_current_user
        from app.main import app

        async def fake_prepare(*args, **kwargs):
            return None

        async def fake_guard(*args, **kwargs):
            return False

        class BrokenClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                raise httpx.ConnectError("AI service down")

        app.dependency_overrides[get_current_user] = lambda: {
            "id": 7, "user_type": "student",
        }
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test",
            ) as client:
                with patch.object(gateway, "_prepare_chat_context", fake_prepare), \
                     patch.object(gateway, "_resolve_answer_guard", fake_guard), \
                     patch.object(gateway.httpx, "AsyncClient", BrokenClient):
                    response = await client.post(
                        "/api/ai/chat/quick", json={"question": "测试"},
                    )
        finally:
            app.dependency_overrides.pop(get_current_user, None)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.startswith("data: "))
        payload = json.loads(response.text.removeprefix("data: ").strip())
        self.assertIn("AI 服务连接中断", payload["error"])

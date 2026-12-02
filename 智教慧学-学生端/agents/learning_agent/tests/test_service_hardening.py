"""服务层收尾：请求体上限和令牌轮换。"""
import unittest

import httpx
from pydantic import SecretStr

from learning_agent.body_limit import BodySizeLimitMiddleware
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings


class BodyLimitMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    async def test_body_is_replayed_to_downstream(self):
        seen = {}

        async def app(scope, receive, send):
            message = await receive()
            seen["body"] = message["body"]
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        async def receive():
            return {"type": "http.request", "body": b"hello", "more_body": False}

        sent = []

        async def send(message):
            sent.append(message)

        await BodySizeLimitMiddleware(app, max_bytes=5)(
            {"type": "http", "headers": []}, receive, send
        )
        self.assertEqual(seen["body"], b"hello")
        self.assertEqual(sent[0]["status"], 200)

    async def test_chunked_body_over_limit_is_rejected_before_app(self):
        called = []

        async def app(scope, receive, send):
            called.append(True)

        messages = iter([
            {"type": "http.request", "body": b"123456", "more_body": True},
            {"type": "http.request", "body": b"78901", "more_body": False},
        ])

        async def receive():
            return next(messages)

        sent = []

        async def send(message):
            sent.append(message)

        await BodySizeLimitMiddleware(app, max_bytes=10)(
            {"type": "http", "headers": []}, receive, send
        )
        self.assertEqual(called, [])
        self.assertEqual(sent[0]["status"], 413)

    async def test_all_two_chunk_splits_over_limit_are_rejected(self):
        body = b"0123456789ab"  # 12 字节，超过上限 10
        for split in range(1, len(body)):
            called = []

            async def app(scope, receive, send):
                called.append(True)

            messages = iter([
                {"type": "http.request", "body": body[:split], "more_body": True},
                {"type": "http.request", "body": body[split:], "more_body": False},
            ])

            async def receive():
                return next(messages)

            sent = []

            async def send(message):
                sent.append(message)

            await BodySizeLimitMiddleware(app, max_bytes=10)(
                {"type": "http", "headers": []}, receive, send
            )
            self.assertEqual(called, [], f"split={split}")
            self.assertEqual(sent[0]["status"], 413, f"split={split}")

    async def test_declared_length_over_limit_is_rejected(self):
        called = []

        async def app(scope, receive, send):
            called.append(True)

        async def receive():  # pragma: no cover - 不应被读取
            return {"type": "http.request", "body": b"", "more_body": False}

        sent = []

        async def send(message):
            sent.append(message)

        await BodySizeLimitMiddleware(app, max_bytes=10)(
            {"type": "http", "headers": [(b"content-length", b"11")]}, receive, send
        )
        self.assertEqual(called, [])
        self.assertEqual(sent[0]["status"], 413)


class ServiceHardeningTests(unittest.IsolatedAsyncioTestCase):
    async def test_previous_service_token_is_accepted_during_rotation(self):
        settings = ModelSettings(api_key=SecretStr("test-key"))
        app = create_app(settings, SecretStr("new-token"), previous_token=SecretStr("old-token"))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for token in ("new-token", "old-token"):
                response = await client.get("/ready", headers={"X-Service-Token": token})
                self.assertEqual(response.status_code, 200, response.text)
            denied = await client.get("/ready", headers={"X-Service-Token": "wrong"})
            self.assertEqual(denied.status_code, 401)

"""LLM 错误脱敏：用户侧只看到稳定错误码，原始异常只进日志。"""
from __future__ import annotations

import unittest
from unittest.mock import patch

import httpx

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import ModelProfile

PROFILE = ModelProfile(base_url="http://llm.test", model_name="fixture", max_retries=0)
SECRET = "sk-secret-should-not-leak"


class BrokenStreamClient:
    def __init__(self, error: Exception):
        self.error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def stream(self, *args, **kwargs):
        raise self.error


class BrokenChatClient(BrokenStreamClient):
    async def post(self, *args, **kwargs):
        raise self.error


class LLMErrorMaskingTests(unittest.IsolatedAsyncioTestCase):
    async def stream_text(self, error: Exception) -> str:
        with patch("app.engines.llm.client.httpx.AsyncClient", return_value=BrokenStreamClient(error)):
            chunks = [chunk async for chunk in LLMClient().stream([{"role": "user", "content": "x"}], profile=PROFILE)]
        return "".join(chunk.get("content", "") for chunk in chunks)

    async def test_network_error_is_masked(self):
        text = await self.stream_text(httpx.ConnectError(SECRET))
        self.assertIn("LLM_NETWORK", text)
        self.assertNotIn(SECRET, text)

    async def test_http_error_keeps_only_status_code(self):
        request = httpx.Request("POST", "http://llm.test/chat/completions")
        response = httpx.Response(500, request=request, json={"error": SECRET})
        text = await self.stream_text(httpx.HTTPStatusError(SECRET, request=request, response=response))
        self.assertIn("LLM_HTTP_500", text)
        self.assertNotIn(SECRET, text)

    async def test_internal_error_is_masked(self):
        text = await self.stream_text(RuntimeError(SECRET))
        self.assertIn("LLM_INTERNAL", text)
        self.assertNotIn(SECRET, text)

    async def test_chat_raises_stable_code_without_raw_error(self):
        with patch("app.engines.llm.client.httpx.AsyncClient", return_value=BrokenChatClient(httpx.ConnectError(SECRET))):
            with self.assertRaises(RuntimeError) as caught:
                await LLMClient().chat([{"role": "user", "content": "x"}], profile=PROFILE)
        self.assertEqual(str(caught.exception), "LLM_NETWORK")
        self.assertNotIn(SECRET, str(caught.exception))

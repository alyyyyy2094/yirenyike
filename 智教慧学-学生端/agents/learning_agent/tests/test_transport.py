"""模型传输层：温度/长度覆盖、提示指纹和共享连接。"""
import hashlib
import json
import unittest

import httpx
from pydantic import SecretStr

from learning_agent.llm_planning import DeepSeekTransport, SharedModelClient
from learning_agent.settings import ModelSettings
from learning_agent.shared import RoleRejected


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bodies = []

        def handler(request):
            self.bodies.append(json.loads(request.content))
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            })

        self.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.settings = ModelSettings(api_key=SecretStr("test"), temperature=0.2, max_output_tokens=4096)

    async def asyncTearDown(self):
        await self.client.aclose()

    def test_model_tunnel_is_optional_and_restricted(self):
        self.assertIsNone(self.settings.model_proxy)
        endpoint = "http://192.168.0.5:18504"
        self.assertEqual(ModelSettings(model_proxy=endpoint).model_proxy, endpoint)
        with self.assertRaises(ValueError):
            ModelSettings(model_proxy=endpoint, base_url="https://example.org")
        for invalid in ("http://8.8.8.8:18504", "http://192.168.0.5:8080", "http://user@192.168.0.5:18504"):
            with self.assertRaises(ValueError):
                ModelSettings(model_proxy=invalid)

    async def test_request_carries_temperature_and_per_call_limit(self):
        transport = DeepSeekTransport(self.settings, self.client)
        messages = [{"role": "user", "content": "只输出 JSON"}]
        completion = await transport.complete(messages, temperature=0.0, max_tokens=512)
        self.assertEqual(self.bodies[0]["temperature"], 0.0)
        self.assertEqual(self.bodies[0]["max_tokens"], 512)
        expected = hashlib.sha256(
            json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        self.assertEqual(completion.prompt_sha256, expected)

    async def test_default_parameters_come_from_settings(self):
        transport = DeepSeekTransport(self.settings, self.client)
        await transport.complete([{"role": "user", "content": "只输出 JSON"}])
        self.assertEqual(self.bodies[0]["temperature"], 0.2)
        self.assertEqual(self.bodies[0]["max_tokens"], 4096)

    async def test_shared_client_is_reused(self):
        provider = SharedModelClient(self.settings)
        first = await provider.get()
        second = await provider.get()
        self.assertIs(first, second)
        await provider.aclose()

    async def test_retries_429_then_succeeds(self):
        calls = []

        def handler(request):
            calls.append(request)
            if len(calls) == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            })

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        settings = ModelSettings(api_key=SecretStr("test"), max_retries=1, retry_base_seconds=0.1)
        try:
            result = await DeepSeekTransport(settings, client).complete(
                [{"role": "user", "content": "只输出 JSON"}])
            self.assertEqual(result.content, "{}")
            self.assertEqual(len(calls), 2)
        finally:
            await client.aclose()

    async def test_retries_5xx_up_to_limit_and_then_fails(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(503)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        settings = ModelSettings(api_key=SecretStr("test"), max_retries=2, retry_base_seconds=0.1)
        try:
            with self.assertRaises(RoleRejected) as caught:
                await DeepSeekTransport(settings, client).complete(
                    [{"role": "user", "content": "只输出 JSON"}])
            self.assertEqual(caught.exception.code, "MODEL_HTTP_503")
            self.assertEqual(len(calls), 3)
        finally:
            await client.aclose()

    async def test_visual_zero_retries_overrides_transport_default(self):
        for status in (429, 503):
            calls = []

            def handler(request):
                calls.append(request)
                return httpx.Response(status)

            settings = ModelSettings(api_key=SecretStr("test"), max_retries=2)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with self.assertRaises(RoleRejected) as caught:
                    await DeepSeekTransport(settings, client).complete(
                        [{"role": "user", "content": "仅输出 JSON"}], thinking=True, retries=0)
                self.assertEqual(caught.exception.code, f"MODEL_HTTP_{status}")
                self.assertEqual(len(calls), 1)

    async def test_non_retryable_status_is_not_retried(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(400)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        settings = ModelSettings(api_key=SecretStr("test"), max_retries=2, retry_base_seconds=0.1)
        try:
            with self.assertRaises(RoleRejected) as caught:
                await DeepSeekTransport(settings, client).complete(
                    [{"role": "user", "content": "只输出 JSON"}])
            self.assertEqual(caught.exception.code, "MODEL_HTTP_400")
            self.assertEqual(len(calls), 1)
        finally:
            await client.aclose()


if __name__ == "__main__":
    unittest.main()

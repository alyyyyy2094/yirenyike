"""模型传输层：温度/长度覆盖、提示指纹和共享连接。"""
import hashlib
import json
import unittest

import httpx
from pydantic import SecretStr

from learning_agent.llm_planning import DeepSeekTransport, SharedModelClient
from learning_agent.settings import ModelSettings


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


if __name__ == "__main__":
    unittest.main()

"""仅服务端委托可触发模型；测试使用真实协议与隔离模型传输。"""
import json
import unittest

import httpx
from pydantic import SecretStr

from learning_agent.contracts import PlanDraft
from learning_agent.llm_planning import DeepSeekTransport, LlmPlanningAgent
from learning_agent.llm_samples import load_model_sample
from learning_agent.planner import PlanningAgent
from learning_agent.service import ServiceContext, create_app
from learning_agent.settings import ModelSettings


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        request, context = load_model_sample("normal")
        service_context = ServiceContext(**{name: getattr(context, name) for name in ServiceContext.model_fields})
        self.payload = dict(model_input=request.model_dump(mode="json"), context=service_context.model_dump(mode="json"))
        self.calls = 0
        draft = PlanningAgent().plan(request.planning_input, context).model_dump(include=set(PlanDraft.model_fields))
        def handle(_):
            self.calls += 1
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(draft)}}]})
        settings = ModelSettings(api_key=SecretStr("test-key"))
        self.transport = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        app = create_app(settings, SecretStr("test-service"), LlmPlanningAgent(settings, DeepSeekTransport(settings, self.transport)))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.headers = {"X-Service-Token": "test-service", "X-Student-ID": context.student_id}

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.transport.aclose()

    async def test_missing_or_wrong_token_never_calls_model(self):
        for headers in ({}, {**self.headers, "X-Service-Token": "wrong"}):
            result = await self.client.post("/plan", json=self.payload, headers=headers)
            self.assertEqual(result.status_code, 401)
        self.assertEqual(self.calls, 0)

    async def test_actor_mismatch_never_calls_model(self):
        result = await self.client.post("/plan", json=self.payload, headers={**self.headers, "X-Student-ID": "999"})
        self.assertEqual(result.status_code, 403)
        self.assertEqual(self.calls, 0)

    async def test_extra_identity_or_invalid_contract_rejected(self):
        result = await self.client.post("/plan", json={**self.payload, "student_id": "other"}, headers=self.headers)
        self.assertEqual(result.status_code, 422)
        self.assertEqual(self.calls, 0)

    async def test_authorized_request_uses_model_and_sanitized_response(self):
        result = await self.client.post("/plan", json=self.payload, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["success"], result.text)
        self.assertEqual(self.calls, 1)
        self.assertNotIn("test-key", result.text)
        self.assertNotIn("test-service", result.text)

"""仅服务端委托可触发模型；测试使用真实协议与隔离模型传输。"""
import json
import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from learning_agent.agent_contracts import AGENT_ROUTES
from learning_agent.contracts import PlanDraft
from learning_agent.drawing_intent import (
    DrawingCallRecord, DrawingIntentDraft, DrawingIntentRun,
)
from learning_agent.llm_planning import DeepSeekTransport, LlmPlanningAgent
from learning_agent.llm_samples import load_model_sample
from learning_agent.metrics import reset_metrics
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
        self.app = app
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

    async def test_every_business_route_rejects_missing_service_token(self):
        for method, path in AGENT_ROUTES:
            if (method, path) in {("GET", "/health"), ("GET", "/version")}:
                continue
            result = await self.client.request(method, path, json={})
            self.assertEqual(result.status_code, 401, f"{method} {path} -> {result.status_code}")

    async def test_ready_and_version_are_separated(self):
        denied = await self.client.get("/ready")
        self.assertEqual(denied.status_code, 401)
        ready = await self.client.get("/ready", headers=self.headers)
        self.assertEqual(ready.status_code, 200, ready.text)
        self.assertEqual(ready.json()["status"], "ready")
        version = await self.client.get("/version")
        self.assertEqual(version.status_code, 200)
        self.assertEqual(version.json()["service"], "learning_agent")
        denied_metrics = await self.client.get("/metrics")
        self.assertEqual(denied_metrics.status_code, 401)
        metrics = await self.client.get("/metrics", headers=self.headers)
        self.assertEqual(metrics.status_code, 200)
        self.assertIn("learning_agent_requests_total", metrics.text)

    async def test_route_capability_metrics_are_exported(self):
        reset_metrics()

        async def fake_route(settings, payload, transport=None):
            return {
                "capability": "practice", "confidence": 0.9, "reason": "",
                "needs_clarification": False, "clarification": "", "actions": [],
                "hints_only": False, "matched_rules": ["practice_guided_request"],
                "prompt_tokens": 1, "completion_tokens": 1,
            }

        headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}
        body = {"student_id": "101", "course_id": 10, "message": "带我练一道题"}
        with patch("learning_agent.service.decide_capability_route", fake_route):
            response = await self.client.post("/route-capability", json=body, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            metrics = await self.client.get("/metrics", headers=headers)
        self.assertIn('learning_agent_capability_routes_total{capability="practice"} 1', metrics.text)
        self.assertIn('learning_agent_route_rules_total{rule_id="practice_guided_request"} 1', metrics.text)

    async def test_route_cache_serves_identical_payload_without_second_model_call(self):
        reset_metrics()
        calls = []

        async def fake_route(settings, payload, transport=None):
            calls.append(payload.message)
            return {
                "capability": "practice", "confidence": 0.9, "reason": "",
                "needs_clarification": False, "clarification": "", "actions": [],
                "hints_only": False, "matched_rules": ["practice_guided_request"],
                "prompt_tokens": 1, "completion_tokens": 1,
            }

        settings = ModelSettings(api_key=SecretStr("test-key"), route_cache_ttl_seconds=60)
        app = create_app(settings, SecretStr("test-service"))
        headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}
        body = {"student_id": "101", "course_id": 10, "message": "带我练一道题"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            with patch("learning_agent.service.decide_capability_route", fake_route):
                first = await client.post("/route-capability", json=body, headers=headers)
                second = await client.post("/route-capability", json=body, headers=headers)
                metrics = await client.get("/metrics", headers=headers)
        self.assertEqual(len(calls), 1)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.json()["capability"], "practice")
        self.assertTrue(second.json()["cache_hit"])
        self.assertEqual(second.json()["prompt_tokens"], 0)
        self.assertIn('learning_agent_route_cache_total{result="hit"} 1', metrics.text)
        self.assertIn('learning_agent_route_cache_total{result="miss"} 1', metrics.text)

    async def test_request_body_above_limit_is_rejected_before_model(self):
        settings = ModelSettings(api_key=SecretStr("test-key"), max_request_bytes=16_384)
        app = create_app(settings, SecretStr("test-service"),
                         LlmPlanningAgent(settings, DeepSeekTransport(settings, self.transport)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            result = await client.post("/workspace/step", content=b"x" * 20_000,
                                       headers={**self.headers, "Content-Type": "application/json"})
        self.assertEqual(result.status_code, 413)

    async def test_student_rate_limit_returns_429_with_retry_after(self):
        settings = ModelSettings(api_key=SecretStr(""), rate_limit_per_minute=1)
        app = create_app(settings, SecretStr("test-service"),
                         LlmPlanningAgent(settings, DeepSeekTransport(settings, self.transport)))
        body = {"student_id": "101", "role": "tutoring", "messages": ["hi"],
                "tools": [], "observations": []}
        headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post("/workspace/step", json=body, headers=headers)
            second = await client.post("/workspace/step", json=body, headers=headers)
        self.assertEqual(first.status_code, 503)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(second.headers["retry-after"], "60")

    async def test_kill_switch_rejects_business_routes(self):
        settings = ModelSettings(api_key=SecretStr("test-key"), agent_enabled=False)
        app = create_app(settings, SecretStr("test-service"),
                         LlmPlanningAgent(settings, DeepSeekTransport(settings, self.transport)))
        body = {"student_id": "101", "role": "tutoring", "messages": ["hi"],
                "tools": [], "observations": []}
        headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            result = await client.post("/workspace/step", json=body, headers=headers)
            ready = await client.get("/ready", headers=headers)
        self.assertEqual(result.status_code, 503)
        self.assertIn("Agent 已停用", result.text)
        self.assertEqual(ready.status_code, 503)

    async def test_capabilities_registry_is_service_protected_and_describes_roles(self):
        denied = await self.client.get("/capabilities")
        self.assertEqual(denied.status_code, 401)
        result = await self.client.get("/capabilities", headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        data = result.json()
        self.assertEqual(data["service"], "learning_agent")
        self.assertEqual(data["topology"], "one_service_three_roles_multiple_capabilities")
        self.assertEqual({item["role"] for item in data["roles"]}, {"planning", "diagnosis", "tutoring"})
        capabilities = {item["capability_id"]: item for item in data["capabilities"]}
        self.assertEqual(capabilities["planning.legacy_plan"]["status"], "deprecated")
        self.assertEqual(capabilities["planning.generic_plan"]["endpoint"], "/v2/plan")
        self.assertEqual(capabilities["planning.local_replan"]["status"], "fallback")
        self.assertIn("tutoring.section_tutoring", capabilities)
        self.assertEqual(data["deprecated"], ["planning.legacy_plan"])

    async def test_legacy_plan_warns_and_records_caller(self):
        self.app.state.legacy_plan_calls.clear()
        headers = {**self.headers, "X-Caller": "legacy-test", "User-Agent": "agent-unit-test",
                   "X-Request-ID": "req-legacy-1"}
        with self.assertLogs("learning_agent.deprecation", level="WARNING") as logs:
            result = await self.client.post("/plan", json=self.payload, headers=headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.headers["deprecation"], "true")
        self.assertIn("/v2/plan", result.headers["warning"])
        self.assertEqual(result.headers["x-agent-capability"], "planning.legacy_plan")
        self.assertTrue(any("deprecated_endpoint_called" in line for line in logs.output))
        self.assertEqual(len(self.app.state.legacy_plan_calls), 1)
        record = self.app.state.legacy_plan_calls[0]
        self.assertEqual(record["endpoint"], "/plan")
        self.assertEqual(record["caller"], "legacy-test")
        self.assertEqual(record["user_agent"], "agent-unit-test")
        self.assertEqual(record["request_id"], "req-legacy-1")
        self.assertEqual(record["student_id"], self.payload["context"]["student_id"])
        self.assertEqual(record["trace_id"], self.payload["context"]["trace_id"])

    async def test_drawing_endpoint_is_service_protected_and_returns_structured_draft(self):
        class FixedDrawing:
            async def extract(self, request, context):
                return DrawingIntentRun(
                    success=True,
                    draft=DrawingIntentDraft(status="intent", edges=[("A", "B")], start="A"),
                    call_record=DrawingCallRecord(model="fake", trace_id=context.trace_id, model_requests=1),
                )

        app = create_app(ModelSettings(api_key=SecretStr("test-key")), SecretStr("test-service"),
                         drawing_agent=FixedDrawing())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            payload = {
                "model_input": {"text": "A–B，从 A 开始画"},
                "context": {"student_id": "101", "trace_id": "drawing:trace",
                            "budget": {"model_requests": 1, "tool_calls": 0}},
            }
            denied = await client.post("/extract-drawing-intent", json=payload)
            self.assertEqual(denied.status_code, 401)
            mismatch = await client.post("/extract-drawing-intent", json=payload,
                                         headers={"X-Service-Token": "test-service", "X-Student-ID": "999"})
            self.assertEqual(mismatch.status_code, 403)
            result = await client.post("/extract-drawing-intent", json=payload,
                                       headers={"X-Service-Token": "test-service", "X-Student-ID": "101"})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertTrue(result.json()["success"])
            self.assertEqual(result.json()["draft"]["start"], "A")

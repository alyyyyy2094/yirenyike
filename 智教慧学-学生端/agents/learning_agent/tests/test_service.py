"""仅服务端委托可触发模型；测试使用真实协议与隔离模型传输。"""
import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from learning_agent.agent_contracts import AGENT_ROUTES
from learning_agent.drawing_intent import (
    DrawingCallRecord, DrawingIntentDraft, DrawingIntentRun,
)
from learning_agent.metrics import reset_metrics
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = ModelSettings(api_key=SecretStr("test-key"))
        self.app = create_app(settings, SecretStr("test-service"))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")
        self.headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_every_business_route_rejects_missing_service_token(self):
        for method, path in AGENT_ROUTES:
            if (method, path) in {("GET", "/health"), ("GET", "/version")}:
                continue
            result = await self.client.request(method, path, json={})
            self.assertEqual(result.status_code, 401, f"{method} {path} -> {result.status_code}")

    async def test_legacy_plan_route_is_gone(self):
        result = await self.client.post("/plan", json={}, headers=self.headers)
        self.assertEqual(result.status_code, 404)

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
        app = create_app(settings, SecretStr("test-service"))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            result = await client.post("/workspace/step", content=b"x" * 20_000,
                                       headers={**self.headers, "Content-Type": "application/json"})
        self.assertEqual(result.status_code, 413)

    async def test_student_rate_limit_returns_429_with_retry_after(self):
        settings = ModelSettings(api_key=SecretStr(""), rate_limit_per_minute=1)
        app = create_app(settings, SecretStr("test-service"))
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
        app = create_app(settings, SecretStr("test-service"))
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
        self.assertNotIn("planning.legacy_plan", capabilities)
        self.assertEqual(capabilities["planning.generic_plan"]["endpoint"], "/v2/plan")
        self.assertEqual(capabilities["planning.local_replan"]["status"], "fallback")
        self.assertIn("tutoring.section_tutoring", capabilities)
        self.assertEqual(data["deprecated"], [])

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

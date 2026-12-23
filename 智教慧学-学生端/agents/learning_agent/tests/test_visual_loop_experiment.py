"""W14 Agent 实验反馈端点与修复消费测试；零真实模型调用。"""
import copy
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr

from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.visual_agent_loop import FEEDBACK_KEYS, validate_loop_feedback
from learning_agent.visual_apps import Request, run_app
from tests.test_visual_edit_repair import (
    SHARED_FIELDS, SHARED_HTML, SHARED_MAPPING, ScriptedTransport,
    artifact, intent, make_request, shared_artifact, slot,
)

SENTINEL = "不可信反馈哨兵-不得回显"


def diagnostic(**overrides):
    value = {
        "schema": "visual_browser_diagnostic.v1",
        "code": "control_disabled",
        "stage": "action",
        "step_index": 1,
        "control_index": 0,
        "action": "click",
        "first_divergence": True,
        "snapshot_consistent": True,
        "retryable": True,
        "fingerprint_changed": True,
    }
    value.update(overrides)
    return value


def budget(**overrides):
    value = {"calls_left": 4, "tokens_left": 5000, "repairs_left": 2}
    value.update(overrides)
    return value


class VisualLoopExperimentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.settings = ModelSettings(
            api_key=SecretStr("test-key"), visual_loop_experiment_enabled=True,
        )
        self.app = create_app(self.settings, SecretStr("test-service"))
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test",
        )
        self.headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}

    async def asyncTearDown(self):
        await self.client.aclose()

    def test_flag_defaults_off_and_reads_environment(self):
        self.assertFalse(ModelSettings().visual_loop_experiment_enabled)
        with patch.dict(os.environ, {"PLANNING_VISUAL_LOOP_EXPERIMENT": "true"}):
            self.assertTrue(ModelSettings.from_environment().visual_loop_experiment_enabled)
        with patch.dict(os.environ, {"PLANNING_VISUAL_LOOP_EXPERIMENT": "off"}):
            self.assertFalse(ModelSettings.from_environment().visual_loop_experiment_enabled)

    async def test_endpoint_disabled_returns_404_and_missing_token_401(self):
        disabled_app = create_app(
            ModelSettings(api_key=SecretStr("test-key")), SecretStr("test-service"),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=disabled_app), base_url="http://test",
        ) as client:
            response = await client.post(
                "/visual-experiment/loop-feedback",
                json={"student_id": "101", "attempts": [], "observation": {}, "budget": {}},
                headers=self.headers,
            )
            self.assertEqual(response.status_code, 404)
            denied = await client.post(
                "/visual-experiment/loop-feedback", json={},
            )
            self.assertEqual(denied.status_code, 401)

    async def test_endpoint_returns_feedback_with_zero_model_calls(self):
        with patch(
            "learning_agent.visual_apps.DeepSeekTransport.complete",
            new=AsyncMock(side_effect=AssertionError("不得调用模型")),
        ) as complete:
            response = await self.client.post(
                "/visual-experiment/loop-feedback",
                json={
                    "student_id": "101",
                    "attempts": [],
                    "observation": diagnostic(),
                    "budget": budget(),
                },
                headers=self.headers,
            )
            self.assertEqual(response.status_code, 200, response.text)
            feedback = response.json()
            validate_loop_feedback(feedback)
            self.assertEqual(set(feedback), FEEDBACK_KEYS)
            self.assertFalse(feedback["stop"])
            self.assertEqual(feedback["reason_code"], "continue")
            complete.assert_not_called()

            stopped = await self.client.post(
                "/visual-experiment/loop-feedback",
                json={
                    "student_id": "101",
                    "attempts": [],
                    "observation": diagnostic(code="unknown_error"),
                    "budget": budget(),
                },
                headers=self.headers,
            )
            self.assertEqual(stopped.status_code, 200, stopped.text)
            self.assertTrue(stopped.json()["stop"])
            self.assertEqual(stopped.json()["reason_code"], "unknown_evidence")
            complete.assert_not_called()

    async def test_endpoint_rejects_bad_input_without_echoing_sentinel(self):
        response = await self.client.post(
            "/visual-experiment/loop-feedback",
            json={
                "student_id": "101",
                "attempts": [],
                "observation": diagnostic(extra=SENTINEL),
                "budget": budget(),
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(SENTINEL, response.text)

    async def test_repair_consumes_validated_loop_feedback_and_honors_stop(self):
        feedback = {
            "schema": "visual_agent_feedback.v1",
            "step_index": 1,
            "code": "control_disabled",
            "stage": "action",
            "first_divergence": True,
            "snapshot_consistent": True,
            "previous_fingerprint_changed": None,
            "fingerprint_changed": True,
            "repeated_diagnostic_count": 0,
            "attempt_count": 0,
            "remaining": {"calls": 4, "tokens": 5000, "repairs": 2},
            "stop": False,
            "reason_code": "continue",
        }
        fixed_html = SHARED_HTML.replace(
            '<output id="out">就绪</output>', '<output id="out">已修复</output>',
        )
        output = artifact("共享栈演示", fixed_html, SHARED_FIELDS, SHARED_MAPPING)
        transport = ScriptedTransport(output)
        request = make_request(
            "repair",
            artifact=shared_artifact(),
            slot=slot(state_schema="shared.stack.v1"),
            intent=intent(),
            plan_hash="hash",
            context={"previous_requirements": {
                "required": ["左栈入栈", "右栈出栈"], "excluded": ["固定分区"],
                "required_actions": ["左栈入栈", "右栈出栈"], "convention": "下标从零开始",
            }},
            issues={
                "first_failure": {
                    "name": "c1", "width": 960, "ok": False, "matched": False,
                    "mismatches": [{"key": "x", "expected": 1, "actual": 2}],
                },
                "other_failures": [], "cases": [], "reference_count": 0,
                "loop_feedback": feedback,
            },
        )
        original = request.model_dump()
        result = await run_app(
            ModelSettings(api_key=SecretStr("test")), "repair", request, transport=transport,
        )
        self.assertEqual(transport.calls, 1)
        self.assertEqual(transport.sent[0]["loop_feedback"], feedback)
        self.assertIn("data.loop_feedback", transport.prompts[0])
        self.assertNotIn("student_id", transport.sent[0])
        self.assertEqual(request.model_dump(), original)
        self.assertEqual(result["usage"], {"prompt_tokens": 13, "completion_tokens": 7})

        stopped = copy.deepcopy(feedback)
        stopped.update(stop=True, reason_code="repeated_diagnostic")
        stopped_transport = ScriptedTransport(output)
        stopped_request = make_request(
            "repair",
            artifact=shared_artifact(),
            slot=slot(state_schema="shared.stack.v1"),
            intent=intent(),
            plan_hash="hash",
            issues={"error": "x", "loop_feedback": stopped},
        )
        with self.assertRaises(ValueError):
            await run_app(
                ModelSettings(api_key=SecretStr("test")), "repair", stopped_request,
                transport=stopped_transport,
            )
        self.assertEqual(stopped_transport.calls, 0)


if __name__ == "__main__":
    unittest.main()

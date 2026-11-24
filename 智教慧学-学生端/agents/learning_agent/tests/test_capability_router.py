import json
import unittest
from unittest.mock import AsyncMock

from pydantic import SecretStr

from learning_agent.capability_router import RouteCapabilityInput, decide_capability_route
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.teaching_step import TeachingStepInput, decide_teaching_step


class CapabilityRouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("fixture-model"))

    async def test_router_returns_structured_capability(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "practice", "confidence": 0.88,
            "reason": "学生要求带练", "needs_clarification": False,
        }), 12, 6)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="带我做一道 BFS 题"),
            fake,
        )
        self.assertEqual(result["capability"], "practice")
        self.assertAlmostEqual(result["confidence"], 0.88)
        self.assertEqual(result["prompt_tokens"], 12)
        system = fake.complete.await_args.args[0][0]["content"]
        self.assertIn("只判断", system)
        self.assertIn("practice", system)
        self.assertIn("相关资料", system)
        self.assertIn("needs_clarification=false", system)

    async def test_router_accepts_four_actions_with_local_hint(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "demo", "confidence": 0.96, "hints_only": False,
            "actions": [
                {"capability": "demo", "instruction": "画 AOE"},
                {"capability": "demo", "instruction": "沿用原图画拓扑", "reuse_example": True},
                {"capability": "practice", "instruction": "出一道栈题", "hints_only": True},
                {"capability": "tutor", "instruction": "答完讲解"},
            ],
        }), 12, 6)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10, message="先画图再带练"),
            fake,
        )
        self.assertFalse(result["hints_only"])
        self.assertEqual([action["hints_only"] for action in result["actions"]], [None, None, True, None])

    async def test_router_rejects_unknown_capability(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "verify", "confidence": 0.9,
            "reason": "invalid", "needs_clarification": False,
        }), 1, 1)
        with self.assertRaises(ValueError):
            await decide_capability_route(
                self.settings,
                RouteCapabilityInput(student_id="101", course_id=10, message="测试"),
                fake,
            )

    async def test_teaching_prompt_uses_capability_pack(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "kind": "respond", "strategy": "explain", "reply": "讲解。",
        }), 1, 1)
        inputs = TeachingStepInput(
            student_id="101", course_id=10, capability="practice",
            capability_label="出题带练", message="带我做题",
        )
        await decide_teaching_step(self.settings, inputs, fake)
        system = fake.complete.await_args.args[0][0]["content"]
        self.assertIn("当前能力：practice", system)
        self.assertIn("禁止输出完整步骤", system)

    def test_backend_payload_with_capability_label_is_accepted(self):
        inputs = TeachingStepInput.model_validate({
            "student_id": "101", "course_id": 10, "capability": "tutor",
            "capability_label": "讲解", "message": "相关资料呢",
            "teaching_state": {}, "available_actions": [],
        })
        self.assertEqual(inputs.capability_label, "讲解")

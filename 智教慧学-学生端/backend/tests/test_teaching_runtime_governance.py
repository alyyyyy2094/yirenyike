"""P8 运行时治理：正式命令策略、上下文预算和 Schema 注册表。"""
import unittest

from app.services.teaching_runtime.context_budget import fit_payload
from app.services.teaching_runtime.p4.coordinator import build_step_input
from app.services.teaching_runtime.p4.state import empty_state
from app.services.teaching_runtime.p5.formal import FormalAction
from app.services.teaching_runtime.policy import policy_for


class RuntimeGovernanceTests(unittest.TestCase):
    def test_every_formal_action_has_policy(self):
        for action in FormalAction.__args__:
            policy = policy_for(f"formal:{action}")
            self.assertIsNotNone(policy, action)
            self.assertTrue(policy.formal_write, action)

    def test_context_budget_is_attached_without_private_key(self):
        payload = build_step_input(
            state=empty_state(), message="带我做一道 BFS 题",
            last_observation={}, student_id=60, course_id=1, section_uid="s1",
            independent_check=False,
            remaining={"model_calls": 3, "expert_calls": 1, "tool_calls": 4, "steps": 5},
        )
        self.assertIn("context_budget", payload)
        self.assertNotIn("_context_budget", payload)
        self.assertFalse(payload["context_budget"]["trimmed"])

    def test_fact_card_tool_is_visible_to_tutor_and_explain(self):
        from app.services.teaching_runtime.capabilities import get_capability
        from app.services.teaching_runtime.p4.strategies import STRATEGIES, available_actions

        self.assertIn("read_fact_card", get_capability("tutor").tools)
        self.assertIn("read_fact_card", {item["name"] for item in available_actions()})
        self.assertIn("read_fact_card", STRATEGIES["explain"].allowed_tools)

    def test_fit_payload_trims_long_message(self):
        payload = fit_payload({"message": "数据" * 20000, "permissions": {}}, max_tokens=1000)
        self.assertTrue(payload["_context_budget"]["trimmed"])
        self.assertLess(len(payload["message"]), 40000)


if __name__ == "__main__":
    unittest.main()

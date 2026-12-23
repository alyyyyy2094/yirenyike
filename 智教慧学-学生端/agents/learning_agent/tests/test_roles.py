"""角色注册表与旧规划兼容入口；旧诊断/辅导契约已退场。"""
from __future__ import annotations

import unittest

from learning_agent.planner import PlanningAgent as LegacyPlanningAgent
from learning_agent.role_registry import (
    SERVICE_ENDPOINTS, capability_for_endpoint, describe_capabilities, describe_roles, describe_service,
)
from learning_agent.roles.planning import PlanningAgent
from learning_agent.samples import load_sample


class RoleRegistryTests(unittest.TestCase):
    def test_planning_import_and_optional_record_remain_compatible(self):
        self.assertIs(LegacyPlanningAgent, PlanningAgent)
        request, context, _ = load_sample("normal")
        proposal, record = PlanningAgent().plan_with_record(request, context)
        self.assertEqual(proposal.status, "proposed")
        self.assertEqual(record.role, "planning")
        self.assertEqual(record.decision_id, proposal.decision_id)

    def test_registry_marks_three_roles_as_model_ready(self):
        roles = {item["role"]: item for item in describe_roles()}
        self.assertEqual(set(roles), {"planning", "diagnosis", "tutoring"})
        self.assertTrue(all(item["status"] == "model_ready" for item in roles.values()))
        self.assertTrue(all(item["tool_ports_status"] == "declared_only" for item in roles.values()))

    def test_capability_registry_uses_three_roles_and_has_no_legacy_plan(self):
        capabilities = {item["capability_id"]: item for item in describe_capabilities()}
        self.assertEqual({item["role"] for item in capabilities.values()},
                         {"planning", "diagnosis", "tutoring"})
        self.assertEqual(capabilities["planning.understand_goal"]["role"], "planning")
        self.assertEqual(capabilities["planning.generic_plan"]["endpoint"], "/v2/plan")
        self.assertNotIn("planning.legacy_plan", capabilities)
        self.assertEqual(capabilities["planning.local_replan"]["status"], "fallback")
        self.assertEqual(capabilities["tutoring.section_qa"]["role"], "tutoring")
        self.assertEqual(capabilities["tutoring.section_tutoring"]["role"], "tutoring")
        self.assertEqual(capability_for_endpoint("/v2/plan")["capability_id"], "planning.generic_plan")
        self.assertIsNone(capability_for_endpoint("/plan", "POST"))
        self.assertEqual(describe_service()["deprecated"], [])

    def test_service_registry_covers_every_http_route_once(self):
        registered = {(item["method"], item["endpoint"]) for item in describe_capabilities()}
        registered.update((item["method"], item["endpoint"]) for item in SERVICE_ENDPOINTS)
        expected = {
            ("POST", "/v2/plan"), ("POST", "/diagnose"),
            ("POST", "/tutor"), ("POST", "/replan-local"), ("POST", "/understand-goal"),
            ("POST", "/ask-section"), ("POST", "/tutor-section"), ("POST", "/extract-drawing-intent"),
            ("POST", "/teaching/step"), ("POST", "/route-capability"), ("POST", "/workspace/step"),
            ("POST", "/visuals/plan"), ("POST", "/visuals/generate"), ("POST", "/visual-apps/{phase}"),
            ("POST", "/visual-experiment/loop-feedback"),
            ("GET", "/health"), ("GET", "/ready"), ("GET", "/version"), ("GET", "/metrics"),
            ("GET", "/capabilities"), ("POST", "/choose-learning-tool"),
        }
        self.assertEqual(registered, expected)
        self.assertEqual(len(registered), len(describe_capabilities()) + len(SERVICE_ENDPOINTS))


if __name__ == "__main__":
    unittest.main()

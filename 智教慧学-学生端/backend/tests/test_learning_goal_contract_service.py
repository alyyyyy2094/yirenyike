"""已确认目标合同：从确认路线生成合同、锚点和步骤。"""
import unittest
from types import SimpleNamespace

from app.schemas.learning_goal import (
    ConfirmedGoal,
    ConfirmedGoalRoute,
    GoalCapabilityStep,
    GoalMaterialAnchor,
    GoalPlan,
    GoalRouteStep,
    GoalScope,
)
from app.services.learning_goal_contract_service import LearningGoalContractService


def _capability() -> GoalCapabilityStep:
    return GoalCapabilityStep(
        capability_id="section.6.3",
        version="1",
        label="BFS 手推",
        section_uid="s63",
        method="bfs",
        rule_id="section.6.3.bfs.v1",
        materials=[GoalMaterialAnchor(section_uid="s63", section_name="6.3 图的遍历")],
    )


def _confirmed() -> ConfirmedGoal:
    plan = GoalPlan(
        scope=GoalScope(
            status="resolved", kind="section", reason="resolved",
            section_uid="s63", section_name="6.3 图的遍历",
        ),
        object="BFS",
        action="练习",
        method="bfs",
        evidence="两道未见题独立通过",
        conditions=["先给提示"],
        quotes=["带我练 BFS"],
    )
    route = ConfirmedGoalRoute(
        version=1,
        steps=[GoalRouteStep(
            section_uid="s63", title="6.3 图的遍历", scope="node:s63",
            reason="练习 BFS", minutes=20, state="start", method="bfs",
            capability_id="section.6.3", capability=_capability(),
        )],
    )
    return ConfirmedGoal(version=1, plan=plan, minutes=20), route


class GoalContractServiceTests(unittest.TestCase):
    def test_build_creates_contract_anchor_and_route(self):
        confirmed, route = _confirmed()
        contract, anchors, goal_route = LearningGoalContractService.build(
            student=101, course_id=10, session_id="session-1",
            confirmed=confirmed, confirmed_route=route,
        )
        self.assertEqual(contract.goal_id, "goal:session-1:1")
        self.assertEqual(contract.include[0].ref, "s63")
        self.assertIn("两道未见题独立通过", contract.success_evidence)
        self.assertEqual(anchors[0].section_uid, "s63")
        self.assertEqual(anchors[0].method, "bfs")
        self.assertTrue(anchors[0].can_verify)
        self.assertEqual(anchors[0].verification_rule, "section.6.3.bfs.v1")
        micro = next(item for item in anchors if item.level == "micro_topic"
                     and item.micro_topic_id == "bfs.discovery")
        self.assertEqual(goal_route.steps[0].anchor_id, micro.anchor_id)
        self.assertEqual(goal_route.steps[0].status, "planned")
        self.assertTrue(goal_route.steps[0].can_verify)
        self.assertTrue(any(item.level == "micro_topic" and item.micro_topic_id == "bfs.discovery"
                            for item in anchors))

    def test_anchor_for_step_prefers_micro_topic_when_no_action_option(self):
        confirmed, route = _confirmed()
        _, anchors, _ = LearningGoalContractService.build(
            student=101, course_id=10, session_id="session-2",
            confirmed=confirmed, confirmed_route=route,
        )
        record = SimpleNamespace(anchors=[anchor.model_dump(mode="json") for anchor in anchors])
        step = GoalRouteStep(
            section_uid="s63", title="6.3 图的遍历", scope="node:s63",
            reason="练习 BFS", minutes=20, state="start", method="bfs",
            capability_id="section.6.3", capability=_capability(),
        )
        micro = next(item for item in anchors if item.level == "micro_topic"
                     and item.micro_topic_id == "bfs.discovery")
        self.assertEqual(
            LearningGoalContractService.anchor_for_step(record, step),
            micro.anchor_id,
        )

    def test_anchor_for_step_keeps_explicit_action_option(self):
        confirmed, route = _confirmed()
        routed = route.model_copy(update={"steps": [
            route.steps[0].model_copy(update={"action_option_id": "opt-1"}),
        ]})
        _, anchors, _ = LearningGoalContractService.build(
            student=101, course_id=10, session_id="session-3",
            confirmed=confirmed, confirmed_route=routed,
        )
        record = SimpleNamespace(anchors=[anchor.model_dump(mode="json") for anchor in anchors])
        step = routed.steps[0]
        expected = next(item for item in anchors if item.action_option_id == "opt-1")
        self.assertEqual(
            LearningGoalContractService.anchor_for_step(record, step),
            expected.anchor_id,
        )


if __name__ == "__main__":
    unittest.main()

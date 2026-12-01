"""教学 Agent 合同：目标、锚点、路线步骤的结构校验。"""
import unittest

from pydantic import ValidationError

from app.schemas.learning_agent_contracts import (
    Anchor,
    GoalContract,
    GoalRoute,
    GoalScopeRef,
    RouteStep,
    validate_contract_bundle,
)


def _goal() -> GoalContract:
    return GoalContract(
        goal_id="goal:bfs",
        outcome="能独立手推 BFS 并解释入队标记",
        include=[GoalScopeRef(kind="section", ref="s-bfs", label="6.3 图的遍历")],
        success_evidence=["两道未见题独立通过", "能解释入队标记"],
    )


def _anchor(**changes) -> Anchor:
    data = dict(
        anchor_id="anchor:bfs", level="section", label="6.3 图的遍历",
        section_uid="s-bfs", section_name="6.3 图的遍历",
        can_teach=True, can_verify=True,
        resource_refs=["chunk:bfs"], verification_rule="section.6.3",
    )
    data.update(changes)
    return Anchor(**data)


def _route(goal_id: str = "goal:bfs") -> GoalRoute:
    return GoalRoute(
        goal_id=goal_id,
        steps=[RouteStep(
            step_id="step:1", position=0, anchor_id="anchor:bfs",
            capability="practice", action="做一道 BFS 题",
            resource_refs=["question:bfs"], verification_rule="section.6.3",
            can_verify=True,
        )],
    )


class AgentContractTests(unittest.TestCase):
    def test_valid_bundle(self):
        self.assertTrue(validate_contract_bundle(_goal(), [_anchor()], _route()))

    def test_duplicate_include_rejected(self):
        with self.assertRaises(ValidationError):
            GoalContract(
                goal_id="goal:dup",
                outcome="重复范围",
                include=[
                    GoalScopeRef(kind="section", ref="s1"),
                    GoalScopeRef(kind="section", ref="s1"),
                ],
                success_evidence=["一次验证"],
            )

    def test_include_and_exclude_conflict(self):
        with self.assertRaises(ValidationError):
            GoalContract(
                goal_id="goal:conflict",
                outcome="冲突范围",
                include=[GoalScopeRef(kind="section", ref="s1")],
                exclude=[GoalScopeRef(kind="section", ref="s1")],
                success_evidence=["一次验证"],
            )

    def test_anchor_cannot_verify_without_rule(self):
        with self.assertRaises(ValidationError):
            _anchor(verification_rule=None)

    def test_anchor_cannot_teach_without_resource(self):
        with self.assertRaises(ValidationError):
            _anchor(resource_refs=[])

    def test_route_step_cannot_verify_without_rule(self):
        with self.assertRaises(ValidationError):
            RouteStep(
                step_id="step:1", position=0, anchor_id="anchor:bfs",
                capability="practice", action="练习",
                resource_refs=["question:bfs"], can_verify=True,
            )

    def test_route_step_planned_requires_resource(self):
        with self.assertRaises(ValidationError):
            RouteStep(
                step_id="step:1", position=0, anchor_id="anchor:bfs",
                capability="practice", action="练习",
            )

    def test_route_rejects_forward_dependency(self):
        with self.assertRaises(ValidationError):
            GoalRoute(goal_id="goal:bfs", steps=[
                RouteStep(
                    step_id="step:1", position=0, anchor_id="anchor:bfs",
                    capability="practice", action="练习", resource_refs=["q1"],
                    depends_on=["step:2"],
                ),
                RouteStep(
                    step_id="step:2", position=1, anchor_id="anchor:bfs",
                    capability="practice", action="练习", resource_refs=["q2"],
                ),
            ])

    def test_bundle_rejects_missing_anchor(self):
        route = _route()
        with self.assertRaises(ValueError):
            validate_contract_bundle(_goal(), [_anchor(anchor_id="anchor:other")], route)

    def test_bundle_rejects_goal_mismatch(self):
        with self.assertRaises(ValueError):
            validate_contract_bundle(_goal(), [_anchor()], _route("goal:other"))

    def test_bundle_rejects_step_verification_rule_mismatch(self):
        route = _route()
        broken = route.model_copy(update={"steps": [
            route.steps[0].model_copy(update={"verification_rule": "another:rule"}),
        ]})
        with self.assertRaises(ValueError):
            validate_contract_bundle(_goal(), [_anchor()], broken)


if __name__ == "__main__":
    unittest.main()

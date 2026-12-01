"""诊断驱动路线草案：弱点优先、资源缺失阻断、只读结构。"""
import unittest
from datetime import datetime

from app.schemas.learning_agent_contracts import (
    Anchor,
    GoalContract,
    GoalScopeRef,
    WeaknessEvidenceSummary,
)
from app.schemas.learning_weakness import WeaknessItem, WeaknessProfile, WeaknessSummary
from app.services.learning_route_planner import propose_route


def _contract() -> GoalContract:
    return GoalContract(
        goal_id="goal:1", outcome="掌握 BFS 和队列",
        include=[
            GoalScopeRef(kind="section", ref="s1", label="6.3 图的遍历"),
            GoalScopeRef(kind="section", ref="s2", label="3.3 循环队列"),
        ],
        success_evidence=["两道题独立通过"],
    )


def _anchor(anchor_id: str, section_uid: str, *, teach: bool = True,
            verify: bool = True) -> Anchor:
    return Anchor(
        anchor_id=anchor_id, level="section", label=section_uid,
        section_uid=section_uid, section_name=section_uid,
        can_teach=teach, can_verify=verify,
        resource_refs=["section:" + section_uid] if teach else [],
        verification_rule="rule:v1" if verify else None,
    )


def _weakness(section_uid: str, status: str, severity: str = "high") -> WeaknessItem:
    return WeaknessItem(
        weakness_id="weakness:" + section_uid, status=status, severity=severity,
        confidence="high", claim="测试弱点", section_uid=section_uid,
        section_name=section_uid, evidence_refs=["attempt:" + section_uid],
        evidence=WeaknessEvidenceSummary(answered=3, wrong_total=2),
        next_probe="先补练",
    )


def _profile(*items: WeaknessItem) -> WeaknessProfile:
    return WeaknessProfile(
        course_id=1, captured_at=datetime(2026, 11, 26, 12, 0),
        evidence_version="ev-1", weaknesses=list(items),
        summary=WeaknessSummary(active=sum(1 for item in items if item.status == "active")),
    )


class RoutePlannerTests(unittest.TestCase):
    def test_active_weakness_comes_first(self):
        route = propose_route(
            _contract(),
            [_anchor("a2", "s2"), _anchor("a1", "s1")],
            _profile(_weakness("s1", "active"), _weakness("s2", "pending")),
        )
        self.assertEqual(route.steps[0].anchor_id, "a1")
        self.assertEqual(route.steps[0].capability, "practice")
        self.assertEqual(route.steps[0].status, "planned")
        self.assertEqual(route.steps[1].depends_on, [route.steps[0].step_id])

    def test_missing_resources_becomes_blocked(self):
        route = propose_route(
            _contract(),
            [
                _anchor("a1", "s1", teach=False, verify=False),
                _anchor("a2", "s2"),
            ],
            _profile(),
        )
        blocked = next(step for step in route.steps if step.anchor_id == "a1")
        self.assertEqual(blocked.status, "blocked")
        self.assertTrue(route.blocked)

    def test_reading_only_when_cannot_verify(self):
        route = propose_route(
            _contract(),
            [_anchor("a1", "s1", verify=False)],
            _profile(),
        )
        self.assertEqual(route.steps[0].status, "reading_only")
        self.assertEqual(route.steps[0].capability, "tutor")


if __name__ == "__main__":
    unittest.main()


class RoutePlannerV2Tests(unittest.TestCase):
    def _contract(self, budget=None):
        return GoalContract(
            goal_id="goal:v2", outcome="掌握 BFS 和循环队列",
            include=[
                GoalScopeRef(kind="section", ref="s63", label="6.3 图的遍历"),
                GoalScopeRef(kind="section", ref="s33", label="3.3 循环队列"),
            ],
            success_evidence=["两道题独立通过"], time_budget_minutes=budget,
        )

    def _anchor(self, anchor_id, uid, name):
        return Anchor(
            anchor_id=anchor_id, level="section", label=name,
            section_uid=uid, section_name=name,
            can_teach=True, can_verify=True,
            resource_refs=["section:" + uid], verification_rule="rule:v1",
        )

    def _weakness(self, uid, name, status="active"):
        return WeaknessItem(
            weakness_id="weakness:" + uid, status=status, severity="high",
            confidence="high", claim="测试弱点", section_uid=uid, section_name=name,
            evidence_refs=["attempt:" + uid],
            evidence=WeaknessEvidenceSummary(answered=3, wrong_total=2, review_due=2),
            next_probe="先补练",
        )

    def test_prerequisite_blocks_when_unmet(self):
        route = propose_route(
            self._contract(),
            [self._anchor("a63", "s63", "6.3 图的遍历")],
            _profile(self._weakness("s33", "3.3 循环队列")),
        )
        step = route.steps[0]
        self.assertEqual(step.status, "blocked")
        self.assertIn("section:3.3", step.prerequisite_refs)
        self.assertIn("先修", step.why)

    def test_composite_goal_inserts_available_prerequisite_step(self):
        contract = self._contract().model_copy(update={"include": [
            GoalScopeRef(kind="section", ref="s63", label="6.3 图的遍历"),
            GoalScopeRef(kind="section", ref="s62", label="6.2 二叉树"),
        ]})
        route = propose_route(
            contract,
            [
                self._anchor("a63", "s63", "6.3 图的遍历"),
                self._anchor("a62", "s62", "6.2 二叉树"),
            ],
            _profile(
                self._weakness("s63", "6.3 图的遍历", "active"),
                self._weakness("s62", "6.2 二叉树", "pending"),
            ),
        )
        self.assertEqual(route.steps[0].anchor_id, "a62")
        self.assertIn("先修", route.steps[0].why)
        self.assertEqual(route.steps[1].anchor_id, "a63")
        self.assertNotEqual(route.steps[1].status, "blocked")

    def test_time_budget_trims_steps(self):
        route = propose_route(
            self._contract(budget=20),
            [self._anchor("a63", "s63", "6.3 图的遍历"),
             self._anchor("a33", "s33", "3.3 循环队列")],
            _profile(),
        )
        self.assertEqual(len(route.steps), 1)
        self.assertIn("跳过 1 步", route.notes)

    def test_success_estimate_and_review_refs(self):
        route = propose_route(
            self._contract(),
            [self._anchor("a33", "s33", "3.3 循环队列")],
            _profile(self._weakness("s33", "3.3 循环队列")),
        )
        step = route.steps[0]
        self.assertEqual(step.estimated_success, 0.25)
        self.assertEqual(step.target_success, 0.75)
        self.assertIn("review:s33", step.review_due_refs)
        self.assertIn("到期复习", step.why)

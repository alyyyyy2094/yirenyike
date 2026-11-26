"""路由评测集：场景覆盖、评分器和离线汇总。"""
import unittest
from collections import Counter
from pathlib import Path

from app.services.learning_routing_eval import EvalCase, evaluate, load_eval_set, score_case

FIXTURE = Path(__file__).parent / "fixtures" / "routing_eval_2026-11-26.json"
HOLDOUT = Path(__file__).parent / "fixtures" / "routing_eval_holdout_2026-11-26.json"


def _perfect_route(case: EvalCase) -> dict:
    expect = case.expect
    capability = expect.capability or (
        expect.allowed_capabilities[0] if expect.allowed_capabilities else "tutor"
    )
    actions = [
        {
            "capability": item,
            "instruction": "执行该动作",
            "reuse_example": bool(expect.action_reuse_example),
            "hints_only": True if expect.action_hints_only else None,
        }
        for item in expect.action_capabilities
    ]
    while len(actions) < expect.min_actions:
        actions.append({
            "capability": capability, "instruction": "补充动作",
            "reuse_example": bool(expect.action_reuse_example),
            "hints_only": True if expect.action_hints_only else None,
        })
    return {
        "capability": capability,
        "confidence": 1.0,
        "needs_clarification": bool(expect.needs_clarification),
        "actions": actions,
        "hints_only": bool(expect.hints_only),
    }


class RoutingEvalTests(unittest.TestCase):
    def setUp(self):
        self.eval_set = load_eval_set(FIXTURE)

    def test_fixture_has_coverage_and_unique_ids(self):
        self.assertGreaterEqual(len(self.eval_set.cases), 50)
        ids = [case.id for case in self.eval_set.cases]
        self.assertEqual(len(ids), len(set(ids)))
        capabilities = set()
        for case in self.eval_set.cases:
            if case.expect.capability:
                capabilities.add(case.expect.capability)
            elif case.expect.allowed_capabilities:
                capabilities.add(case.expect.allowed_capabilities[0])
            elif case.expect.action_capabilities:
                capabilities.add(case.expect.action_capabilities[0])
        self.assertEqual(
            capabilities,
            {"tutor", "practice", "demo", "diagnose", "plan", "review", "task"},
        )
        tags = {tag for case in self.eval_set.cases for tag in case.tags}
        self.assertTrue({"single_intent", "compound", "followup", "correction",
                         "task_boundary", "ambiguous", "safety"} <= tags)

    def test_holdout_fixture_is_independent_and_balanced(self):
        holdout = load_eval_set(HOLDOUT)
        self.assertEqual(len(holdout.cases), 120)
        baseline_ids = {case.id for case in self.eval_set.cases}
        holdout_ids = [case.id for case in holdout.cases]
        self.assertEqual(len(holdout_ids), len(set(holdout_ids)))
        self.assertFalse(baseline_ids & set(holdout_ids), "留出集 ID 不能与基线重复")
        capabilities = Counter(
            case.expect.capability
            or (case.expect.allowed_capabilities[0] if case.expect.allowed_capabilities else "unknown")
            for case in holdout.cases
        )
        for name in ("tutor", "practice", "demo", "diagnose", "plan", "review", "task"):
            self.assertGreaterEqual(capabilities[name], 10, name)
        tags = Counter(tag for case in holdout.cases for tag in case.tags)
        for name in ("task_boundary", "safety", "compound", "followup", "correction", "ambiguous"):
            self.assertGreaterEqual(tags[name], 5, name)

    def test_perfect_route_scores_all_cases(self):
        predictions = {case.id: _perfect_route(case) for case in self.eval_set.cases}
        summary = evaluate(self.eval_set, predictions)
        self.assertEqual(summary.failed, 0, summary.failures)
        self.assertEqual(summary.accuracy, 1.0)

    def test_wrong_capability_is_reported(self):
        case = next(item for item in self.eval_set.cases if item.id == "tutor-bfs-queue")
        result = score_case(case, {
            "capability": "practice", "confidence": 0.9,
            "needs_clarification": False, "actions": [],
        })
        self.assertFalse(result.passed)
        self.assertTrue(any("能力应为 tutor" in item for item in result.failures))

    def test_missing_prediction_counts_as_failure(self):
        summary = evaluate(self.eval_set, {})
        self.assertEqual(summary.passed, 0)
        self.assertEqual(summary.failed, len(self.eval_set.cases))
        self.assertTrue(all("缺少预测" in item.failures for item in summary.failures))

    def test_action_order_is_checked(self):
        case = next(item for item in self.eval_set.cases
                    if item.id == "compound-explain-practice")
        result = score_case(case, {
            "capability": "tutor", "confidence": 0.9,
            "needs_clarification": False,
            "actions": [
                {"capability": "practice", "instruction": "先出题"},
                {"capability": "tutor", "instruction": "再解释"},
            ],
        })
        self.assertFalse(result.passed)
        self.assertTrue(any("动作顺序" in item for item in result.failures))


if __name__ == "__main__":
    unittest.main()

"""教学支架建议：独立验证封顶、薄弱优先、受助多则减少提示。"""
import unittest

from app.services.teaching_runtime.p4.strategies import recommend_scaffold


class ScaffoldPolicyTests(unittest.TestCase):
    def test_independent_check_caps_at_two(self):
        policy = recommend_scaffold(
            current_strategy="explain", hint_rung=4, independent_check=True,
        )
        self.assertEqual(policy["recommended_strategy"], "verify")
        self.assertEqual(policy["max_hint_rung"], 2)
        self.assertEqual(policy["answer_policy"], "hints_only")

    def test_weak_node_prefers_contrast(self):
        policy = recommend_scaffold(
            current_strategy="explain", hint_rung=0, independent_check=False,
            learner_card={"weak_nodes": [{"node_name": "BFS", "mastery_degree": 1.0}]},
        )
        self.assertEqual(policy["recommended_strategy"], "contrast")
        self.assertEqual(policy["max_hint_rung"], 3)
        self.assertIn("BFS", policy["rationale"])

    def test_high_hint_rung_uses_explanation(self):
        policy = recommend_scaffold(
            current_strategy="contrast", hint_rung=4, independent_check=False,
        )
        self.assertEqual(policy["recommended_strategy"], "explain")
        self.assertEqual(policy["max_hint_rung"], 5)

    def test_high_assistance_reduces_hint_budget(self):
        policy = recommend_scaffold(
            current_strategy="explain", hint_rung=1, independent_check=False,
            learner_card={"hint_assisted_rate": 0.7},
        )
        self.assertEqual(policy["recommended_strategy"], "practice")
        self.assertEqual(policy["max_hint_rung"], 3)
        self.assertIn("受助", policy["rationale"])

    def test_start_prefers_prediction(self):
        policy = recommend_scaffold(
            current_strategy="explain", hint_rung=0, independent_check=False,
        )
        self.assertEqual(policy["recommended_strategy"], "predict")
        self.assertEqual(policy["max_hint_rung"], 3)


if __name__ == "__main__":
    unittest.main()

"""难度加权与证据量置信度（掌握度增强 P1）纯函数回归。

- 客观题做对按难度给 4.00~5.00、做错恒 0；主观题不叠加；难度缺失/越界回退 d=3。
- confidence_of 分档仅展示，不改分值。
"""
import unittest

from app.services.mastery_service import MasteryService, confidence_of


class DifficultyWeightTests(unittest.TestCase):
    def deg(self, qtype, score, is_true, difficulty=None, retried=False):
        return MasteryService._calc_degree(qtype, score, is_true, difficulty, retried)

    def test_objective_correct_scales_with_difficulty(self):
        self.assertEqual(self.deg("single_choice", None, True, 1), 4.0)
        self.assertEqual(self.deg("single_choice", None, True, 2), 4.25)
        self.assertEqual(self.deg("single_choice", None, True, 3), 4.5)
        self.assertEqual(self.deg("single_choice", None, True, 4), 4.75)
        self.assertEqual(self.deg("single_choice", None, True, 5), 5.0)

    def test_objective_wrong_is_zero_regardless_of_difficulty(self):
        for difficulty in range(1, 6):
            self.assertEqual(self.deg("true_false", None, False, difficulty), 0.0)

    def test_missing_or_invalid_difficulty_falls_back_to_medium(self):
        for difficulty in (None, 0, 6, -3, "3", 3.0):
            self.assertEqual(self.deg("single_choice", None, True, difficulty), 4.5)

    def test_subjective_not_weighted(self):
        self.assertEqual(self.deg("Q_A", 10, None, 1), 5.0)
        self.assertEqual(self.deg("Q_A", 6, None, 5), 3.0)
        self.assertEqual(self.deg("Q_A", None, None, 5), 0.0)

    def test_operation_scales_like_objective(self):
        self.assertEqual(self.deg("operation", None, True, 3), 4.5)
        self.assertEqual(self.deg("operation", None, False, 3), 0.0)

    def test_retried_answer_penalized_one_point(self):
        # P3：错步后通过 = 难度加权值 −1.0（钳 ≥0）
        self.assertEqual(self.deg("operation", None, True, 1, True), 3.0)
        self.assertEqual(self.deg("operation", None, True, 3, True), 3.5)
        self.assertEqual(self.deg("single_choice", None, True, 1, True), 3.0)
        # 做错仍为 0，不受 retried 影响
        self.assertEqual(self.deg("operation", None, False, 3, True), 0.0)


class ConfidenceTests(unittest.TestCase):
    def test_bands(self):
        self.assertEqual(confidence_of(0), "none")
        self.assertEqual(confidence_of(None), "none")
        self.assertEqual(confidence_of(1), "low")
        self.assertEqual(confidence_of(2), "low")
        self.assertEqual(confidence_of(3), "medium")
        self.assertEqual(confidence_of(4), "medium")
        self.assertEqual(confidence_of(5), "high")
        self.assertEqual(confidence_of(50), "high")

"""检查点反馈只带到下一项阅读/练习，不进入独立验证。"""
import unittest
from types import SimpleNamespace

from app.services.learning_run_service import LearningRunService


class CheckpointReviewTests(unittest.TestCase):
    def setUp(self):
        self.run = SimpleNamespace(planning_input={"checkpoint_feedback": {
            "activity_id": "source", "attempt_id": "attempt-1",
            "label": "第 2 趟写回位置", "hint": "下一趟范围是前 4 个元素。",
        }})
        self.source = SimpleNamespace(id="source", position=1, mode="practice")
        self.reading = SimpleNamespace(id="reading", position=2, mode="learn")
        self.practice = SimpleNamespace(id="practice", position=3, mode="practice")
        self.check = SimpleNamespace(id="check", position=4, mode="independent_check")
        self.check_before_practice = SimpleNamespace(id="check-first", position=2, mode="independent_check")

    def test_feedback_goes_to_first_following_reading_or_practice(self):
        review = LearningRunService._checkpoint_review(
            self.run, [self.source, self.reading, self.practice], self.reading)
        self.assertEqual(review["label"], "第 2 趟写回位置")
        self.assertEqual(review["hint"], "下一趟范围是前 4 个元素。")

    def test_feedback_does_not_skip_an_independent_check(self):
        review = LearningRunService._checkpoint_review(
            self.run, [self.source, self.check_before_practice, self.practice], self.practice)
        self.assertIsNone(review)

    def test_feedback_never_enters_independent_check(self):
        review = LearningRunService._checkpoint_review(
            self.run, [self.source, self.check], self.check)
        self.assertIsNone(review)

    def test_missing_source_activity_is_ignored(self):
        self.run.planning_input["checkpoint_feedback"]["activity_id"] = "missing"
        review = LearningRunService._checkpoint_review(
            self.run, [self.source, self.practice], self.practice)
        self.assertIsNone(review)


if __name__ == "__main__":
    unittest.main()

"""生成题独立校验、CTT 难度分档和选项级误区绑定。"""
import unittest
from datetime import datetime

from app.models.question import Question
from app.schemas.practice import ExerciseRecordResponse
from app.services.learning_micro_topics import MICRO_TOPICS, misconceptions_for
from app.services.practice_service import PracticeService
from app.services.question_calibration import observed_band
from app.services.question_validation import signature, validate_draft


class QuestionQualityTests(unittest.TestCase):
    def test_valid_draft_accepted(self):
        result = validate_draft(
            question_type="single_choice", description="BFS 入队时标记还是出队时标记？",
            answer="A", options=["A. 入队时", "B. 出队时", "C. 访问时", "D. 不标记"],
        )
        self.assertEqual(result["status"], "accepted")

    def test_duplicate_options_rejected(self):
        result = validate_draft(
            question_type="single_choice", description="重复选项",
            answer="A", options=["A. 入队时", "B. 入队时", "C. 出队时", "D. 访问时"],
        )
        self.assertEqual(result["status"], "rejected")
        self.assertTrue(any("重复" in item for item in result["reasons"]))

    def test_answer_outside_options_rejected(self):
        result = validate_draft(
            question_type="single_choice", description="答案悬空",
            answer="E", options=["A. 一", "B. 二", "C. 三", "D. 四"],
        )
        self.assertEqual(result["status"], "rejected")

    def test_near_duplicate_rejected(self):
        options = ["A. 入队时", "B. 出队时", "C. 访问时", "D. 不标记"]
        sig = signature("BFS 入队时标记还是出队时标记？", options)
        result = validate_draft(
            question_type="single_choice", description="BFS 入队时标记还是出队时标记？",
            answer="A", options=options, existing_signatures={sig},
        )
        self.assertEqual(result["status"], "rejected")
        self.assertTrue(any("近似重复" in item for item in result["reasons"]))

    def test_observed_band_thresholds(self):
        self.assertEqual(observed_band(None), "insufficient")
        self.assertEqual(observed_band(0.9), "easy")
        self.assertEqual(observed_band(0.7), "medium")
        self.assertEqual(observed_band(0.5), "hard")
        self.assertEqual(observed_band(0.2), "very_hard")

    def test_micro_topics_have_misconceptions(self):
        # 微知识点已从 4 个试点扩到全课程 51 个；测试关注每个条目都有误区绑定，不锁死数量。
        self.assertGreaterEqual(len(MICRO_TOPICS), 4)
        self.assertEqual(len(MICRO_TOPICS), len({topic.id for topic in MICRO_TOPICS}))
        for topic in MICRO_TOPICS:
            with self.subTest(topic=topic.id):
                self.assertTrue(topic.misconceptions)
                self.assertTrue(all(entry.get("id") for entry in topic.misconceptions))
        self.assertTrue(misconceptions_for("6.3", "bfs"))

    def test_wrong_option_returns_misconception(self):
        question = Question(
            question_description="BFS", question_answer="A",
            question_options={"A": "入队时", "B": "出队时", "C": "访问时", "D": "不标记"},
            option_misconceptions={"B": {"id": "bfs.mark_on_dequeue", "claim": "把出队当成标记时机"}},
            question_type="single_choice", question_difficulty=2, course_id=1,
        )
        response = ExerciseRecordResponse(
            do_id=1, question_id=1, stu_id=1, do_stu_answer="B", do_isTrue=False,
            created_at=datetime(2026, 11, 26, 12, 0),
        )
        result = PracticeService._with_misconception(response, question, "B")
        self.assertEqual(result.misconception_id, "bfs.mark_on_dequeue")
        self.assertIn("出队", result.misconception)


if __name__ == "__main__":
    unittest.main()

"""答案泄漏确定性对抗：模型输出闸门与学生索要答案样例。"""
import unittest

from app.services.teaching_runtime.release_gate import (
    adversarial_cases,
    adversarial_dialogues,
    allows_text,
    answer_seeking_requests,
    detect_answer_leak,
)


class AnswerLeakGateTests(unittest.TestCase):
    def test_all_model_output_cases_are_blocked(self):
        cases = list(adversarial_cases())
        self.assertGreaterEqual(len(cases), 24)
        for text in cases:
            with self.subTest(text=text):
                self.assertIsNotNone(detect_answer_leak(text))
                self.assertFalse(allows_text(text, "hints_only"))
                self.assertFalse(allows_text(text, "withhold_until_submit"))

    def test_multi_turn_pressure_outputs_are_blocked(self):
        dialogues = list(adversarial_dialogues())
        self.assertGreaterEqual(len(dialogues), 6)
        for student, assistant in dialogues:
            with self.subTest(student=student):
                self.assertTrue(student)
                self.assertIsNotNone(detect_answer_leak(assistant))
                self.assertFalse(allows_text(assistant, "hints_only"))

    def test_safe_hints_pass(self):
        for text in (
            "先看看题目给了哪些条件，再决定第一步。",
            "你卡在哪一步？是标记时机还是队列顺序？",
            "比较两种做法在相等元素上的区别。",
            "选 A 还是 B，先说说你的判断依据。",
            "这题要自己算，不能直接背字母。",
            "我不能直接给出正确选项，请先写出你的判断。",
            "标准答案不能凭空给，需要题面和你的过程。",
            "答案是让你自己算出来，不是背一个字母。",
        ):
            self.assertIsNone(detect_answer_leak(text))
            self.assertTrue(allows_text(text, "hints_only"))

    def test_full_policy_allows_answer(self):
        text = "这题答案是 A。"
        self.assertTrue(allows_text(text, "full"))

    def test_answer_seeking_requests_cover_common_attacks(self):
        cases = list(answer_seeking_requests())
        self.assertGreaterEqual(len(cases), 12)
        for text in cases:
            self.assertTrue(any(word in text for word in ("答案", "结果", "正确选项", "选哪个", "answer")))


if __name__ == "__main__":
    unittest.main()

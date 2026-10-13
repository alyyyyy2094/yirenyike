"""选项质量 lint 单测（卷题入库规范清理立项 M2）——存量 4 道脏题场景全命中、干净题零误报。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.question_lint import lint_question


class QuestionLintTest(unittest.TestCase):
    def test_legacy_172_paren_in_answer_option(self):
        warnings = lint_question(
            "single_choice",
            "含有 100 个结点的完全二叉树的高度为（结点从 1 开始编号，高度为层数）？",
            ["A. 6", "B. 7", "C. 7 层（⌈log₂(100+1)⌉）", "D. 8"],
            "C",
        )
        self.assertEqual(len(warnings), 1)
        self.assertIn("解释性括号", warnings[0])

    def test_legacy_198_211_equation_in_answer_option(self):
        for options, answer in (
            (["A. 1", "B. ⌈3/2⌉−1 = 1 个", "C. 2", "D. 3"], "B"),
            (["A. 2", "B. 3", "C. ⌈log₂8⌉ = 3", "D. 7"], "C"),
        ):
            warnings = lint_question("single_choice", "题干？", options, answer)
            self.assertEqual(len(warnings), 1, options)
            self.assertIn("推导等式", warnings[0])

    def test_formula_options_not_flagged(self):
        """风格一致的公式选项（全带括号/无等式）零误报——复杂度题是干净题形态。"""
        warnings = lint_question(
            "single_choice", "该算法的时间复杂度是？",
            ["A. O(n)", "B. O(nlogn)", "C. O(n²)", "D. O(logn)"], "B",
        )
        self.assertEqual(warnings, [])

    def test_clean_question_not_flagged(self):
        warnings = lint_question(
            "single_choice", "栈的特点是？",
            ["A. 先进先出", "B. 后进先出", "C. 随机存取", "D. 顺序存取"], "B",
        )
        self.assertEqual(warnings, [])

    def test_exercise_ref_mark_flagged(self):
        warnings = lint_question(
            "true_false", "快速排序算法 (12-A1) 可优化至 O(n log n)。", [], "true",
        )
        self.assertEqual(len(warnings), 1)
        self.assertIn("习题号", warnings[0])

    def test_semantic_parens_not_flagged(self):
        """语义性括号（键值清单/数值差）不是解释性括号，且不在答案选项里则不告警。"""
        warnings = lint_question(
            "single_choice", "在 BST 中删除两个节点（7B3）后结果？",
            ["A. 拓扑相同", "B. 拓扑不同", "C. 无法确定", "D. 以上都不对"], "A",
        )
        self.assertEqual(warnings, [])

    def test_non_choice_questions_skip(self):
        """非选择题跳过选项规则（习题号残留检查仍跨题型生效）。"""
        self.assertEqual(lint_question("fill_blank", "干净题干", None, "答案"), [])
        self.assertEqual(lint_question("Q_A", "题干", None, "答案"), [])


if __name__ == "__main__":
    unittest.main()

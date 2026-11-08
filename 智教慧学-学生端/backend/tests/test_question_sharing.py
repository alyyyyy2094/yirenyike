"""题库共享决策：审核清单、内容哈希与拒绝条件。"""
import unittest
from types import SimpleNamespace

from app.services.question_sharing import (
    REVIEWED_SHARED_IDS,
    REVIEWED_SHARED_QUESTIONS,
    decision_report,
    question_content_hash,
    share_decision,
)

ROW53 = dict(
    question_id=53,
    question_description="下列关于算法的说法中，错误的是（　）。",
    question_options=[
        "A. 算法必须满足有穷性",
        "B. 算法的时间复杂度与所用编译器直接相关",
        "C. 算法的每一步必须有确切的含义",
        "D. 算法可以有零个或多个输入",
    ],
    question_answer="B",
    question_type="single_choice",
    kg_node_name="算法",
    owner_id=None,
    is_public=False,
    question_difficulty=2,
    question_explanation="",
)


def _row(**changes):
    values = dict(ROW53)
    values.update(changes)
    return SimpleNamespace(**values)


class QuestionSharingTests(unittest.TestCase):
    def test_allowlist_has_ten_reviewed_questions(self):
        self.assertEqual(len(REVIEWED_SHARED_IDS), 10)
        self.assertEqual(len(REVIEWED_SHARED_QUESTIONS), 10)

    def test_eligible_row(self):
        self.assertEqual(share_decision(_row()), (True, "eligible"))

    def test_already_public_is_idempotent(self):
        self.assertEqual(share_decision(_row(is_public=True)), (True, "already_public"))

    def test_not_in_allowlist(self):
        self.assertEqual(share_decision(_row(question_id=999))[0], False)
        self.assertEqual(share_decision(_row(question_id=999))[1], "not_in_allowlist")

    def test_content_change_is_rejected(self):
        self.assertEqual(
            share_decision(_row(question_description=ROW53["question_description"] + "（改）"))[1],
            "content_changed",
        )

    def test_wrong_type_is_rejected(self):
        self.assertEqual(share_decision(_row(question_type="true_false"))[1], "not_single_choice")

    def test_outside_47_sections_is_rejected(self):
        self.assertEqual(share_decision(_row(kg_node_name="A* 算法"))[1], "outside_47_sections")

    def test_private_owner_is_rejected(self):
        self.assertEqual(share_decision(_row(owner_id=67))[1], "not_shared_owner")

    def test_hash_ignores_whitespace(self):
        self.assertEqual(
            question_content_hash(ROW53["question_description"], ROW53["question_options"], ROW53["question_answer"]),
            question_content_hash(" " + ROW53["question_description"].replace(" ", ""), ROW53["question_options"], " B "),
        )

    def test_decision_report_keeps_reason(self):
        report = decision_report([_row(), _row(question_id=999)])
        self.assertEqual(report[0]["reason"], "eligible")
        self.assertEqual(report[1]["reason"], "not_in_allowlist")


if __name__ == "__main__":
    unittest.main()

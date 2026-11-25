"""两项证据形式与首次偏差的纯函数回归。"""
import unittest

from app.services.learning_two_evidence import (
    GENERIC_FORMS,
    form_for_instance,
    forms_for,
    review_after_miss,
)


class TwoEvidenceTests(unittest.TestCase):
    def test_generic_form_is_stable_for_same_signature(self):
        forms = forms_for("section.8.2", "shell_sort")
        self.assertEqual(forms, list(GENERIC_FORMS))
        first = form_for_instance(forms, "same-signature", 0)
        second = form_for_instance(forms, "same-signature", 1)
        self.assertEqual(first, second)

    def test_quick_and_bfs_keep_their_own_forms(self):
        self.assertEqual([form for form, _ in forms_for("section.8.3", "quick_partition")],
                         ["partition", "bounds"])
        self.assertEqual([form for form, _ in forms_for("section.6.3", "bfs")],
                         ["queue_state", "visit_order"])

    def test_single_choice_review_maps_option_text(self):
        content = {
            "verification_evidence": {"form": "primary", "label": "完整推演", "slot": 0},
            "question_options": {"A": "甲", "B": "乙"},
            "question_answer": "A",
        }
        result = review_after_miss(content, "B")
        self.assertEqual(result["missing"], "完整推演")
        self.assertEqual((result["chosen"], result["expected"]), ("乙", "甲"))
        self.assertIsNone(result["practice"])

    def test_fill_blank_review_reports_first_mismatch(self):
        content = {
            "verification_evidence": {"form": "transfer", "label": "变式迁移", "slot": 1},
            "answer_fields": ["停位", "写回值"],
            "question_answer": "2,7",
        }
        result = review_after_miss(content, "2,8")
        self.assertEqual(result["missing"], "写回值")
        self.assertEqual((result["chosen"], result["expected"]), ("8", "7"))


if __name__ == "__main__":
    unittest.main()

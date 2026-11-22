"""A603 审核题库：题量、结构签名、题型与未见资源入口。"""
import unittest

from app.services.learning_reviewed_questions import (
    by_method,
    by_section,
    catalog,
    summary,
    validate,
)
from app.services.learning_tool_service import ExerciseInput, find_exercise


class ReviewedQuestionCatalogTests(unittest.TestCase):
    def test_catalog_covers_all_sections_and_methods(self):
        self.assertEqual(validate(), [])
        report = summary()
        self.assertEqual(report["sections"], 47)
        self.assertEqual(report["sections_with_catalog"], 47)
        self.assertGreaterEqual(report["min_per_section"], 3)
        self.assertEqual(report["underfilled_sections"], [])
        self.assertEqual(report["teacher_review"], "owner_confirmed")
        self.assertEqual(len(by_method()), 26)

    def test_5_7_and_underfilled_sections_have_questions(self):
        rows = by_section()["5.7"]
        self.assertGreaterEqual(len(rows), 3)
        self.assertTrue(all(row.question_id.startswith("p6.5.7.") for row in rows))
        for code in ("1.5", "2.1", "6.3", "8.7"):
            self.assertGreaterEqual(len(by_section()[code]), 3)

    def test_structure_signatures_are_unique(self):
        signatures = [row.structure_signature for row in catalog()]
        self.assertEqual(len(signatures), len(set(signatures)))

    def test_find_exercise_returns_reviewed_questions(self):
        result = find_exercise(ExerciseInput(section_code="5.7"))
        reviewed = [item for item in result["exercises"] if item["publisher"] == "一人一课 P6 审核题库"]
        self.assertGreaterEqual(len(reviewed), 3)
        self.assertTrue(all(item["review_status"] == "machine_checked" for item in reviewed))
        self.assertTrue(all(item["teacher_review"] == "owner_confirmed" for item in reviewed))


if __name__ == "__main__":
    unittest.main()

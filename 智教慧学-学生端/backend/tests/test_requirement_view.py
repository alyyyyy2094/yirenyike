"""A601 课程需求与先修视图自检。"""
import copy
import json
import unittest

from tools.runbook.check_requirement_view import DEFAULT_COVERAGE, DEFAULT_VIEW, validate


class RequirementViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = json.loads(DEFAULT_VIEW.read_text(encoding="utf-8"))
        cls.coverage = json.loads(DEFAULT_COVERAGE.read_text(encoding="utf-8"))

    def test_checked_in_view_is_consistent(self):
        self.assertEqual(validate(self.view, self.coverage), [])
        self.assertEqual(len(self.view["sections"]), 47)
        self.assertEqual(len(self.view["methods"]), 47)
        self.assertEqual(self.view["scope"]["methods"], 45)
        self.assertEqual(self.view["scope"]["focus_items"], 2)

    def test_known_risks_are_recorded(self):
        risks = "\n".join(self.view["risks"])
        self.assertIn("3.5", risks)
        self.assertIn("5.7", risks)
        self.assertIn("47 小节均有至少 3 道可见题", risks)
        section = next(item for item in self.view["sections"] if item["section_code"] == "5.7")
        self.assertEqual(section["dimensions"]["practice"], "partial")

    def test_invalid_prerequisite_is_rejected(self):
        view = copy.deepcopy(self.view)
        view["sections"][0]["prerequisites"] = ["9.9"]
        self.assertTrue(any("先修不存在" in error for error in validate(view, self.coverage)))

    def test_teacher_signoff_cannot_be_claimed(self):
        view = copy.deepcopy(self.view)
        view["sections"][0]["review_status"] = "ready"
        self.assertTrue(any("manual_review" in error for error in validate(view, self.coverage)))

    def test_reading_only_verify_must_be_not_applicable(self):
        view = copy.deepcopy(self.view)
        row = next(item for item in view["methods"] if item["method"] == "dfs")
        row["verification"]["status"] = "ready"
        self.assertTrue(any("not_applicable" in error for error in validate(view, self.coverage)))


if __name__ == "__main__":
    unittest.main()

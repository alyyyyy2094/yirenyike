"""Q1 高频专题资源只读盘点回归。"""
import unittest

from tools.audits.audit_topic_resources import HIGH_FREQUENCY_SECTIONS, build_report, to_markdown


class TopicResourceAuditTests(unittest.TestCase):
    def test_all_selected_sections_are_registered(self):
        report = build_report()
        self.assertEqual(report["summary"]["sections"], len(HIGH_FREQUENCY_SECTIONS))
        self.assertEqual(report["summary"]["missing_sections"], [])
        self.assertTrue(all(row.get("section_title") for row in report["sections"]))

    def test_high_frequency_sections_have_teaching_inventory(self):
        report = build_report()
        self.assertGreaterEqual(report["summary"]["teaching_ready"], 17)
        self.assertLessEqual(report["summary"]["teaching_partial"], 5)
        self.assertEqual(report["summary"]["review_ready"], 0)

    def test_selection_sort_is_teaching_ready(self):
        report = build_report()
        row = next(item for item in report["sections"] if item["section_code"] == "8.4")
        self.assertTrue(row["teaching_ready"])
        self.assertNotIn("演示步骤=partial", row["gaps"])
        self.assertEqual(row["statuses"]["demo"], "ready")

    def test_markdown_keeps_boundary(self):
        text = to_markdown(build_report())
        self.assertIn("不代表教师审校、真人试学、真机/弱网或学习效果", text)
        self.assertIn("8.4", text)

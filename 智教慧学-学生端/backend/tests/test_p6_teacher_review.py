"""P6 教师审校抽样与账本工具：只汇总，不冒充签核。"""
import csv
import tempfile
import unittest
from pathlib import Path

from app.services.learning_reviewed_questions import catalog
from tools.runbook.export_p6_review_packet import build_rows as build_review_rows
from tools.runbook.export_p6_review_sample import SAMPLE_SECTIONS, build_rows
from tools.runbook.record_p6_teacher_review import build_ledger, load_csv


class P6TeacherReviewTests(unittest.TestCase):
    def setUp(self):
        self.ids = [row.question_id for row in list(catalog())[:2]]

    def _csv(self, rows: list[dict]) -> Path:
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig", newline="")
        with handle:
            writer = csv.DictWriter(handle, fieldnames=["question_id", "decision", "reviewer", "reviewed_at", "notes"])
            writer.writeheader()
            writer.writerows(rows)
        return Path(handle.name)

    def test_sample_packet_covers_eight_sections_and_24_questions(self):
        rows = build_rows()
        self.assertEqual(len(rows), 24)
        self.assertEqual({row["section_code"] for row in rows}, set(SAMPLE_SECTIONS))
        self.assertTrue(all(row["decision"] == "" for row in rows))

    def test_review_packet_reads_prerequisites_from_requirement_view(self):
        rows = build_review_rows()
        self.assertEqual(len(rows), 47)
        self.assertTrue(any(row["prerequisites"] for row in rows))
        self.assertIn("2.1", next(row for row in rows if row["section_code"] == "3.3")["prerequisites"])

    def test_valid_csv_builds_ledger_without_signing_code(self):
        path = self._csv([{
            "question_id": self.ids[0], "decision": "pass",
            "reviewer": "教师甲", "reviewed_at": "2026-11-22", "notes": "",
        }])
        entries = load_csv(path)
        ledger = build_ledger(entries)
        self.assertEqual(ledger["summary"]["reviewed"], 1)
        self.assertEqual(ledger["summary"]["pass"], 1)
        self.assertEqual(ledger["summary"]["pending"], 239)
        self.assertNotIn("teacher_review", ledger)

    def test_invalid_decision_and_missing_notes_are_rejected(self):
        bad = self._csv([{
            "question_id": self.ids[0], "decision": "maybe",
            "reviewer": "教师甲", "reviewed_at": "2026-11-22", "notes": "",
        }])
        with self.assertRaises(ValueError):
            load_csv(bad)
        revise = self._csv([{
            "question_id": self.ids[0], "decision": "revise",
            "reviewer": "教师甲", "reviewed_at": "2026-11-22", "notes": "",
        }])
        with self.assertRaises(ValueError):
            load_csv(revise)

    def test_unknown_question_is_rejected(self):
        path = self._csv([{
            "question_id": "p6.not.exist", "decision": "pass",
            "reviewer": "教师甲", "reviewed_at": "2026-11-22", "notes": "",
        }])
        with self.assertRaises(ValueError):
            load_csv(path)


if __name__ == "__main__":
    unittest.main()

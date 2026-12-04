"""课程覆盖清单自检（P6/A606）。"""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from tools.runbook.check_curriculum_coverage import DEFAULT_COVERAGE, DEFAULT_LIVE, check_generated, load, validate


class CurriculumCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(DEFAULT_COVERAGE)

    def test_checked_in_coverage_matches_code_and_evidence(self):
        self.assertEqual(validate(self.data), [])
        self.assertEqual(check_generated(self.data, DEFAULT_LIVE), [])

    def test_heap_sort_is_ready_method_and_gap_closed(self):
        section = next(item for item in self.data["items"] if item["section_code"] == "8.4")
        heap = next(item for item in section["method_items"] if item["method"] == "heap_sort")
        self.assertEqual((heap["rule_id"], heap["verify_status"]),
                         ("section.8.4.heap_sort.v1", "ready"))
        self.assertFalse(any(gap["section_code"] == "8.4" and gap["title"] == "堆排序"
                             for gap in self.data["gaps"]))

    def test_dangling_evidence_is_rejected(self):
        data = copy.deepcopy(self.data)
        data["items"][0]["evidence_refs"].append("backend/tests/does_not_exist.py")
        self.assertTrue(any("证据路径不存在" in error for error in validate(data)))

    def test_ready_method_without_rule_is_rejected(self):
        data = copy.deepcopy(self.data)
        section = next(item for item in data["items"] if item["section_code"] == "8.4")
        heap = next(item for item in section["method_items"] if item["method"] == "heap_sort")
        heap["rule_id"] = None
        self.assertTrue(any("标 ready 但没有 rule_id" in error for error in validate(data)))

    def test_stale_gap_for_covered_method_is_rejected(self):
        data = copy.deepcopy(self.data)
        section = next(item for item in data["items"] if item["section_code"] == "8.4")
        section["gaps"] = [{
            "section_code": "8.4", "title": "堆排序", "kind": "method_gap",
            "source": "测试", "reason": "已补齐但仍留在缺口表", "status": "missing",
        }]
        self.assertTrue(any("不能继续留在缺口表" in error for error in validate(data)))

    def test_generated_drift_is_rejected(self):
        data = copy.deepcopy(self.data)
        data["denominator"]["gaps"] += 1
        self.assertTrue(check_generated(data, DEFAULT_LIVE))

    def test_live_snapshot_hash_is_line_ending_stable(self):
        from tools.runbook.export_curriculum_coverage import _load_live_snapshot

        payload = json.dumps({
            "sections": [],
            "snapshot_version": "test",
            "generated_at": "2026-12-04T00:00:00+08:00",
            "database": {},
            "counts": {},
        }, ensure_ascii=False, indent=2).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            lf = Path(tmp) / "lf.json"
            crlf = Path(tmp) / "crlf.json"
            lf.write_bytes(payload)
            crlf.write_bytes(payload.replace(b"\n", b"\r\n"))
            _, lf_meta = _load_live_snapshot(str(lf))
            _, crlf_meta = _load_live_snapshot(str(crlf))
        self.assertEqual(lf_meta["sha256_16"], crlf_meta["sha256_16"])

    def test_underfilled_reviewed_questions_are_rejected(self):
        data = copy.deepcopy(self.data)
        data["items"][0]["reviewed_questions"]["count"] = 2
        data["items"][0]["practice"]["reviewed_question_count"] = 2
        self.assertTrue(any("审核题库少于 3 题" in error for error in validate(data)))

    def test_teacher_review_cannot_be_claimed(self):
        data = copy.deepcopy(self.data)
        data["items"][0]["reviewed_questions"]["teacher_review"] = "signed"
        self.assertTrue(any("教师审校状态不合法" in error for error in validate(data)))

    def test_e2e_failure_is_rejected(self):
        data = copy.deepcopy(self.data)
        data["summary"]["p6_e2e"]["failures"] = 1
        self.assertTrue(any("p6_e2e 仍有失败项" in error for error in validate(data)))


if __name__ == "__main__":
    unittest.main()

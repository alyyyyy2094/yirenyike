"""证据确认与就绪状态的离线边界回归。"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))
from check_learning_goal_evidence import check_quote, gate, load_sections, read_json, study_cases


class GoalEvidenceToolTests(unittest.TestCase):
    def test_quote_requires_this_goals_passage_and_section(self):
        passage = dict(id="6.6:p01", section="6.6", excerpt="时间余量为零的活动属于关键活动。")
        input_case = {"passages": [passage]}
        valid = dict(section="6.6", passage=passage["id"], quote=passage["excerpt"])
        self.assertEqual(check_quote(valid, input_case), passage)
        for invalid in (dict(valid, section="6.5"), dict(valid, passage="6.6:p02"),
                        dict(valid, quote="时间余量为一的活动属于关键活动。"), dict(valid, quote="活动")):
            with self.subTest(invalid=invalid):
                self.assertIsNone(check_quote(invalid, input_case))

    def test_quote_alone_and_verifier_alone_cannot_confirm(self):
        candidate = {"status": "confirm", "section": "6.6", "action": "calculate"}
        self.assertEqual(gate(candidate, True, None)["status"], "needs_evidence")
        self.assertEqual(gate(candidate, True, "insufficient")["status"], "needs_evidence")
        self.assertEqual(gate(candidate, False, "supported")["status"], "needs_evidence")
        self.assertEqual(gate(candidate, True, "supported"), candidate)

    def test_reviewed_practice_and_reading_do_not_make_verification_ready(self):
        rows = {r["id"]: r["readiness"] for r in study_cases(
            read_json("learning_goal_semantics_cases.json"), load_sections()
        )}
        self.assertTrue(rows["G12"]["can_study"])
        self.assertTrue(rows["G12"]["can_practice_target"])
        self.assertFalse(rows["G12"]["can_verify"])
        self.assertTrue(rows["G13"]["can_study"])
        self.assertFalse(rows["G13"]["can_practice_target"])
        self.assertFalse(rows["G13"]["can_verify"])

    def test_verification_requires_fresh_variants_and_correct_station(self):
        rows = {r["id"]: r["readiness"] for r in study_cases(
            read_json("learning_goal_semantics_cases.json"), load_sections()
        )}
        self.assertTrue(rows["S-ready"]["can_verify"])
        self.assertFalse(rows["S-seen"]["can_verify"])
        self.assertEqual(rows["S-prereq"]["station"], "queue.fifo")
        self.assertFalse(rows["S-prereq"]["can_practice_target"])
        self.assertFalse(rows["S-prereq"]["can_verify"])
        for key in ("S-unconfirmed", "S-stale"):
            self.assertFalse(rows[key]["can_study"])
            self.assertFalse(rows[key]["can_verify"])

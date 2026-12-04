"""第二轮评测工具的无网络守卫回归。"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))
from check_learning_goal_semantics import (  # noqa: E402
    audit_resources, load_sections, model_packet, parse_batch, read_json,
)


class GoalSemanticsToolTests(unittest.TestCase):
    def test_wrong_catalog_or_action_and_reject_with_identity_are_discarded(self):
        sections = load_sections()
        rows = [
            dict(id="one", status="confirm", section="9.9", action="trace", question=""),
            dict(id="two", status="confirm", section="7.3", action="write_anything", question=""),
            dict(id="three", status="reject", section="7.3", action=None, question=""),
            dict(id="four", status="clarify", section=None, action=None, question="你想练哪种查找？"),
        ]
        result, error = parse_batch(json.dumps({"results": rows}), [r["id"] for r in rows], sections)
        self.assertIsNone(error)
        self.assertEqual(result, {"four": rows[-1]})

    def test_batch_cannot_replace_or_drop_requested_case(self):
        row = dict(id="one", status="confirm", section="7.3", action="trace", question="")
        for rows in ([row], [row, row], [row, dict(row, id="unrequested")]):
            with self.subTest(rows=rows):
                valid, error = parse_batch(json.dumps({"results": rows}), ["one", "two"], load_sections())
                self.assertFalse(valid)
                self.assertIsNotNone(error)

    def test_request_has_full_catalog_but_does_not_send_labels_or_questions(self):
        fixture = read_json("learning_goal_semantics_cases.json")
        packet = model_packet(fixture["goals"][:8], load_sections())
        self.assertGreater(len(packet["sections"]), 40)
        self.assertTrue(all(set(goal) == {"id", "text"} for goal in packet["goals"]))
        self.assertTrue(all(set(section) == {"id", "title", "excerpt"} for section in packet["sections"]))

    def test_same_topic_question_and_unapproved_seed_cannot_supply_validation(self):
        fixture = read_json("learning_goal_semantics_cases.json")
        report = audit_resources(fixture["goals"], fixture["resource_audit"], load_sections())
        cases = {case["id"]: case for case in report}
        self.assertEqual(cases["G01"]["approved_match_count"], 1)  # 同树的中序遍历不是查找证据。
        self.assertEqual(cases["G04"]["approved_match_count"], 0)  # 种子题不能冒充审核。
        self.assertEqual(cases["G12"]["approved_match_count"], 2)
        self.assertEqual(cases["G12"]["plan"]["status"], "needs_resources")

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_binding import decide, proof_for, review_packets


class GoalBindingToolTests(unittest.TestCase):
    def setUp(self):
        self.passage = {"id": "2.4:p03", "section": "2.4", "excerpt": "**先连接新结点**，再更新原链的指针。"}
        self.item = {"id": "J01", "text": "手推插入", "passages": [self.passage]}
        self.row = {"id": "J01", "status": "confirm", "section": "2.4", "action": "trace",
                    "passage": "2.4:p03", "question": ""}

    def test_binding_uses_only_this_goals_candidate_with_matching_section(self):
        self.assertEqual(proof_for(self.row, self.item, "binding"), self.passage)
        other_goal = dict(self.item, passages=[])
        self.assertIsNone(proof_for(self.row, other_goal, "binding"))
        self.assertIsNone(proof_for(dict(self.row, section="2.3"), self.item, "binding"))

    def test_binding_preserves_source_when_model_would_drop_formatting(self):
        copied = dict(self.row, quote="先连接新结点，再更新原链的指针。")
        self.assertIsNone(proof_for(copied, self.item, "quote"))
        self.assertEqual(proof_for(self.row, self.item, "binding")["excerpt"], self.passage["excerpt"])

    def test_review_checks_action_and_method_independently_and_retains_goal(self):
        for verdict, gap in (
            ({"action_matches": False, "method_supported": True}, "action"),
            ({"action_matches": True, "method_supported": False}, "method"),
            (None, "verification"),
        ):
            result = decide(self.row, self.passage, verdict, "binding", self.item["text"], True)
            self.assertEqual((result["status"], result["goal"], result["gap"]),
                             ("needs_evidence", "手推插入", gap))
        self.assertEqual(decide(self.row, self.passage, {"action_matches": True, "method_supported": True},
                                "binding", self.item["text"], True)["source"], self.passage)

    def test_equal_claims_are_reviewed_once_without_arm_or_gold(self):
        rows = {"quote": {"J01": dict(self.row, quote=self.passage["excerpt"])}, "binding": {"J01": self.row}}
        _, packet, lookup = next(review_packets(rows, {"J01": dict(self.item, gold="不外发")}, []))
        self.assertEqual(len(lookup), 1)
        self.assertEqual(packet["claims"], [
            {"id": "R01", "goal": "手推插入", "action": "trace", "source": self.passage}])


if __name__ == "__main__":
    unittest.main()

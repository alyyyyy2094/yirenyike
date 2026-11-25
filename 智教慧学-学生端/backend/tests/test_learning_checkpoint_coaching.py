"""错题回执只能说明实际提交的检查值。"""
import unittest

from app.services.learning_checkpoint_coaching import (
    adapt_quick_partition_practice, checkpoint_issue, checkpoint_method, checkpoint_preview,
)
from app.services.learning_external_exercises import adapt_hash_exercise


class CheckpointCoachingTests(unittest.TestCase):
    def test_quick_partition_locates_the_first_mismatch_from_actual_checkpoints(self):
        content = {"source": {
            "kind": "verified_variant", "rule_id": "section.8.3.quick_partition.v1", "rule_version": "v1",
            "instance": {"values": [5, 3, 8, 4, 2], "result": [2, 3, 4, 5, 8]},
        }}
        self.assertIsNone(checkpoint_method(content))
        adapt_quick_partition_practice(content)
        self.assertEqual(content["question_answer"], "4,2,3")
        for answer, position, expected, skill in (
            ("3,9,0", 1, 4, "high_stop"), ("4,9,0", 2, 2, "left_fill"), ("4,2,0", 3, 3, "pivot_index"),
        ):
            with self.subTest(skill=skill):
                issue = checkpoint_issue(content, answer)
                self.assertEqual((issue.position, issue.expected, issue.skill), (position, expected, skill))
                preview, _, correct = checkpoint_preview("quick_partition", issue, "stable")
                self.assertIn(issue.label, preview["question"])
                self.assertIn(correct, {option["value"] for option in preview["options"]})
        self.assertIsNone(checkpoint_issue(content, "4,2,3"))
        content["quick_partition_practice"]["values"] = [5, 3, 9, 4, 2]
        self.assertIsNone(checkpoint_issue(content, "3,9,0"))

    def test_quick_partition_can_restore_pivot_without_a_fill(self):
        content = {"source": {"instance": {"values": [2, 4, 7], "result": [2, 4, 7]}}}
        adapt_quick_partition_practice(content)
        self.assertEqual(content["question_answer"], "0,2,0")

    def test_hash_wrap_is_observed_at_the_first_wrong_insertion(self):
        instance = {"size": 7, "keys": [6, 13, 27], "ask": "index", "target": 13}
        content = {"source": {"kind": "verified_variant", "rule_id": "section.7.4.v1",
                              "rule_version": "v1", "instance": instance}}
        adapt_hash_exercise(content)
        issue = checkpoint_issue(content, "6,7,2")
        self.assertEqual((issue.position, issue.expected, issue.skill), (2, 0, "wrap"))
        self.assertIn("关键字 13", issue.observation)
        self.assertIn("越过表尾", issue.hint)
        self.assertIsNone(checkpoint_issue(content, "6,0,1"))
        content["question_answer"] = "6,1,0"
        self.assertIsNone(checkpoint_issue(content, "6,7,2"))

    def test_legacy_final_hash_choice_cannot_claim_a_wrong_step(self):
        content = {
            "question_answer": "A", "question_options": {"A": "0", "B": "6"},
            "source": {"kind": "verified_variant", "rule_id": "section.7.4.v1", "rule_version": "v1",
                       "instance": {"size": 7, "keys": [6, 13], "ask": "index", "target": 13}},
        }
        issue = checkpoint_issue(content, "B")
        self.assertIsNone(issue.position)
        self.assertIsNone(issue.expected)
        self.assertIn("无法定位哪次插入", issue.observation)

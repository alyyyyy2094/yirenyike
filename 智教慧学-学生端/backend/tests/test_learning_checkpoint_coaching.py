"""错题回执只能说明实际提交的检查值。"""
import unittest

from app.services.learning_checkpoint_coaching import checkpoint_issue
from app.services.learning_external_exercises import adapt_hash_exercise


class CheckpointCoachingTests(unittest.TestCase):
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

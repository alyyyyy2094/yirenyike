"""微知识点试点：只登记有验证规则的细目标。"""
import unittest

from app.services.learning_micro_topic_drills import public_micro_topic_drills
from app.services.learning_micro_topics import MICRO_TOPICS, micro_topics_for, public_micro_topics


class MicroTopicTests(unittest.TestCase):
    def test_registry_is_small_and_named(self):
        self.assertGreaterEqual(len(MICRO_TOPICS), 4)
        self.assertEqual(len({item.id for item in MICRO_TOPICS}), len(MICRO_TOPICS))
        for item in MICRO_TOPICS:
            self.assertTrue(item.label)
            self.assertTrue(item.section_code)
            self.assertTrue(item.description)

    def test_can_verify_only_with_rule(self):
        for item in public_micro_topics():
            self.assertEqual(item["can_verify"], bool(item["verification_rule"]), item["id"])
            if item["can_verify"]:
                self.assertTrue(item["verification_rule"])

    def test_match_by_section_and_method(self):
        rows = micro_topics_for("6.3 图的遍历", "bfs")
        self.assertEqual([item.id for item in rows], ["bfs.discovery", "bfs.front", "bfs.order"])
        self.assertEqual([item.id for item in micro_topics_for("6.3 图的遍历", "dfs")], ["dfs.discovery"])

    def test_each_pilot_has_question_and_verification_path(self):
        drills = {item["id"]: item for item in public_micro_topic_drills()}
        for topic in public_micro_topics():
            drill = drills[topic["id"]]
            self.assertTrue(drill["can_verify"], topic["id"])
            self.assertTrue(drill["verification_rule"], topic["id"])
            self.assertTrue(drill["question_ids"], topic["id"])
            self.assertTrue(drill["misconception_ids"], topic["id"])


if __name__ == "__main__":
    unittest.main()

"""微知识点试点：只登记有验证规则的细目标。"""
import unittest

from app.services.learning_micro_topics import MICRO_TOPICS, micro_topics_for, public_micro_topics
from app.services.learning_verification_rules import method_rule_id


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
            expected = bool(method_rule_id(item["capability_id"], item["method"]))
            self.assertEqual(item["can_verify"], expected, item["id"])
            if item["can_verify"]:
                self.assertTrue(item["verification_rule"])

    def test_match_by_section_and_method(self):
        rows = micro_topics_for("6.3 图的遍历", "bfs")
        self.assertEqual([item.id for item in rows], ["bfs.discovery"])
        self.assertEqual(micro_topics_for("6.3 图的遍历", "dfs"), [])


if __name__ == "__main__":
    unittest.main()

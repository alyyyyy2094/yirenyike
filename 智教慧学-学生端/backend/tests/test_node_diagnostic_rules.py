"""节点级诊断规则目录：232 个知识点覆盖口径与查询。"""
import unittest

from app.services.learning_node_diagnostic_rules import (
    coverage,
    public_node_diagnostic_rules,
    rule_for_node,
    rules,
    validate,
)


class NodeDiagnosticRulesTests(unittest.TestCase):
    def test_coverage_is_232_with_217_suitable_and_15_excluded(self):
        cov = coverage()
        self.assertEqual(cov["total_knowledge_nodes"], 232)
        self.assertEqual(cov["suitable_nodes"], 217)
        self.assertEqual(cov["covered_nodes"], 217)
        self.assertEqual(len(cov["excluded_nodes"]), 15)
        self.assertEqual(len(rules()), 217)
        self.assertEqual(validate(), [])

    def test_rule_lookup_by_uid_and_unique_name(self):
        rule = rules()[0]
        self.assertEqual(rule_for_node(node_uid=rule.node_uid).id, rule.id)
        self.assertEqual(rule_for_node(node_name=rule.node_name).id, rule.id)
        self.assertIsNone(rule_for_node(node_uid="missing", node_name=rule.node_name))
        self.assertIsNone(rule_for_node(node_name="不存在的知识点"))
        fifo = rule_for_node(node_name="假溢出")
        self.assertIsNotNone(fifo)
        self.assertTrue(fifo.common_errors)
        self.assertEqual(len(fifo.candidates), len(fifo.common_errors))
        self.assertEqual(fifo.review_status, "unreviewed")
        self.assertTrue(fifo.evidence and fifo.evidence[0]["quote"])

    def test_every_rule_has_common_error_candidates_and_evidence(self):
        public = public_node_diagnostic_rules()
        self.assertEqual(len(public), 217)
        self.assertEqual(len({item["id"] for item in public}), 217)
        for rule in rules():
            self.assertTrue(rule.candidates, rule.id)
            self.assertTrue(all(item["claim"] for item in rule.candidates), rule.id)
            self.assertTrue(rule.evidence, rule.id)
            self.assertTrue(rule.section_code, rule.id)
            self.assertTrue(rule.topic_key, rule.id)
            self.assertEqual(rule.source, "fact_card.common_errors")


if __name__ == "__main__":
    unittest.main()

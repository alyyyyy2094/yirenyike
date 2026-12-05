"""知识点 UID 优先/名字回退的纯函数回归。"""
import unittest

import test_mastery_batch  # noqa: F401  复用测试环境占位配置

from app.services.kg_identity import (
    GraphIdentityIndex,
    identity_clause,
    plan_identity,
    same_identity,
)


class GraphIdentityIndexTests(unittest.TestCase):
    def test_rename_resolves_by_uid_to_current_name(self):
        index = GraphIdentityIndex([
            {"id": "c", "name": "第1章", "type": "Chapter"},
            {"id": "s", "name": "栈", "uid": "u-stack", "type": "KnowledgePoint"},
        ])
        node = index.resolve("旧栈", "u-stack")
        self.assertEqual(node["name"], "栈")
        self.assertEqual(plan_identity("旧栈", "u-stack", index).status, "renamed")
        self.assertEqual(plan_identity("旧栈", "u-stack", index).node_name, "栈")

    def test_rebuild_same_name_new_uid_is_not_reused(self):
        index = GraphIdentityIndex([
            {"id": "s", "name": "栈", "uid": "u-new", "type": "KnowledgePoint"},
        ])
        self.assertIsNone(index.resolve("栈", "u-old"))
        self.assertEqual(plan_identity("栈", "u-old", index).status, "stale_uid")

    def test_same_name_requires_uid_or_unique_name(self):
        index = GraphIdentityIndex([
            {"id": "s1", "name": "栈", "uid": "u-1", "type": "KnowledgePoint"},
            {"id": "s2", "name": "栈", "uid": "u-2", "type": "KnowledgePoint"},
        ])
        self.assertIsNone(index.resolve("栈", None))
        self.assertEqual(index.resolve("栈", "u-1")["uid"], "u-1")
        self.assertEqual(plan_identity("栈", None, index).status, "ambiguous_name")

    def test_old_empty_uid_falls_back_to_name_and_is_fillable(self):
        index = GraphIdentityIndex([
            {"id": "s", "name": "栈", "uid": "u-stack", "type": "KnowledgePoint"},
        ])
        self.assertEqual(index.resolve("栈", None)["name"], "栈")
        decision = plan_identity("栈", None, index)
        self.assertEqual((decision.status, decision.proposed_uid), ("fillable", "u-stack"))

    def test_graph_node_without_uid_keeps_old_rows_readable(self):
        index = GraphIdentityIndex([
            {"id": "s", "name": "栈", "type": "KnowledgePoint"},
        ])
        self.assertEqual(index.resolve("栈", "u-old")["name"], "栈")
        self.assertEqual(plan_identity("栈", "u-old", index).status, "graph_uid_missing")
        self.assertEqual(plan_identity("栈", None, index).status, "node_without_uid")

    def test_identity_clause_uses_uid_first_and_null_name_fallback(self):
        from app.models.question import Question

        clause = str(identity_clause(Question, "栈", "u-stack"))
        self.assertIn("kg_node_uid", clause)
        self.assertIn("kg_node_uid IS NULL", clause)
        self.assertIn("kg_node_name", clause)

    def test_same_identity_prefers_uid_and_falls_back_name(self):
        self.assertTrue(same_identity("旧栈", "u", "栈", "u"))
        self.assertFalse(same_identity("栈", "u-old", "栈", "u-new"))
        self.assertTrue(same_identity("栈", None, "栈", "u"))
        self.assertFalse(same_identity("旧栈", None, "栈", "u"))


if __name__ == "__main__":
    unittest.main()

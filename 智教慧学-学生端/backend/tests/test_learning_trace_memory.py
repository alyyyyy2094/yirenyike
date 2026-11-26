"""轻量 Trace Memory：L1 摘要、L2 计划节点、L3 执行节点。"""
import unittest

from app.services.learning_memory.trace_memory import (
    execution_nodes,
    learner_profile,
    plan_nodes,
    session_summary,
)


ROWS = [
    {
        "turn_id": "turn-1", "revision": 1, "capability": "tutor",
        "message": "BFS 为什么用队列？", "goal": "理解 BFS 队列",
        "strategy": "explain", "status": "finished",
        "artifacts": [{"type": "read_visible_source", "status": "validated",
                       "source_refs": ["tool:read_visible_source:1.0.0"], "summary": "教材切片"}],
    },
    {
        "turn_id": "turn-2", "revision": 2, "capability": "practice",
        "message": "再做一道", "goal": "理解 BFS 队列",
        "strategy": "practice", "status": "waiting",
        "artifacts": [{"type": "simulate_example", "status": "validated",
                       "source_refs": ["tool:simulate_example:1.0.0"], "summary": "BFS 步骤"}],
    },
]


class TraceMemoryTests(unittest.TestCase):
    def test_plan_nodes_dedupe_by_goal_and_strategy(self):
        nodes = plan_nodes(ROWS)
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[0]["turn_id"], "turn-1")
        self.assertEqual(nodes[1]["strategy"], "practice")

    def test_execution_nodes_keep_only_references(self):
        nodes = execution_nodes(ROWS)
        self.assertEqual([item["type"] for item in nodes], ["read_visible_source", "simulate_example"])
        self.assertEqual(nodes[0]["source_refs"], ["tool:read_visible_source:1.0.0"])
        self.assertNotIn("answer", nodes[0])

    def test_learner_profile_accepts_evidence_snapshot_shape(self):
        profile = learner_profile({
            "hypotheses": [{
                "scope": "6.3 图的遍历", "claim": "BFS 标记可能混淆",
                "basis": "最近 3 次错题", "confidence": "medium",
            }],
            "facts": [{"kind": "review_due", "label": "循环队列", "detail": "到期 2 项"}],
        })
        self.assertIn("6.3 图的遍历", profile["weak_concepts"])
        self.assertIn("循环队列", profile["weak_concepts"])
        self.assertTrue(profile["read_only"])

    def test_session_summary_has_three_layers(self):
        summary = session_summary(ROWS)
        self.assertEqual(summary["turn_count"], 2)
        self.assertEqual(summary["capabilities"], {"tutor": 1, "practice": 1})
        self.assertIn("plan_nodes", summary)
        self.assertIn("execution_nodes", summary)
        self.assertIn("L1/L2/L3", summary["note"])


if __name__ == "__main__":
    unittest.main()

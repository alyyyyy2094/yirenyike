"""A604 概念/推理/证明/编程评价方式与自动判定边界。"""
import unittest

from app.services.learning_evaluation_methods import METHODS, RUBRICS, evaluate, modes_for


class EvaluationMethodTests(unittest.TestCase):
    def test_registry_and_modes(self):
        self.assertEqual(set(METHODS), {
            "single_choice", "concept_rubric", "proof_rubric",
            "programming_static", "manual_review",
        })
        self.assertIn("concept_rubric", modes_for("5.7"))
        self.assertIn("proof_rubric", modes_for("5.6", "huffman_optimality"))
        self.assertIn("programming_static", modes_for("6.3", "bfs"))
        self.assertIn(RUBRICS["union_find"].rubric_id, {item.rubric_id for item in RUBRICS.values()})

    def test_single_choice_is_only_full_auto_mode(self):
        result = evaluate("single_choice", "B", correct_answer="B")
        self.assertEqual(result["status"], "pass")
        self.assertFalse(result["requires_manual_review"])
        self.assertEqual(evaluate("single_choice", "A", correct_answer="B")["status"], "fail")
        with self.assertRaises(ValueError):
            evaluate("single_choice", "A")

    def test_proof_and_concept_rubrics_never_auto_pass(self):
        proof = evaluate(
            "proof_rubric",
            "每次合并权值最小的两棵树，得到前缀码，并使 WPL 最小；结构不唯一。",
            rubric_id="rubric.huffman_optimality.v1",
        )
        self.assertEqual(proof["status"], "pass")
        self.assertTrue(proof["requires_manual_review"])
        self.assertEqual(proof["auto_judgement"], "precheck_only")
        concept = evaluate(
            "concept_rubric",
            "并查集用父指针表示集合，Kruskal 用它判环；路径压缩和按秩合并可优化。",
            rubric_id="rubric.union_find.v1",
        )
        self.assertEqual(concept["status"], "pass")
        self.assertTrue(concept["requires_manual_review"])
        weak = evaluate("concept_rubric", "并查集就是查集合。", rubric_id="rubric.union_find.v1")
        self.assertEqual(weak["status"], "fail")
        self.assertTrue(weak["missing"])

    def test_programming_static_does_not_claim_execution(self):
        result = evaluate(
            "programming_static",
            "queue = [start]; visited = {start}; while queue: node = queue.pop(0); visited.add(node)",
            rubric_id="rubric.programming_bfs.v1",
        )
        self.assertIn(result["status"], {"pass", "static_fail"})
        self.assertTrue(result["requires_manual_review"])
        boundaries = " ".join(result["boundaries"])
        self.assertIn("不执行代码", boundaries)
        self.assertIn("人工复验", boundaries)

    def test_manual_review_stays_pending(self):
        result = evaluate("manual_review", "我的证明……")
        self.assertEqual(result["status"], "pending")
        self.assertIsNone(result["score"])
        self.assertTrue(result["requires_manual_review"])


if __name__ == "__main__":
    unittest.main()

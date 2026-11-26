"""P7/A703 通用方法延迟复习：排期元数据与单选变式。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.schemas.consolidation import ReviewRecallAnswer, ReviewRecallQuestion
from app.services.learning_recall import METHOD_RECALL, _recall_variant, schedule_method_recall, schedule_verification_recall
from app.services.learning_verification_rules import generate_variants


class MethodRecallTests(unittest.IsolatedAsyncioTestCase):
    async def test_schedule_method_recall_metadata(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        db = AsyncMock()
        db.execute.return_value = result
        db.add = MagicMock()
        run = SimpleNamespace(stu_id=1, course_id=1, kg_id=6, node_uid="section-uid")
        await schedule_method_recall(db, run, "section.7.3", "avl_rotate")
        db.add.assert_called_once()
        item = db.add.call_args[0][0]
        self.assertEqual(item.stu_id, 1)
        self.assertEqual(item.card_meta["kind"], METHOD_RECALL)
        self.assertEqual(item.card_meta["method"], "avl_rotate")
        self.assertEqual(item.card_meta["capability_id"], "section.7.3")
        self.assertEqual(item.card_meta["seen"], [])

    async def test_schedule_verification_recall_metadata(self):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        db = AsyncMock()
        db.execute.return_value = result
        db.add = MagicMock()
        run = SimpleNamespace(id="run-1", stu_id=1, course_id=1, kg_id=6, node_uid="section-uid",
                              goal="复习中序遍历", node_name="中序遍历")
        await schedule_verification_recall(db, run, "section.5.3", title="中序遍历")
        db.add.assert_called_once()
        item = db.add.call_args[0][0]
        self.assertEqual(item.card_meta["kind"], METHOD_RECALL)
        self.assertEqual(item.card_meta["method"], "")
        self.assertEqual(item.card_meta["capability_id"], "section.5.3")
        self.assertEqual(item.card_meta["verification_run_id"], "run-1")
        self.assertIn("隔日复验", item.card_meta["title"])

    def test_fill_blank_variants_are_available_for_retest(self):
        variant = generate_variants(
            "tree.huffman_wpl", 1, "test:retest:huffman", method="huffman_code",
            suitable=lambda instance: bool(instance.answer_fields),
        )[0]
        self.assertTrue(variant.answer_fields)

    def test_bfs_recall_uses_requested_queue_state(self):
        meta = {"verification_run_id": "run", "preferred_form": "queue_state"}
        question = _recall_variant("section.6.3", "bfs", meta, set(), "test:queue")
        self.assertEqual(question["external_exercise"]["form"], "queue_state")
        self.assertIn("队列从队首到队尾", question["question_description"])
        self.assertEqual(question["recall_focus"], {"requested": "队列状态", "actual": "队列状态", "matched": True})

    def test_partition_recall_preserves_fields_and_accepts_the_answer_contract(self):
        meta = {"verification_run_id": "run", "preferred_form": "partition"}
        question = _recall_variant("section.8.3", "quick_partition", meta, set(), "test:partition")
        payload = ReviewRecallQuestion(attempt_id="a" * 32, question=question["question_description"],
                                       options=question["question_options"], answer_fields=question["answer_fields"],
                                       field_input=question["field_input"], focus=question["recall_focus"])
        self.assertEqual(payload.answer_fields[-1], "枢轴归位下标")
        self.assertTrue(payload.focus.matched)
        self.assertEqual(ReviewRecallAnswer(attempt_id=payload.attempt_id, answer=question["question_answer"]).answer,
                         question["question_answer"])

    def test_unavailable_preferred_form_reports_fallback(self):
        meta = {"verification_run_id": "run", "preferred_form": "old", "preferred_label": "原形式"}
        question = _recall_variant("section.7.3", "avl_rotate", meta, set(), "test:fallback")
        self.assertEqual(question["recall_focus"]["requested"], "原形式")
        self.assertFalse(question["recall_focus"]["matched"])

    def test_p6_method_variants_are_single_choice(self):
        for capability_id, method in (
            ("section.7.3", "avl_rotate"),
            ("section.8.7", "replacement_selection"),
            ("section.8.7", "loser_tree"),
            ("section.6.6", "critical_path"),
        ):
            variant = generate_variants(
                capability_id, 1, f"test:{method}", method=method,
                suitable=lambda instance: bool(instance.options) and len(instance.options) == 4,
            )[0]
            self.assertEqual(len(variant.options), 4)
            self.assertTrue(variant.answer in variant.options)
            self.assertEqual(variant.source["instance"].get("method"), method)


if __name__ == "__main__":
    unittest.main()

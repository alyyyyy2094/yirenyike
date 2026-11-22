"""P7/A703 通用方法延迟复习：排期元数据与单选变式。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.services.learning_recall import METHOD_RECALL, schedule_method_recall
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

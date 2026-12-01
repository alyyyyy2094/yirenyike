"""掌握度置信封顶与解锁门禁：只改读取/展示口径，不回写账本。"""
import unittest
from datetime import timedelta

from app.api.kg_gateway import _flatten_hierarchy_confidence
from app.services.mastery_service import (
    _utcnow,
    confidence_cap,
    confidence_of,
    effective_degree,
    unlock_eligible,
)


class ConfidenceCapTests(unittest.TestCase):
    def test_cap_by_answered_count(self):
        self.assertEqual(confidence_cap(0), 0.0)
        self.assertEqual(confidence_cap(1), 2.5)
        self.assertEqual(confidence_cap(2), 4.0)
        self.assertEqual(confidence_cap(3), 4.5)
        self.assertEqual(confidence_cap(4), 5.0)
        self.assertEqual(confidence_cap(99), 5.0)

    def test_effective_degree_applies_decay_then_cap(self):
        now = _utcnow()
        old = now - timedelta(days=30)
        # 30 天衰减到 3.25；4 次作答允许满额 → 保持 3.25
        self.assertAlmostEqual(effective_degree(5.0, 4, old, now), 3.25, places=3)
        # 同一原始分，1 次作答封顶 2.5
        self.assertEqual(effective_degree(5.0, 1, old, now), 2.5)
        # 0 次作答没有有效掌握
        self.assertEqual(effective_degree(5.0, 0, None, now), 0.0)

    def test_unlock_requires_three_answers_and_effective_bar(self):
        now = _utcnow()
        # 一次答对/两次答对即使原始分满，也不能解锁
        self.assertFalse(unlock_eligible(5.0, 1, None, now))
        self.assertFalse(unlock_eligible(5.0, 2, None, now))
        self.assertEqual(confidence_of(2), "low")
        # 三次作答封顶 4.5，达到 0.7 线
        self.assertTrue(unlock_eligible(5.0, 3, None, now))
        # 原始分本身不够 0.7 线
        self.assertFalse(unlock_eligible(2.9, 9, None, now))
        # 久未作答衰减后不再达标
        self.assertFalse(unlock_eligible(5.0, 4, now - timedelta(days=365), now))

    def test_graph_hierarchy_exposes_confidence_for_knowledge_points_only(self):
        hierarchy = {
            "chapters": [{
                "name": "第3章 栈和队列",
                "knowledge_points": [
                    {"name": "栈", "confidence": "medium"},
                    {"name": "队列", "confidence": "none"},
                ],
                "sections": [],
            }],
            "unassigned_knowledge_points": [{"name": "循环队列", "confidence": "high"}],
        }
        flat = _flatten_hierarchy_confidence(hierarchy)
        self.assertEqual(flat["栈"], "medium")
        self.assertEqual(flat["队列"], "none")
        self.assertEqual(flat["循环队列"], "high")
        self.assertIsNone(flat["第3章 栈和队列"])


if __name__ == "__main__":
    unittest.main()

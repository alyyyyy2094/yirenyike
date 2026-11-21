"""P6 延迟复测：SM-2 排期阶梯与失败重置的确定性回归。"""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.consolidation_service import ReviewService


def _card() -> SimpleNamespace:
    return SimpleNamespace(reps=0, interval_days=1, ease_factor=2.5, last_result=None, due_date=None)


class DelayedRetestTests(unittest.TestCase):
    def test_good_ladder_1_6_then_ease(self):
        now = datetime(2026, 11, 22, 12, 0)
        card = _card()
        ReviewService.schedule_rating(card, "good", now)
        self.assertEqual((card.reps, card.interval_days, card.due_date), (1, 1, now + timedelta(days=1)))
        ReviewService.schedule_rating(card, "good", now)
        self.assertEqual((card.reps, card.interval_days, card.due_date), (2, 6, now + timedelta(days=6)))
        ReviewService.schedule_rating(card, "good", now)
        self.assertEqual(card.reps, 3)
        self.assertGreaterEqual(card.interval_days, 6)
        self.assertGreater(card.due_date, now + timedelta(days=6))

    def test_forget_resets_and_hard_shortens_ease(self):
        now = datetime(2026, 11, 22, 12, 0)
        card = _card()
        card.reps, card.interval_days, card.ease_factor = 4, 20, 2.2
        ReviewService.schedule_rating(card, "forget", now)
        self.assertEqual((card.reps, card.interval_days, card.due_date), (0, 1, now + timedelta(days=1)))
        card.reps, card.interval_days, card.ease_factor = 2, 6, 2.2
        ReviewService.schedule_rating(card, "hard", now)
        self.assertEqual(card.reps, 3)
        self.assertEqual(card.interval_days, 6)
        self.assertAlmostEqual(card.ease_factor, 2.05)
        self.assertEqual(card.due_date, now + timedelta(days=6))

    def test_no_double_count_through_due_date(self):
        now = datetime(2026, 11, 22, 12, 0)
        card = _card()
        ReviewService.schedule_rating(card, "good", now)
        due = card.due_date
        ReviewService.schedule_rating(card, "good", now)
        self.assertGreater(card.due_date, due)
        self.assertEqual(card.reps, 2)


if __name__ == "__main__":
    unittest.main()

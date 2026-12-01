"""Agent 调用量只读汇总：嵌套/直接 usage、未知 token 与时间窗口。"""
from datetime import datetime, timedelta, timezone
import unittest

from app.services.learning_agent_usage import summarize_usage


class AgentUsageSummaryTests(unittest.TestCase):
    def test_nested_and_direct_usage_are_summed(self):
        now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        rows = [
            {"started_at": now, "role": "planning", "status": "completed",
             "usage": {"usage": {"model_requests": 1, "prompt_tokens": 10, "completion_tokens": 5}}},
            {"started_at": now - timedelta(days=1), "role": "diagnosis", "status": "failed",
             "usage": {"model_requests": 2, "prompt_tokens": 20, "completion_tokens": 7}},
            {"started_at": now, "role": "tutoring", "status": "completed", "usage": None},
        ]

        report = summarize_usage(rows, days=7, now=now)

        self.assertEqual(report["totals"]["calls"], 3)
        self.assertEqual(report["totals"]["model_requests"], 3)
        self.assertEqual(report["totals"]["prompt_tokens"], 30)
        self.assertEqual(report["totals"]["completion_tokens"], 12)
        self.assertEqual(report["totals"]["unknown_token_calls"], 1)
        self.assertEqual(report["by_role"]["planning"]["model_requests"], 1)
        self.assertEqual(report["by_role"]["tutoring"]["unknown_token_calls"], 1)
        self.assertEqual(report["by_status"]["failed"], 1)
        self.assertEqual(report["by_day"]["2026-12-01"]["calls"], 2)

    def test_rows_outside_window_are_ignored(self):
        now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        rows = [
            {"started_at": now - timedelta(days=8), "role": "planning", "status": "completed",
             "usage": {"model_requests": 1}},
            {"started_at": now - timedelta(days=2), "role": "planning", "status": "completed",
             "usage": {"model_requests": 1}},
        ]

        report = summarize_usage(rows, days=7, now=now)

        self.assertEqual(report["totals"]["calls"], 1)
        self.assertEqual(report["totals"]["model_requests"], 1)

    def test_invalid_negative_values_are_not_counted(self):
        now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        report = summarize_usage([
            {"started_at": now, "role": "diagnosis", "status": "completed",
             "usage": {"model_requests": -1, "prompt_tokens": -5, "completion_tokens": None}},
        ], days=1, now=now)

        self.assertEqual(report["totals"]["model_requests"], 0)
        self.assertEqual(report["totals"]["prompt_tokens"], 0)
        self.assertEqual(report["totals"]["unknown_token_calls"], 1)

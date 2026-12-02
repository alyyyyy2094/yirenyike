# -*- coding: utf-8 -*-
"""发布预检与运行时观察工具的纯函数测试。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.check_release_target import previous_build_report
from tools.observe_runtime_rollout import summarize


class ObservationSummaryTests(unittest.TestCase):
    def test_completion_and_error_rates_are_computed_from_terminal_turns(self):
        report = summarize(
            [{"version": "p5", "status": "finished", "count": 90},
             {"version": "p5", "status": "failed", "count": 7},
             {"version": "p5", "status": "cancelled", "count": 3},
             {"version": "p5", "status": "waiting", "count": 4}],
            [{"action": "end", "status": "applied", "count": 5}],
            [{"status": "active", "count": 2}],
            {"open": 0, "expired": 4, "in_flight": 0, "oldest_in_flight_minutes": None},
            {"duplicate_seq": 0},
            min_turns=50, min_completion_rate=0.9, max_error_rate=0.1,
            max_open_waiting=0, max_in_flight_minutes=30,
        )
        self.assertEqual(report["turns"]["terminal"], 100)
        self.assertEqual(report["turns"]["completion_rate"], 0.9)
        self.assertEqual(report["turns"]["error_rate"], 0.07)
        self.assertTrue(report["observation_passed"])
        self.assertTrue(any("已过期" in item for item in report["warnings"]))

    def test_insufficient_sample_and_open_waiting_block_release(self):
        report = summarize(
            [{"version": "p4", "status": "finished", "count": 3}],
            [{"action": "submit", "status": "unknown", "count": 1}],
            [],
            {"open": 2, "expired": 0, "in_flight": 1, "oldest_in_flight_minutes": 45},
            {"duplicate_seq": 1},
            min_turns=10, min_completion_rate=0.9, max_error_rate=0.05,
            max_open_waiting=0, max_in_flight_minutes=30,
        )
        self.assertFalse(report["observation_passed"])
        self.assertIn("样本", " ".join(report["warnings"]))
        joined = " ".join(report["blockers"])
        for text in ("未过期等待", "unknown", "重复事件", "最老在途"):
            self.assertIn(text, joined)
        self.assertEqual(report["effects"]["unknown"], 1)


class ReleasePreflightTests(unittest.TestCase):
    def test_previous_frontend_build_reports_missing_index(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "assets").mkdir()
            report = previous_build_report(directory)
            self.assertTrue(report["checked"])
            self.assertFalse(report["index_exists"])

    def test_previous_frontend_build_not_checked_without_argument(self):
        self.assertFalse(previous_build_report(None)["checked"])


if __name__ == "__main__":
    unittest.main()

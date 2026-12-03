"""P3 14 天模拟轨迹：确定性、覆盖 12 画像和 harness 可跑。"""
import unittest

from app.services.learning_teaching_eval import load_eval_set
from tools.audits.run_persona_simulation import FIXTURE, run


class PersonaSimulationTests(unittest.TestCase):
    def test_fourteen_days_cover_all_personas(self):
        data = run(load_eval_set(FIXTURE), days=14, seed="test-sim")
        self.assertEqual(data["personas"], 12)
        self.assertEqual(data["scenarios"], 12)
        self.assertEqual(data["daily_records"], 168)
        self.assertEqual(len(data["trajectories"]), 12)
        self.assertEqual(data["summary"]["total"], 12)
        self.assertIn("不是真人", data["boundary"])
        for trajectory in data["trajectories"]:
            self.assertEqual(len(trajectory["days"]), 14)
            self.assertGreaterEqual(trajectory["hint_per_day"], 0)
            self.assertGreaterEqual(trajectory["final_accuracy"], 0)
            self.assertLessEqual(trajectory["final_accuracy"], 1)
            for record in trajectory["days"]:
                self.assertEqual(record["persona_id"], trajectory["persona_id"])
                self.assertEqual(record["scenario_id"], trajectory["scenario_id"])
                self.assertIn(record["day"], range(1, 15))
                self.assertGreaterEqual(record["accuracy"], 0)
                self.assertLessEqual(record["accuracy"], 1)
                self.assertIn(record["hint_calls"], range(0, 3))
                self.assertTrue(0 <= record["post_score"] <= 1)
                if record["delayed_passed"]:
                    self.assertIn(record["day"], (7, 14))

    def test_summary_rates_match_daily_records(self):
        eval_set = load_eval_set(FIXTURE)
        max_hints = {case.id: case.max_hint_calls for case in eval_set.cases}
        data = run(eval_set, days=14, seed="rates")
        rows = []
        for trajectory in data["trajectories"]:
            days = trajectory["days"]
            rows.append({
                "independent_passed": any(item["independent_passed"] for item in days),
                "transfer_passed": any(item["transfer_passed"] for item in days),
                "delayed_passed": any(item["delayed_passed"] for item in days),
                "hint_calls": min(sum(item["hint_calls"] for item in days),
                                  max_hints[trajectory["scenario_id"]]),
            })
        total = len(rows)
        self.assertEqual(data["summary"]["independent_rate"],
                         round(sum(1 for item in rows if item["independent_passed"]) / total, 4))
        self.assertEqual(data["summary"]["transfer_rate"],
                         round(sum(1 for item in rows if item["transfer_passed"]) / total, 4))
        self.assertEqual(data["summary"]["delayed_rate"],
                         round(sum(1 for item in rows if item["delayed_passed"]) / total, 4))
        self.assertEqual(data["summary"]["avg_hint_calls"],
                         round(sum(item["hint_calls"] for item in rows) / total, 2))
        self.assertEqual(data["summary"]["passed"] + data["summary"]["failed"], total)

    def test_simulation_is_deterministic(self):
        first = run(load_eval_set(FIXTURE), days=14, seed="same")
        second = run(load_eval_set(FIXTURE), days=14, seed="same")
        self.assertEqual(first, second)
        other = run(load_eval_set(FIXTURE), days=14, seed="other")
        self.assertNotEqual(first["trajectories"], other["trajectories"])


if __name__ == "__main__":
    unittest.main()

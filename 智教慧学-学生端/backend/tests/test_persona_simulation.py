"""P3 14 天模拟轨迹：确定性、覆盖 12 画像和 harness 可跑。"""
import unittest

from app.services.learning_teaching_eval import load_eval_set
from tools.run_persona_simulation import FIXTURE, run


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

    def test_simulation_is_deterministic(self):
        first = run(load_eval_set(FIXTURE), days=14, seed="same")
        second = run(load_eval_set(FIXTURE), days=14, seed="same")
        self.assertEqual(first, second)
        other = run(load_eval_set(FIXTURE), days=14, seed="other")
        self.assertNotEqual(first["trajectories"], other["trajectories"])


if __name__ == "__main__":
    unittest.main()

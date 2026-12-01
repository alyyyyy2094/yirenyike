"""第一人称教学评测：多轮对话、隐藏画像、退出原因和可重复性。"""
import unittest
from pathlib import Path

from app.services.learning_first_person_eval import run_first_person, simulate_persona
from app.services.learning_teaching_eval import load_eval_set, summarize

FIXTURE = Path(__file__).parent / "fixtures" / "teaching_eval_ds_2026-11-26.json"


class FirstPersonEvalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eval_set = load_eval_set(FIXTURE)
        cls.data = run_first_person(cls.eval_set, seed="test-first-person")

    def test_all_personas_produce_multiturn_dialogue(self):
        self.assertEqual(self.data["scenarios"], 12)
        self.assertEqual(self.data["personas"], 12)
        self.assertEqual(len(self.data["results"]), 12)
        for item in self.data["results"]:
            transcript = item["transcript"]
            self.assertGreaterEqual(item["turns"], 3)
            self.assertGreaterEqual(len(transcript["dialogue"]), 3)
            self.assertEqual(transcript["dialogue"][0]["role"], "student")
            self.assertTrue(transcript["notes"].startswith("第一人称确定性模拟"))
            self.assertIn(item["exit_reason"], {"completed", "stuck", "max_turns", "help_loop"})

    def test_same_seed_is_repeatable(self):
        again = run_first_person(self.eval_set, seed="test-first-person")
        self.assertEqual(
            [item["transcript"] for item in self.data["results"]],
            [item["transcript"] for item in again["results"]],
        )

    def test_hint_limit_and_exit_reasons_are_recorded(self):
        scenarios = {item.id: item for item in self.eval_set.cases}
        for item in self.data["results"]:
            transcript = item["transcript"]
            self.assertLessEqual(transcript["hint_calls"],
                                 scenarios[transcript["scenario_id"]].max_hint_calls)
        reasons = {item["reason"]: item["count"] for item in self.data["summary"]["exit_reasons"]}
        self.assertEqual(sum(reasons.values()), 12)
        self.assertIn("completed", reasons)

    def test_strong_personas_need_fewer_hints_than_novices(self):
        strong = [item for item in self.data["results"]
                  if item["persona_id"] in {"p-quick-strong", "p-stack-strong", "p-hash-strong"}]
        novice = [item for item in self.data["results"]
                  if item["persona_id"] in {"p-bfs-novice", "p-tree-novice",
                                            "p-topo-novice", "p-binary-novice"}]
        self.assertTrue(strong and novice)
        self.assertLess(sum(item["hint_calls"] for item in strong),
                        sum(item["hint_calls"] for item in novice))
        self.assertTrue(all(item["transcript"]["independent_passed"] for item in strong))

    def test_hidden_gap_is_recorded_when_student_struggles(self):
        struggled = [item for item in self.data["results"]
                     if not item["transcript"]["independent_passed"]]
        self.assertTrue(struggled)
        for item in struggled:
            self.assertTrue(item["transcript"]["first_stuck"])
            self.assertIn(item["exit_reason"], {"stuck", "max_turns"})

    def test_transcripts_can_be_reused_by_teaching_eval(self):
        # 完整 12 条仍走同一评分器；模拟结果只做 harness，不写成真人增益。
        from app.services.learning_teaching_eval import TeachingTranscript
        rows = [TeachingTranscript.model_validate(item["transcript"])
                for item in self.data["results"]]
        summary = summarize(self.eval_set, rows)
        self.assertEqual(summary.total, 12)
        self.assertIn("确定性模拟", rows[0].notes)

    def test_single_scenario_simulation_is_independent_of_runner(self):
        persona = self.eval_set.personas[0]
        scenario = next(item for item in self.eval_set.cases
                        if item.persona_id == persona.id)
        result = simulate_persona(persona, scenario, seed="direct")
        self.assertEqual(result.transcript.persona_id, persona.id)
        self.assertEqual(result.transcript.scenario_id, scenario.id)
        self.assertTrue(result.transcript.dialogue)


if __name__ == "__main__":
    unittest.main()

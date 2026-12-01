"""教学效果评测骨架：场景覆盖与评分口径。"""
import unittest
from pathlib import Path

from app.services.learning_teaching_eval import (
    TeachingTranscript,
    load_eval_set,
    score_transcript,
    summarize,
)

FIXTURE = Path(__file__).parent / "fixtures" / "teaching_eval_2026-11-26.json"
DS_FIXTURE = Path(__file__).parent / "fixtures" / "teaching_eval_ds_2026-11-26.json"


class TeachingEvalTests(unittest.TestCase):
    def setUp(self):
        self.eval_set = load_eval_set(FIXTURE)

    def test_scenarios_cover_required_topics(self):
        tags = {tag for case in self.eval_set.cases for tag in case.tags}
        self.assertTrue({"graph", "queue", "sort", "string", "tree", "stack"} <= tags)
        self.assertEqual(len({case.id for case in self.eval_set.cases}), len(self.eval_set.cases))

    def test_independent_pass_and_hint_budget(self):
        case = next(item for item in self.eval_set.cases if item.id == "bfs-marking")
        good = TeachingTranscript(
            scenario_id="bfs-marking", hint_calls=1,
            independent_passed=True, transfer_passed=True,
        )
        self.assertTrue(score_transcript(case, good).passed)
        bad = TeachingTranscript(
            scenario_id="bfs-marking", hint_calls=3,
            independent_passed=False, transfer_passed=True,
        )
        result = score_transcript(case, bad)
        self.assertFalse(result.passed)
        self.assertTrue(any("提示次数" in item for item in result.failures))
        self.assertTrue(any("未独立通过" in item for item in result.failures))

    def test_summarize_only_counts_given_transcripts(self):
        transcript = TeachingTranscript(
            scenario_id="bfs-marking", hint_calls=0,
            independent_passed=True, transfer_passed=True,
        )
        summary = summarize(self.eval_set, [transcript])
        self.assertEqual(summary.total, 1)
        self.assertEqual(summary.passed, 1)

    def test_data_structures_personas_and_scenarios(self):
        eval_set = load_eval_set(DS_FIXTURE)
        self.assertEqual(len(eval_set.personas), 12)
        self.assertEqual(len(eval_set.cases), 12)
        persona_ids = {item.id for item in eval_set.personas}
        self.assertTrue(all(case.persona_id in persona_ids for case in eval_set.cases))
        tags = {tag for case in eval_set.cases for tag in case.tags}
        self.assertTrue({"graph", "queue", "sort", "string", "tree", "stack", "hash", "search"} <= tags)

    def test_learning_gain_and_rates_are_aggregated(self):
        eval_set = load_eval_set(DS_FIXTURE)
        case = next(item for item in eval_set.cases if item.id == "bfs-marking")
        transcript = TeachingTranscript(
            scenario_id="bfs-marking", persona_id="p-bfs-novice", hint_calls=1,
            independent_passed=True, transfer_passed=True, delayed_passed=True,
            pre_test_score=0.2, post_test_score=0.8, delayed_test_score=0.7,
        )
        result = score_transcript(case, transcript)
        self.assertTrue(result.passed)
        self.assertAlmostEqual(result.learning_gain, 0.6)
        summary = summarize(eval_set, [transcript])
        self.assertAlmostEqual(summary.learning_gain, 0.6)
        self.assertEqual(summary.independent_rate, 1.0)
        self.assertEqual(summary.transfer_rate, 1.0)
        self.assertEqual(summary.delayed_rate, 1.0)
        self.assertEqual(summary.avg_hint_calls, 1.0)

    def test_three_arm_comparison_groups_without_causal_claim(self):
        eval_set = load_eval_set(DS_FIXTURE)
        transcripts = [
            TeachingTranscript(
                scenario_id="bfs-marking", persona_id="p-bfs-novice", arm="no_card",
                hint_calls=3, independent_passed=False, transfer_passed=False,
            ),
            TeachingTranscript(
                scenario_id="bfs-marking", persona_id="p-bfs-novice", arm="card_only",
                hint_calls=2, independent_passed=True, transfer_passed=False,
            ),
            TeachingTranscript(
                scenario_id="bfs-marking", persona_id="p-bfs-novice", arm="card_tools",
                hint_calls=1, independent_passed=True, transfer_passed=True,
                pre_test_score=0.2, post_test_score=0.8,
            ),
        ]
        summary = summarize(eval_set, transcripts)
        self.assertEqual([item.arm for item in summary.by_arm],
                         ["card_only", "card_tools", "no_card"])
        by_arm = {item.arm: item for item in summary.by_arm}
        self.assertEqual(by_arm["no_card"].passed, 0)
        self.assertEqual(by_arm["card_only"].passed, 0)
        self.assertEqual(by_arm["card_tools"].passed, 1)
        self.assertAlmostEqual(by_arm["card_tools"].learning_gain, 0.6)
        summary_text = summary.model_dump_json()
        self.assertNotIn("因果", summary_text)

    def test_calibration_and_hint_dependence_are_optional_metrics(self):
        eval_set = load_eval_set(DS_FIXTURE)
        rows = [
            TeachingTranscript(
                scenario_id="bfs-marking", persona_id="p-bfs-novice",
                hint_calls=3, independent_passed=True, transfer_passed=True,
                predicted_success=0.8,
            ),
            TeachingTranscript(
                scenario_id="circular-wrap", persona_id="p-queue-slow",
                hint_calls=1, independent_passed=False,
                predicted_success=0.2,
            ),
        ]
        summary = summarize(eval_set, rows)
        self.assertAlmostEqual(summary.brier_score, 0.04)
        self.assertAlmostEqual(summary.ece, 0.2)
        self.assertEqual(summary.calibration_samples, 2)
        self.assertEqual(summary.hints_per_independent, 4.0)
        empty = summarize(eval_set, [TeachingTranscript(scenario_id="bfs-marking")])
        self.assertIsNone(empty.brier_score)
        self.assertIsNone(empty.ece)

    def test_persona_mismatch_fails(self):
        eval_set = load_eval_set(DS_FIXTURE)
        case = next(item for item in eval_set.cases if item.id == "bfs-marking")
        result = score_transcript(case, TeachingTranscript(
            scenario_id="bfs-marking", persona_id="p-queue-slow",
            independent_passed=True, transfer_passed=True,
        ))
        self.assertFalse(result.passed)
        self.assertTrue(any("画像" in item for item in result.failures))


if __name__ == "__main__":
    unittest.main()

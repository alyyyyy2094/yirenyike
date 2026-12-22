"""W14-C 生成 Agent 有状态循环辅助：脱敏反馈、重复无效修复停止与输入边界。"""
import copy
import json
import unittest

from learning_agent.visual_agent_loop import (
    FEEDBACK_SCHEMA,
    build_loop_feedback,
    should_stop_loop,
)

SENTINEL = "敏感原文哨兵-不得输出"
BUDGET = {"calls_left": 12, "tokens_left": 90000, "repairs_left": 2}
FEEDBACK_KEYS = {
    "schema",
    "step_index",
    "code",
    "stage",
    "first_divergence",
    "snapshot_consistent",
    "previous_fingerprint_changed",
    "fingerprint_changed",
    "repeated_diagnostic_count",
    "attempt_count",
    "remaining",
    "stop",
    "reason_code",
}


class VisualAgentLoopFeedbackTests(unittest.TestCase):
    def test_feedback_has_fixed_shape_and_continues_with_budget_left(self):
        feedback = build_loop_feedback(
            [],
            {"code": "control_obscured", "stage": "action", "step_index": 2},
            BUDGET,
        )
        self.assertEqual(set(feedback), FEEDBACK_KEYS)
        self.assertEqual(feedback["schema"], FEEDBACK_SCHEMA)
        self.assertEqual(feedback["code"], "control_obscured")
        self.assertEqual(feedback["stage"], "action")
        self.assertEqual(feedback["step_index"], 2)
        self.assertIs(feedback["first_divergence"], True)
        self.assertIsNone(feedback["snapshot_consistent"])
        self.assertIsNone(feedback["previous_fingerprint_changed"])
        self.assertIsNone(feedback["fingerprint_changed"])
        self.assertEqual(feedback["repeated_diagnostic_count"], 0)
        self.assertEqual(feedback["attempt_count"], 0)
        self.assertEqual(feedback["remaining"], {"calls": 12, "tokens": 90000, "repairs": 2})
        self.assertIs(feedback["stop"], False)
        self.assertEqual(feedback["reason_code"], "continue")

    def test_effective_change_with_new_fingerprint_keeps_going(self):
        feedback = build_loop_feedback(
            [
                {"fingerprint_changed": True, "diagnostic_code": "control_missing",
                 "patch_effect": "repair", "stage": "action"},
            ],
            {"code": "layout_overflow", "stage": "layout", "fingerprint_changed": True},
            BUDGET,
        )
        self.assertIs(feedback["previous_fingerprint_changed"], True)
        self.assertIs(feedback["fingerprint_changed"], True)
        self.assertIs(feedback["stop"], False)
        self.assertEqual(feedback["reason_code"], "continue")

    def test_repeated_same_diagnosis_stops_on_second_cause(self):
        attempts = [
            {"diagnostic_code": "control_obscured", "first_divergence": True,
             "fingerprint_changed": True, "step_index": 1},
            {"diagnostic_code": "control_obscured", "first_divergence": True,
             "fingerprint_changed": True, "step_index": 1},
        ]
        feedback = build_loop_feedback(
            attempts,
            {"code": "control_obscured", "first_divergence": True, "fingerprint_changed": True},
            BUDGET,
        )
        self.assertIs(feedback["stop"], True)
        self.assertEqual(feedback["reason_code"], "repeated_diagnostic")
        self.assertEqual(feedback["repeated_diagnostic_count"], 2)

    def test_same_code_but_different_first_divergence_is_not_repeated(self):
        feedback = build_loop_feedback(
            [{"diagnostic_code": "layout_overflow", "first_divergence": False,
              "fingerprint_changed": True}],
            {"code": "layout_overflow", "first_divergence": True, "fingerprint_changed": True},
            BUDGET,
        )
        self.assertEqual(feedback["repeated_diagnostic_count"], 0)
        self.assertIs(feedback["stop"], False)

    def test_unchanged_fingerprint_stops(self):
        feedback = build_loop_feedback(
            [],
            {"code": "fill_failed", "fingerprint_changed": False},
            BUDGET,
        )
        self.assertIs(feedback["stop"], True)
        self.assertEqual(feedback["reason_code"], "fingerprint_unchanged")

    def test_ineffective_patch_stops_without_duplicate_repair(self):
        feedback = build_loop_feedback(
            [{"diagnostic_code": "control_missing", "patch_effect": "none",
              "fingerprint_changed": True}],
            {"code": "control_missing", "fingerprint_changed": True},
            BUDGET,
        )
        self.assertIs(feedback["stop"], True)
        self.assertEqual(feedback["reason_code"], "no_effective_change")

    def test_zero_or_exhausted_budget_stops(self):
        for budget in (
            {"calls_left": 0, "tokens_left": 90000, "repairs_left": 2},
            {"calls_left": 12, "tokens_left": 0, "repairs_left": 2},
            {"calls_left": 12, "tokens_left": 90000, "repairs_left": 0},
        ):
            feedback = build_loop_feedback([], {"code": "control_missing"}, budget)
            self.assertIs(feedback["stop"], True)
            self.assertEqual(feedback["reason_code"], "budget_exhausted")

    def test_unknown_evidence_stops(self):
        feedback = build_loop_feedback([], {"fingerprint_changed": True}, BUDGET)
        self.assertEqual(feedback["code"], "unknown_error")
        self.assertIs(feedback["stop"], True)
        self.assertEqual(feedback["reason_code"], "unknown_evidence")
        self.assertEqual(
            should_stop_loop([{"diagnostic_code": "unknown_error"}], BUDGET),
            {"stop": True, "reason_code": "unknown_evidence"},
        )

    def test_repair_limit_stops(self):
        feedback = build_loop_feedback(
            [
                {"diagnostic_code": "control_missing", "patch_effect": "repair",
                 "fingerprint_changed": True},
                {"diagnostic_code": "layout_overflow", "patch_effect": "repair",
                 "fingerprint_changed": True},
            ],
            {"code": "state_missing", "fingerprint_changed": True},
            BUDGET,
        )
        self.assertIs(feedback["stop"], True)
        self.assertEqual(feedback["reason_code"], "repair_limit")


class VisualAgentLoopInputTests(unittest.TestCase):
    def test_inputs_are_not_mutated(self):
        attempts = [{"diagnostic_code": "control_missing", "fingerprint_changed": True,
                     "patch_effect": "repair", "step_index": 1}]
        observation = {"code": "control_obscured", "stage": "action", "step_index": 2,
                       "first_divergence": True, "snapshot_consistent": False}
        budget = {"calls_left": 3, "tokens_left": 300, "repairs_left": 1}
        snapshot = json.dumps([attempts, observation, budget], sort_keys=True)
        build_loop_feedback(attempts, observation, budget)
        self.assertEqual(json.dumps([attempts, observation, budget], sort_keys=True), snapshot)

    def test_built_feedback_can_be_replayed_as_history(self):
        first = build_loop_feedback([], {"code": "control_missing"}, BUDGET)
        second = build_loop_feedback([first], {"code": "control_missing"}, BUDGET)
        self.assertIs(second["stop"], True)
        self.assertEqual(second["reason_code"], "repeated_diagnostic")
        self.assertEqual(
            should_stop_loop([first], BUDGET), {"stop": False, "reason_code": "continue"})

    def test_unknown_or_sensitive_fields_raise_without_echo(self):
        cases = [
            ([{"diagnostic_code": "control_missing", "note": SENTINEL}],
             {"code": "control_missing"}, BUDGET),
            ([], {"code": "control_missing", "raw": SENTINEL}, BUDGET),
            ([], {"code": "control_missing", "step_index": SENTINEL}, BUDGET),
            ([], {"code": SENTINEL}, BUDGET),
            ([], {"code": "control_missing"}, {"calls_left": SENTINEL, "tokens_left": 1, "repairs_left": 1}),
            ([], {"code": "control_missing"}, {"calls_left": 1, "tokens_left": 1}),
            ([], {"code": "control_missing", "stage": SENTINEL}, BUDGET),
            ([{"patch_effect": SENTINEL}], {"code": "control_missing"}, BUDGET),
        ]
        for attempts, observation, budget in cases:
            with self.subTest(observation=observation):
                with self.assertRaises(ValueError) as caught:
                    build_loop_feedback(attempts, observation, budget)
                self.assertNotIn(SENTINEL, str(caught.exception))
        for history, budget in (
            ({"diagnostic_code": "control_missing"}, BUDGET),
            ([{"diagnostic_code": "control_missing", "raw": SENTINEL}], BUDGET),
            ([{"diagnostic_code": SENTINEL}], BUDGET),
            ([], SENTINEL),
            (["not-a-dict"], BUDGET),
        ):
            with self.subTest(history=history):
                with self.assertRaises(ValueError) as caught:
                    should_stop_loop(history, budget)
                self.assertNotIn(SENTINEL, str(caught.exception))

    def test_output_never_contains_sensitive_text(self):
        feedback = build_loop_feedback(
            [{"diagnostic_code": "control_missing", "fingerprint_changed": True,
              "patch_effect": "repair", "step_index": 1}],
            {"code": "control_obscured", "step_index": 1},
            BUDGET,
        )
        rendered = json.dumps(feedback, ensure_ascii=False, sort_keys=True)
        self.assertNotIn(SENTINEL, rendered)
        for value in feedback.values():
            if isinstance(value, str):
                self.assertNotIn(" ", value)
        self.assertEqual(set(feedback["remaining"]), {"calls", "tokens", "repairs"})

    def test_invalid_types_raise_fixed_errors(self):
        for attempts, observation, budget in (
            ("not-a-list", {"code": "control_missing"}, BUDGET),
            ([], "not-a-dict", BUDGET),
            ([], {"code": "control_missing"}, "not-a-dict"),
            ([], {"code": "control_missing"}, {"calls_left": True, "tokens_left": 1, "repairs_left": 1}),
            ([], {"code": "control_missing", "first_divergence": "yes"}, BUDGET),
            ([{"fingerprint_changed": "yes"}], {"code": "control_missing"}, BUDGET),
        ):
            with self.subTest(attempts=attempts, observation=observation):
                with self.assertRaises(ValueError):
                    build_loop_feedback(attempts, observation, budget)

    def test_oversized_history_is_rejected(self):
        history = [{"diagnostic_code": "control_missing"} for _ in range(33)]
        with self.assertRaises(ValueError):
            should_stop_loop(history, BUDGET)
        with self.assertRaises(ValueError):
            build_loop_feedback([{"diagnostic_code": "control_missing"} for _ in range(17)],
                                {"code": "control_missing"}, BUDGET)

    def test_stop_decision_does_not_mutate_history(self):
        history = [{"diagnostic_code": "control_missing", "fingerprint_changed": True},
                   {"diagnostic_code": "control_missing", "fingerprint_changed": True}]
        snapshot = copy.deepcopy(history)
        result = should_stop_loop(history, BUDGET)
        self.assertEqual(result, {"stop": True, "reason_code": "repeated_diagnostic"})
        self.assertEqual(history, snapshot)


if __name__ == "__main__":
    unittest.main()

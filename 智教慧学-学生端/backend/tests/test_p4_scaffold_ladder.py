"""P4 提示阶梯：新尝试升级、接住淡出、独立验证封顶和去重。"""
import unittest

from app.services.teaching_runtime.p4.scaffold import apply_outcome
from app.services.teaching_runtime.p4.state import empty_state


class ScaffoldLadderTests(unittest.TestCase):
    def test_new_wrong_attempt_escalates(self):
        state = empty_state()
        apply_outcome(state, outcome="independent_incorrect", evidence_ref="q1")
        self.assertEqual(state.hint_rung, 1)
        self.assertEqual(state.scaffold_level, 1)
        apply_outcome(state, outcome="independent_incorrect", evidence_ref="q2")
        self.assertEqual(state.hint_rung, 2)

    def test_correct_or_take_up_fades_to_zero(self):
        state = empty_state()
        apply_outcome(state, outcome="independent_incorrect", evidence_ref="q1")
        apply_outcome(state, outcome="assisted_correct", evidence_ref="q2")
        self.assertEqual(state.hint_rung, 0)
        self.assertEqual(state.scaffold_level, 0)
        self.assertTrue(state.last_take_up)

    def test_hint_request_does_not_escalate(self):
        state = empty_state()
        apply_outcome(state, outcome="hint_requested", evidence_ref="q1")
        self.assertEqual(state.hint_rung, 0)
        self.assertFalse(state.last_take_up)

    def test_independent_check_caps_rung(self):
        state = empty_state()
        state.hint_rung = 4
        state.scaffold_level = 4
        apply_outcome(state, outcome="independent_incorrect", evidence_ref="verify",
                      independent_check=True)
        self.assertLessEqual(state.hint_rung, 2)
        self.assertLessEqual(state.scaffold_level, 2)

    def test_same_evidence_not_recorded_twice(self):
        state = empty_state()
        apply_outcome(state, outcome="independent_incorrect", evidence_ref="q1")
        apply_outcome(state, outcome="independent_incorrect", evidence_ref="q1")
        self.assertEqual(len(state.strategy_attempts), 1)
        self.assertEqual(state.hint_rung, 1)

    def test_full_buffer_still_returns_new_observation_at_given_rung(self):
        state = empty_state()
        for index in range(13):
            turn = f"turn-{index}"
            attempt = apply_outcome(state, outcome="assisted_correct", evidence_ref="same-question",
                                    turn_id=turn, observed_rung=1)
            self.assertEqual(attempt.started_turn_id, turn)
            self.assertEqual(attempt.hint_rung, 1)
        self.assertEqual(len(state.strategy_attempts), 12)
        self.assertEqual(state.hint_rung, 0)
        self.assertIsNone(apply_outcome(state, outcome="assisted_correct", evidence_ref="same-question",
                                       turn_id="turn-12", observed_rung=1))


if __name__ == "__main__":
    unittest.main()

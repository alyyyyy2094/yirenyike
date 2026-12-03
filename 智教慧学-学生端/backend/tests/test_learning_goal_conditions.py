import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_conditions import (
    build_inputs, build_passages, by_id, load_sections, read_json, rule_controls, schedule,
)


class GoalConditionToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = read_json("learning_goal_fact_catalog.json")
        cls.vocab = {k: catalog[k] for k in ("methods", "dimensions")}
        facts = by_id(catalog["facts"])
        passages = build_passages(load_sections())
        cls.fixture = read_json("learning_goal_condition_cases.json")
        cls.inputs = build_inputs(cls.fixture["goals"], catalog, facts, passages)
        cls.controls = rule_controls(cls.inputs, cls.vocab, facts, passages)

    def test_different_prompts_have_same_inputs_without_answer_keys(self):
        jobs = list(schedule(self.fixture, self.inputs, self.vocab))
        self.assertEqual(len(jobs), 4)
        for base, trial in zip(jobs[:2], jobs[2:]):
            self.assertEqual(base[2], trial[2])
            self.assertEqual(set(base[2]), {"vocabulary", "goals"})
            self.assertTrue(all(set(row) == {"id", "text"} for row in trial[2]["goals"]))

    def test_question_keeps_alternatives_but_does_not_invent_missing_value(self):
        choice = self.controls["choice"]
        self.assertEqual((choice["status"], choice["dimension"]), ("clarify", "queue_rule"))
        self.assertEqual({x["value"] for x in choice["options"]}, {"reserved", "counted"})
        for v in self.vocab["dimensions"]["queue_rule"]["values"].values():
            self.assertIn(v, choice["question"])
        missing = self.controls["missing"]
        self.assertEqual((missing["status"], missing["dimension"], missing["options"]), ("clarify", "origin", []))
        self.assertIn("行列号起点", missing["question"])
        self.assertNotIn("fact", choice)
        self.assertNotIn("fact", missing)

    def test_conflicting_condition_and_foreign_evidence_cannot_bind(self):
        for control, reason in (("duplicate", "condition_shape"), ("foreign", "condition_phrase"),
                                ("foreign_value", "condition_value")):
            with self.subTest(control=control):
                final = self.controls[control]
                self.assertEqual((final["status"], final["reason"]), ("unavailable", reason))
                self.assertEqual(final["goal"], self.inputs["R04"]["text"])

    def test_known_condition_can_only_prepare_review_and_unknown_method_keeps_goal(self):
        selected = self.controls["selected"]
        self.assertEqual((selected["status"], selected["fact"]), ("ready_for_intent_review", "F04"))
        self.assertFalse(selected["can_start"] or selected["can_practice"] or selected["can_verify"])
        unlisted = self.controls["unlisted"]
        self.assertEqual((unlisted["status"], unlisted["reason"]), ("needs_evidence", "unlisted"))
        self.assertEqual(unlisted["goal"], self.inputs["R13"]["text"])


if __name__ == "__main__":
    unittest.main()

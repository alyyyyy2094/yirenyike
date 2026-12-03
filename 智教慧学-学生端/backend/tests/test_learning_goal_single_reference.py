import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_single_reference import (
    assess_open, backfill, build_inputs, build_passages, by_id, load_sections, read_json,
    resolve, schedule, split_goal,
)


class SingleReferenceToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = read_json("learning_goal_fact_catalog.json")
        cls.vocab = {k: catalog[k] for k in ("methods", "dimensions")}
        cls.facts = by_id(catalog["facts"])
        cls.passages = build_passages(load_sections())
        cls.fixture = read_json("learning_goal_single_reference_cases.json")
        cls.goals = by_id(cls.fixture["goals"])
        cls.inputs = build_inputs(cls.fixture["goals"], catalog, cls.facts, cls.passages)
        cls.pieces = {key: split_goal(item) for key, item in cls.inputs.items()}

    def ref(self, key, fragment):
        return next(ref for ref, p in self.pieces[key].items() if fragment in p["text"])

    def test_model_packets_match_and_have_no_expected_answers(self):
        jobs = list(schedule(self.fixture, self.inputs, self.pieces, self.vocab))
        self.assertEqual(len(jobs), 4)
        for quote, reference in zip(jobs[:2], jobs[2:]):
            self.assertEqual(quote[2:4], reference[2:4])
            self.assertEqual(quote[4].rsplit("\n", 1)[0], reference[4].rsplit("\n", 1)[0])
            self.assertTrue(all(set(item) == {"id", "text", "spans"} for item in reference[2]["goals"]))
            self.assertTrue(all(set(span) == {"ref", "text"} for item in reference[2]["goals"] for span in item["spans"]))

    def test_backfill_preserves_words_and_rejects_cross_case_condition_ref(self):
        key = "T01"
        selected = self.ref(key, "另有变量记录现有元素数量")
        decision = {"status": "intent", "method": "queue_full", "action": "trace",
                    "goal_phrase": self.ref(key, "我要手推"), "conditions": [{
                        "dimension": "queue_rule", "state": "set", "options": [{"value": "counted", "phrase": selected}],
                    }]}
        filled, error = backfill(decision, self.pieces[key])
        self.assertIsNone(error)
        option = filled["conditions"][0]["options"][0]
        self.assertEqual(option["phrase"], "另有变量记录现有元素数量")
        self.assertIn(option["phrase"], self.inputs[key]["text"])
        self.assertEqual(decision["conditions"][0]["options"][0]["phrase"], selected)
        decision["conditions"][0]["options"][0]["phrase"] = self.ref("T02", "维护当前元素个数")
        self.assertEqual(backfill(decision, self.pieces[key]), (None, "foreign_ref"))

    def test_owned_but_misinterpreted_quote_cannot_start_learning(self):
        key = "T08"
        decision = {"status": "intent", "method": "array_address", "action": "calculate",
                    "goal_phrase": self.ref(key, "算二维数组"), "conditions": [
                        {"dimension": "storage_order", "state": "set", "options": [
                            {"value": "row", "phrase": self.ref(key, "整行连续存放")}]},
                        {"dimension": "origin", "state": "set", "options": [
                            {"value": "one", "phrase": self.ref(key, "都从 0 开始")}]},
                    ]}
        filled, error = backfill(decision, self.pieces[key])
        self.assertIsNone(error)
        final = resolve(filled, self.inputs[key], self.vocab, self.facts, self.passages)
        self.assertEqual((final["status"], final["fact"]), ("ready_for_intent_review", "F01"))
        self.assertFalse(final["can_start"] or final["can_practice"] or final["can_verify"])

    def test_open_method_needs_target_excerpt_and_correct_action(self):
        key = "T09"
        decision = {"status": "intent", "method": "unlisted", "action": "trace",
                    "goal_phrase": self.ref(key, "想手推并查集"), "conditions": []}
        for ref, action, retained in ((decision["goal_phrase"], "trace", True),
                                      (self.ref(key, "已经会算"), "trace", False),
                                      (decision["goal_phrase"], "implement", False)):
            filled, error = backfill(dict(decision, goal_phrase=ref, action=action), self.pieces[key])
            self.assertIsNone(error)
            final = resolve(filled, self.inputs[key], self.vocab, self.facts, self.passages)
            self.assertEqual(final["status"], "needs_evidence")
            self.assertEqual(assess_open(self.goals[key], {"filled": filled, "final": final}), retained)


if __name__ == "__main__":
    unittest.main()

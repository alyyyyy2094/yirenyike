import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_intent import (
    bind_intent, build_inputs, build_passages, by_id, copied_phrases, corrections,
    jobs, load_sections, parse_intent, read_json,
)


class GoalIntentToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_json("learning_goal_fact_catalog.json")
        cls.facts = by_id(cls.catalog["facts"])
        cls.vocab = {key: cls.catalog[key] for key in ("methods", "dimensions")}
        cls.fixture = read_json("learning_goal_intent_cases.json")
        goals = cls.fixture["goals"] + read_json("learning_goal_fact_cases.json")["goals"]
        cls.passages = build_passages(load_sections())
        cls.inputs = build_inputs(goals, cls.catalog, cls.facts, cls.passages)

    def test_blind_intent_never_gets_candidates_and_single_keeps_target(self):
        schedule = {name: packet for name, _, _, packet, _, _ in jobs(self.fixture, self.inputs, self.vocab)}
        for n in (1, 2):
            joint = schedule[f"joint-batch-{n}"]["goals"]
            blind = schedule[f"intent-batch-{n}"]["goals"]
            self.assertEqual(blind, [{"id": row["id"], "text": row["text"]} for row in joint])
            self.assertTrue(any(row["candidates"] for row in joint))
        self.assertEqual(schedule["joint-single-P12"]["goals"], [self.inputs["P12"]])
        self.assertEqual(schedule["intent-single-P12"]["goals"],
                         [{"id": "P12", "text": self.inputs["P12"]["text"]}])

    def test_unspecified_choice_and_course_rejection_do_not_bind_candidates(self):
        item = self.inputs["P08"]
        self.assertTrue(item["candidates"])
        for expected in ({"status": "clarify", "question": "是从一个固定起点出发，还是求所有点对？"},
                         {"status": "reject"}):
            decision = parse_intent({"id": "P08", "decision": expected})
            self.assertEqual(bind_intent(decision, item, self.facts, self.passages)["status"], expected["status"])
        unspecified = {"status": "intent", "method": "path_update", "action": "trace", "qualifiers": []}
        result = bind_intent(unspecified, item, self.facts, self.passages)
        self.assertEqual((result["status"], result["reason"]), ("needs_evidence", "no_matching_fact"))
        self.assertEqual(result["goal"], item["text"])

    def test_overlap_distinguishes_own_text_from_a_neighbor(self):
        target = {"id": "one", "text": "自己的条件"}
        neighbor = {"id": "two", "text": "自己的条件或邻居的条件"}
        decision = {"qualifiers": [{"phrase": phrase} for phrase in ("自己的条件", "邻居的条件", "不存在的条件")]}
        self.assertEqual(copied_phrases(decision, target, [target, neighbor]),
                         [{"phrase": "邻居的条件", "other_ids": ["two"]}])

    def test_explicit_student_corrections_change_only_the_review_candidate(self):
        results = corrections(self.fixture, self.catalog, self.facts, self.passages)
        self.assertEqual([(r["id"], r["final"]["fact"]) for r in results], [("Q02", "F03"), ("Q06", "F05")])
        for row in results:
            final = row["final"]
            self.assertEqual(final["status"], "ready_for_intent_review")
            self.assertFalse(final["can_start"] or final["can_practice"] or final["can_verify"])


if __name__ == "__main__":
    unittest.main()

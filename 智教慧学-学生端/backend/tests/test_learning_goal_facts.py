import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_facts import (
    build_passages, by_id, compare, load_sections, oracle_choice, read_json, rule_checks,
)


class GoalFactToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = by_id(read_json("learning_goal_fact_catalog.json")["facts"])
        cls.fixture = read_json("learning_goal_fact_cases.json")
        cls.goals = by_id(cls.fixture["goals"])
        cls.passages = build_passages(load_sections())

    def test_frozen_rule_controls_match_without_enabling_learning(self):
        results = rule_checks(self.fixture, self.catalog, self.passages)
        self.assertEqual(len(results["positives"]), 6)
        for row in results["positives"]:
            result = row["result"]
            self.assertEqual(result["status"], "ready_for_intent_review")
            self.assertTrue(result["reading_reference"]["anchors"])
            self.assertFalse(result["can_start"] or result["can_practice"] or result["can_verify"])
        self.assertEqual(len(results["faults"]), 8)
        for row in results["faults"]:
            self.assertEqual(row["result"]["status"], "needs_evidence")
            self.assertEqual(row["result"]["reason"], row["reason"])

    def test_changed_source_is_stale_even_when_anchor_still_exists(self):
        goal, fact = self.goals["P04"], self.catalog["F02"]
        passages = deepcopy(self.passages)
        passages[fact["anchors"][-1]]["excerpt"] += "已更新。"
        result = compare(oracle_choice(goal, fact), {"text": goal["text"], "candidates": [{"id": "F02"}]},
                         self.catalog, passages)
        self.assertEqual((result["status"], result["reason"]), ("needs_evidence", "source"))

    def test_even_identical_duplicate_conditions_do_not_count_as_a_valid_set(self):
        goal, fact = self.goals["P01"], self.catalog["F01"]
        decision = oracle_choice(goal, fact)
        decision["qualifiers"].append(dict(decision["qualifiers"][0]))
        result = compare(decision, {"text": goal["text"], "candidates": [{"id": "F01"}]},
                         self.catalog, self.passages)
        self.assertEqual((result["status"], result["reason"]), ("needs_evidence", "conditions"))

    def test_copied_phrase_does_not_certify_its_semantic_interpretation(self):
        wrong_goal, fact = self.goals["P07"], self.catalog["F05"]
        # 故意把真实的「有负边」解释成「所有边权非负」，程序不能因此开启安排。
        mislabeled = dict(wrong_goal, qualifiers={"path_scope": "一个固定起点", "edge_rule": "已经有负边"})
        result = compare(oracle_choice(mislabeled, fact), {"text": wrong_goal["text"], "candidates": [{"id": "F05"}]},
                         self.catalog, self.passages)
        self.assertEqual(result["status"], "ready_for_intent_review")
        self.assertFalse(result["can_start"] or result["can_practice"] or result["can_verify"])


if __name__ == "__main__":
    unittest.main()

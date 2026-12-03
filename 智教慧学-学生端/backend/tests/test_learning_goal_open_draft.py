import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_confirmed_draft import FIXTURE, evaluate, read_json
from check_learning_goal_open_description import jobs_for, parse_open, split_goal


class ConfirmedDraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = read_json(FIXTURE)
        cls.results = {r["case"]["id"]: r["draft"] for r in evaluate(cls.fixture)["cases"]}

    def test_confirmed_question_supports_practice_only_and_inorder_cannot_replace(self):
        first, without = self.results["D01"], self.results["D09"]
        self.assertEqual([r["id"] for r in first["activities"]], ["reading:bst.path", "BST-F17"])
        self.assertEqual(first["activities"][1]["review"], "user_confirmed_repository_preview")
        self.assertEqual((without["status"], [r["id"] for r in without["activities"]]),
                         ("reading_only", ["reading:bst.path"]))

    def test_archived_sibling_exposure_and_unknown_history_block_checks(self):
        full = self.results["D05"]
        self.assertEqual([r["id"] for r in full["activities"] if r["mode"] == "check"], ["hf-a", "hf-b"])
        self.assertTrue(all(r["review"] == "synthetic_for_rule_evaluation"
                            for r in full["activities"] if r["mode"] == "check"))
        for key in ("D06", "D07"):
            degraded = self.results[key]
            self.assertEqual([r["mode"] for r in degraded["activities"]], ["learn", "practice"])
            self.assertFalse(degraded["completed"])

    def test_stale_source_prevents_cold_start_even_with_available_questions(self):
        fixture = deepcopy(self.fixture)
        target = next(a for a in fixture["abilities"] if a["id"] == "uf.compress")
        target["sha256"] = "0" * 64
        report = evaluate(fixture)
        self.assertFalse(report["reading_cards"]["uf.compress"]["fingerprint_matches"])
        row = next(r for r in report["cases"] if r["case"]["id"] == "D04")
        self.assertEqual((row["draft"]["status"], row["draft"]["activities"]), ("blocked", []))

    def test_time_budget_does_not_buy_partial_verification_or_completion(self):
        short = self.results["D08"]
        self.assertEqual((short["status"], short["minutes"]), ("reading_only", 3))
        self.assertEqual([r["mode"] for r in short["activities"]], ["learn"])
        self.assertFalse(short["completed"])


class OpenDescriptionTests(unittest.TestCase):
    def test_only_enum_gets_vocabulary_both_get_same_goals_without_gold(self):
        fixture = read_json(FIXTURE)
        items = {g["id"]: {"id": g["id"], "text": g["text"]} for g in fixture["goals"]}
        pieces = {k: split_goal(item) for k, item in items.items()}
        catalog = read_json("learning_goal_fact_catalog.json")
        jobs = jobs_for(fixture, items, pieces, {k: catalog[k] for k in ("methods", "dimensions")})
        for baseline, opened in zip(jobs[:2], jobs[2:]):
            self.assertEqual(baseline[2]["goals"], opened[2]["goals"])
            self.assertNotIn("vocabulary", opened[2])
            self.assertTrue(all(set(goal) == {"id", "text", "spans"} for goal in opened[2]["goals"]))

    def test_open_methods_are_not_forced_into_known_labels_and_cannot_attach_a_plan(self):
        row = {"id": "U05", "decision": {"status": "intent", "object": "开放定址散列表的删除标记",
                                         "action": "解释探测链为什么不能被截断", "constraints": []}}
        self.assertEqual(parse_open(row), row["decision"])
        row["decision"]["plan"] = "自动安排"
        self.assertIsNone(parse_open(row))


if __name__ == "__main__":
    unittest.main()

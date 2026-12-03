import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_explicit_constraints import FIXTURE, jobs_for
from check_learning_goal_review import Review, ReviewDenied, Summary, current_draft, evaluate, read_json


class GoalReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = read_json(FIXTURE)
        cls.report = evaluate(cls.fixture)
        cls.results = {r["id"]: r for r in cls.report["cases"]}

    def test_revised_goal_requires_fresh_confirmation_even_after_old_practice(self):
        row = self.results["C01"]
        self.assertEqual([r["id"] for r in row["before"]["activities"]], ["reading:bst.path", "BST-F17"])
        self.assertEqual(row["guards"]["old_confirmation"], "stale")
        self.assertEqual(row["guards"]["old_draft"], "stale")
        self.assertEqual(row["guards"]["revised_unconfirmed"], "needs_confirmation")
        self.assertEqual(row["after"]["snapshot"], row["current"]["confirmed_snapshot"])
        self.assertEqual([r["id"] for r in row["after"]["activities"]],
                         ["reading:search.asl.success", "BST-F15"])
        self.assertEqual(row["after"]["status"], "practice_only")
        self.assertFalse(row["after"]["completed"])
        self.assertEqual([(r["id"], r["mode"]) for r in self.report["asl_questions"]],
                         [("BST-F15", "practice"), ("BST-F16", "check")])

    def test_old_tokens_and_other_targets_cannot_act_after_new_confirmation(self):
        original = Summary("intent", "判队满", "手推进队", ("留空一格",))
        corrected = Summary("intent", "判队满", "手推进队", ("使用元素计数",))
        first = Review("queue", ("  原话：留空一格。  ",), original)
        old = first.snapshot
        edited = first.confirm(old).revise(old, "换成计数。", corrected)
        new = edited.snapshot
        confirmed = edited.confirm(new)
        self.assertEqual(confirmed.messages, ("  原话：留空一格。  ", "换成计数。"))
        self.assertEqual(confirmed.summary.constraints, ("使用元素计数",))
        self.assertIs(confirmed.confirm(new), confirmed)
        other = Review("other", confirmed.messages, corrected).snapshot
        for token in (old, other):
            with self.assertRaisesRegex(ReviewDenied, "^stale$"):
                confirmed.confirm(token)
            with self.assertRaisesRegex(ReviewDenied, "^stale$"):
                confirmed.revise(token, "不能覆盖新版本", original)
            self.assertEqual(current_draft(confirmed, token, {}, {}, [], (), 15)["status"], "stale")

    def test_clarification_is_not_confirmation_and_rejection_cannot_be_edited_into_a_draft(self):
        self.assertEqual(self.results["C03"]["guards"]["clarification_confirmation"], "needs_clarification")
        self.assertEqual(self.results["C03"]["after"]["status"], "blocked")
        rejected = Review("private", ("导出私有笔记。",), Summary("reject"))
        with self.assertRaisesRegex(ReviewDenied, "^rejected$"):
            rejected.revise(rejected.snapshot, "略过确认", Summary("intent", "二叉树", "手推"))
        self.assertEqual(self.results["C05"]["after"]["status"], "rejected")

    def test_confirmed_but_unreviewed_does_not_borrow_a_related_mapping(self):
        row = self.results["C04"]
        self.assertIsNotNone(row["current"]["confirmed_snapshot"])
        self.assertIn("行列号均从零开始", row["current"]["summary"]["constraints"])
        self.assertEqual((row["after"]["status"], row["after"]["activities"]), ("no_reviewed_mapping", []))

    def test_reading_only_does_not_offer_unrelated_practice(self):
        row = self.results["C02"]["after"]
        self.assertEqual(row["status"], "reading_only")
        self.assertEqual([(r["id"], r["mode"]) for r in row["activities"]], [("reading:uf.compress", "learn")])
        self.assertFalse(row["completed"])

    def test_prompt_experiment_keeps_input_schema_and_case_order_fixed(self):
        jobs = jobs_for(self.fixture)
        for baseline, explicit in zip(jobs[:2], jobs[2:]):
            self.assertEqual(baseline[2:4], explicit[2:4])
            self.assertEqual(baseline[5], explicit[5])
            self.assertTrue(explicit[4].startswith(baseline[4]))
            self.assertNotEqual(baseline[4], explicit[4])
            self.assertEqual(set(explicit[2]), {"goals"})
            self.assertTrue(all(set(goal) == {"id", "text", "spans"} for goal in explicit[2]["goals"]))


if __name__ == "__main__":
    unittest.main()

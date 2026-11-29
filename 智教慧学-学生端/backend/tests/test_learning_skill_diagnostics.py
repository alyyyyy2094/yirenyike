import unittest

from app.services.learning_interactive_examples import comparison, exercise, spoken_change
from app.services.learning_skill_diagnostics import course_topics, observation, resolve_skill, skill_for, summarize
from app.services.teaching_runtime.p4 import course_checkpoints, pilot, practice_selection


class SkillDiagnosticsTests(unittest.TestCase):
    def test_all_registered_course_targets_generate_server_gradeable_questions(self):
        topics = course_topics()
        self.assertEqual(len(topics), 94)
        self.assertEqual(len({row["id"] for row in topics}), 94)
        for row in topics:
            with self.subTest(topic=row["id"]):
                skill = resolve_skill(row["id"])
                question = course_checkpoints.select_external_question(skill.topic, "", "", set())
                self.assertIsNotNone(question)
                self.assertEqual(question.answer(",".join(pilot.expected(question))), pilot.expected(question))
                self.assertIsNotNone(skill_for(question.topic, question.field))

    def test_verified_alternate_rule_support_retains_refutation_and_deduplicates(self):
        skill = resolve_skill("queue.full")
        target = practice_selection.NextPractice(skill.topic, skill.form, "")
        question = practice_selection.select(target, set())
        self.assertTrue(question.misconception_answers)
        self.assertNotIn(",".join(pilot.expected(question)), question.misconception_answers)
        failed = observation(skill, correct=False, assisted=False, rule_version=question.rule_version,
                             shape=question.shape, matched=True)
        correct = observation(skill, correct=True, assisted=False, rule_version=question.rule_version,
                              shape="new-case")
        supported = {**failed, "ref": "turn:1"}
        one_time = {**failed, "ref": "turn:3", "matches": []}
        rows = summarize([supported, supported, one_time, {**correct, "ref": "turn:2"}])
        self.assertEqual(rows[0]["hypothesis"]["support"], ["turn:1"])
        self.assertEqual(rows[0]["hypothesis"]["counter"], ["turn:2"])
        self.assertEqual(rows[0]["wrong_shapes"], 1)
        self.assertEqual(rows[0]["count"], 3)

    def test_same_bfs_can_be_reordered_or_turned_into_operation_practice(self):
        base = {"algorithm": "bfs", "edges": [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")], "start": "A"}
        changes = spoken_change("把 A 的邻接顺序改为 C、B，做对照", base)
        result = comparison(base, changes)
        self.assertEqual(result["first"], 2)
        self.assertEqual(result["before"]["steps"][1]["queue"], ["B", "C"])
        self.assertEqual(result["after"]["steps"][1]["queue"], ["C", "B"])
        self.assertEqual(exercise(base, "operation")["expected"], ["A"])
        self.assertEqual(exercise(base, "order")["expected"], ["4", "1", "2", "3"])
        self.assertEqual(exercise(base, "fault")["expected"], ["A"])
        self.assertEqual(len(spoken_change("删除边 C-D 对照", base)["edges"]), 3)

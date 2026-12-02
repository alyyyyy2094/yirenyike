import unittest

from app.services.learning_interactive_examples import (
    available_forms,
    comparison,
    exercise,
    spoken_change,
)
from app.services.learning_micro_topic_drills import public_micro_topic_drills
from app.services.learning_micro_topics import MICRO_TOPICS
from app.services.learning_reviewed_questions import by_section, practice_variants
from app.services.learning_skill_diagnostics import (
    course_topics,
    observation,
    resolve_skill,
    skill_for,
    summarize,
    topic_diagnostics,
)
from app.services.teaching_runtime.p4 import (
    course_checkpoints,
    pilot,
    practice_selection,
)

BFS_BASE = {"algorithm": "bfs", "edges": [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")], "start": "A"}
QUEUE_BASE = {"algorithm": "circular_queue", "capacity": 3, "operations": [1, 2, 3, 4]}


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

    def test_all_47_sections_have_a_gradable_checkpoint(self):
        sections = sorted(key for key in course_checkpoints.course_registry()[0]
                          if key.startswith("section:"))
        self.assertEqual(len(sections), 47)
        for key in sections:
            with self.subTest(section=key):
                question = course_checkpoints.select_external_question(key, "", "", set())
                self.assertIsNotNone(question, key)
                self.assertTrue(question.answer_fields or question.choices, key)
                self.assertLessEqual(len(question.field), 40, key)
                self.assertTrue(question.key, key)
                self.assertEqual(question.answer(",".join(map(str, pilot.expected(question)))),
                                 pilot.expected(question), key)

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
        changes = spoken_change("把 A 的邻接顺序改为 C、B，做对照", BFS_BASE)
        result = comparison(BFS_BASE, changes)
        self.assertEqual(result["first"], 2)
        self.assertEqual(result["before"]["steps"][1]["queue"], ["B", "C"])
        self.assertEqual(result["after"]["steps"][1]["queue"], ["C", "B"])
        self.assertEqual(exercise(BFS_BASE, "operation")["expected"], ["A"])
        self.assertEqual([item["label"] for item in exercise(BFS_BASE, "operation")["choices"]],
                         ["A", "B", "C", "D"])
        self.assertEqual(exercise(BFS_BASE, "order")["expected"], ["4", "1", "2", "3"])
        self.assertEqual(len(spoken_change("删除边 C-D 对照", BFS_BASE)["edges"]), 3)
        self.assertEqual(result["practice_forms"], ["operation", "state", "fault", "order"])

    def test_step_practice_uses_real_operation_and_known_misconception(self):
        fault = exercise(BFS_BASE, "fault")
        self.assertEqual(fault["expected"], ["D"])
        self.assertEqual(fault["alternative"], ["D", "D"])
        self.assertEqual(fault["skill_id"], "bfs.discovery")
        self.assertIn("第 4 步", fault["prompt"])

        operation = exercise(QUEUE_BASE, "operation")
        self.assertEqual(operation["expected"], ["入队"])
        self.assertEqual(operation["field"], "操作类型")
        self.assertEqual(operation["prompt"].splitlines()[-1], "执行第 4 步时，这次操作是入队还是出队？")

        state = exercise(QUEUE_BASE, "state")
        self.assertEqual(state["expected"], ["0", "0", "3"])
        self.assertEqual(state["alternative"], ["0", "1", "4"])
        self.assertEqual(state["skill_id"], "queue.full")

        queue_fault = exercise(QUEUE_BASE, "fault")
        self.assertEqual(queue_fault["expected"], ["0", "0", "3"])
        self.assertEqual(queue_fault["alternative"], ["0", "1", "4"])
        self.assertEqual(queue_fault["skill_id"], "queue.full")
        self.assertIn("count=4", queue_fault["prompt"])

    def test_available_forms_only_lists_gradable_practice(self):
        self.assertEqual(available_forms(BFS_BASE), ["operation", "state", "fault", "order"])
        self.assertEqual(available_forms(QUEUE_BASE), ["operation", "state", "fault", "order"])
        self.assertEqual(available_forms({"algorithm": "huffman", "weights": [1, 2, 3]}), ["order"])

    def test_micro_topic_drills_use_the_topic_method(self):
        drills = {row["id"]: row for row in public_micro_topic_drills()}
        self.assertEqual(set(drills), {topic.id for topic in MICRO_TOPICS})
        for row in drills.values():
            self.assertTrue(row["can_verify"], row["id"])
            self.assertTrue(row["question_ids"], row["id"])

        bfs_ids = {row.question_id for row in by_section()["6.3"]
                   if (row.source.get("instance") or {}).get("method") == "bfs"}
        self.assertTrue(set(drills["bfs.discovery"]["question_ids"]) <= bfs_ids)
        self.assertTrue(bfs_ids)

        quick_ids = {row.question_id for row in practice_variants("8.3", "quick_partition")}
        self.assertTrue(set(drills["quick_partition.equal"]["question_ids"]) <= quick_ids)
        self.assertNotIn("p6.8.3.section.182bdb62d2", drills["quick_partition.equal"]["question_ids"])

    def test_spoken_change_ignores_fields_that_do_not_belong_to_the_example(self):
        self.assertEqual(spoken_change("把容量改成 4 对比", BFS_BASE), {})
        self.assertEqual(spoken_change("把起点改成 C 对比", QUEUE_BASE), {})
        self.assertEqual(spoken_change("把容量改成 4 对比", QUEUE_BASE), {"capacity": 4})
        self.assertEqual(spoken_change("把起点改成 C 对比", BFS_BASE), {"start": "C"})

    def test_multi_candidate_rules_keep_each_supported_cause(self):
        skill = resolve_skill("queue.full")
        self.assertEqual([item.id for item in skill.all_candidates],
                         ["queue.updates_when_full", "queue.full_rear_only"])
        row = observation(skill, correct=False, assisted=False, rule_version="v1", shape="case-a",
                          matched_candidates=("queue.updates_when_full", "queue.full_rear_only"))
        summary = summarize([{**row, "ref": "turn:1"}])[0]
        self.assertEqual(summary["matched_candidates"],
                         ["queue.updates_when_full", "queue.full_rear_only"])
        self.assertEqual([item["id"] for item in summary["candidates"]],
                         ["queue.updates_when_full", "queue.full_rear_only"])
        self.assertEqual(summary["candidates"][0]["support"], ["turn:1"])
        self.assertEqual(summary["candidates"][1]["support"], ["turn:1"])

    def test_multiple_candidate_causes_choose_discriminating_field(self):
        from app.services.teaching_runtime.p4.practice import PracticeMixin

        question = practice_selection.select(
            practice_selection.NextPractice("circular_queue", "full_rejection", ""), set())
        wait = pilot.PilotWait(case_id="case", mode="fixed", question=question,
                               stage="practice", focus="full_rejection", standalone=True)
        target = PracticeMixin()._next_practice_target(
            {"checkpoint_pilot": wait.model_dump()},
            {"correct": False, "diagnostic": {
                "skill_id": "queue.full",
                "matches": ["queue.updates_when_full", "queue.full_rear_only"],
            }},
            [],
        )
        self.assertEqual(target.method, "circular_queue")
        self.assertEqual(target.field, "count")
        self.assertIn("先用一道短题区分", target.reason)
        next_question = practice_selection.select(target, set())
        self.assertEqual(next_question.answer_fields, ["count"])

    def test_new_bfs_and_queue_rules_generate_selectable_questions(self):
        self.assertEqual(len(topic_diagnostics()), 51)
        for skill_id in ("bfs.front", "bfs.order", "queue.state_update"):
            skill = resolve_skill(skill_id)
            self.assertIsNotNone(skill)
            self.assertGreaterEqual(len(skill.all_candidates), 2)

        for skill_id in (
            "dfs.discovery", "dijkstra.relax", "floyd.round", "inorder.order",
            "prim.selection", "critical_path.ve_vl", "huffman_code.prefix",
        ):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertGreaterEqual(len(skill.all_candidates), 2)
                target = practice_selection.next_practice(
                    skill.topic, skill.form, "", {"correct": False}, set(),
                )
                self.assertIsNotNone(practice_selection.select(target, set()))

        for skill_id in ("heap_sort.sift", "merge_sort.pass", "radix_sort.digit"):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertTrue(skill.form.startswith("scenario_"))
                self.assertGreaterEqual(len(skill.all_candidates), 2)

        for skill_id in ("hash_chain.collision", "hash_quadratic.path", "hash_double.step", "hash_rehash.resize"):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertEqual(skill.form, "scenario_state")
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in ("avl_rotate.balance", "doubly_insert.pointers", "doubly_delete.pointers", "doubly_links.pointers"):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertTrue(skill.form.startswith("scenario_"))
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in ("shell_sort.gap", "binary_insert.position"):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertEqual(skill.form, "scenario_operation")
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in ("btree_insert.split", "bplus_insert.split"):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertEqual(skill.form, "scenario_operation")
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in ("preorder.order", "postorder.order", "levelorder.order"):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertEqual(skill.form, "scenario_state")
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in (
            "preorder_iterative.stack", "inorder_iterative.stack",
            "postorder_iterative.flag", "threaded_inorder.successor",
        ):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertTrue(skill.form.startswith("scenario_"))
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in (
            "floyd_each.matrix", "bracket_match.stack", "expression_eval.stack",
            "number_base_out.remainder", "number_base_in.weight",
        ):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertEqual(skill.form, "scenario_state")
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in (
            "sparse_triple.entry", "sparse_cross.links", "multiway_merge.source",
            "replacement_selection.run", "loser_tree.compare",
        ):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertEqual(skill.form, "scenario_state")
                self.assertGreaterEqual(len(skill.all_candidates), 3)

        for skill_id in (
            "huffman_decode.code", "tree.forest.traversal.order",
            "graph.bfs.unweighted_shortest_path.layer",
            "bfs.front", "bfs.order", "queue.full", "queue.empty", "queue.state_update",
        ):
            with self.subTest(skill_id=skill_id):
                skill = resolve_skill(skill_id)
                self.assertIsNotNone(skill)
                self.assertGreaterEqual(len(skill.all_candidates), 2)

        next_vertex = practice_selection.select(
            practice_selection.NextPractice("bfs", "next_vertex", ""), set())
        self.assertIsNotNone(next_vertex)
        self.assertTrue(next_vertex.candidate_answers)
        self.assertLessEqual(set(next_vertex.candidate_answers), set(next_vertex.choices))

        visit_order = practice_selection.select(
            practice_selection.NextPractice("bfs", "visit_order", ""), set())
        self.assertIsNotNone(visit_order)
        self.assertTrue(visit_order.candidate_answers)

        for field in ("front", "count", "rear"):
            with self.subTest(field=field):
                question = practice_selection.select(
                    practice_selection.NextPractice("circular_queue", "queue_trace", "", field=field), set())
                self.assertIsNotNone(question)
                self.assertEqual(question.field, "queue_trace")
                self.assertEqual(question.answer_fields, [field])
                self.assertTrue(question.candidate_answers)
                self.assertNotIn(question.key, question.candidate_answers)

        full = practice_selection.select(
            practice_selection.NextPractice("circular_queue", "full_rejection", ""), set())
        self.assertGreaterEqual(len(full.candidate_answers), 2)
        self.assertIn("queue.updates_when_full", full.candidate_answers.values())
        self.assertIn("queue.full_rear_only", full.candidate_answers.values())
        self.assertNotIn(full.key, full.candidate_answers)

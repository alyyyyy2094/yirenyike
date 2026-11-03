"""可信后端投影到规划契约的边界测试；数据均为合成，不查询业务库。"""
from dataclasses import replace
import asyncio
import sqlite3
from types import SimpleNamespace
import unittest

from pydantic import ValidationError

from learning_agent.adapters.backend_rows import (
    BackendRows, CourseRow, ExerciseRow, GraphRow, HistoryRows, PreferenceRow,
    QuestionRow, ResourceMetadata, ScopeBinding, project_material, project_row,
)
from learning_agent.adapters.planning import PlanningInputAdapter
from learning_agent.contracts import INORDER_SCOPE
from learning_agent.planner import PlanningAgent
from learning_agent.shared import Goal, ProposalBasis, RoleRejected, TrustedContext


def fixture():
    context = TrustedContext(
        student_id="101", course_id="10", command_request_id="fixture:command", learning_run_id=None,
        task_version=0, goal_version=1, snapshot_version=3, evidence_version=4, catalog_version=5,
        trace_id="fixture:trace",
    )
    basis = ProposalBasis(**{name: getattr(context, name) for name in ProposalBasis.model_fields})
    goal = Goal(text="独立完成二叉树中序遍历", scope=INORDER_SCOPE, scope_confirmed=True)
    questions = [QuestionRow(question_id=key, course_id=10, kg_id=20, kg_node_uid="fixture:node", is_public=True) for key in (11, 12, 13)]
    metadata = [ResourceMetadata(
        source_kind="question", source_id=key, scope=INORDER_SCOPE, resource_version="fixture:revision-1",
        reviewed=True, allowed_modes=["practice"] if key == 11 else ["independent_check"],
        tree_shape_id=f"fixture:shape-{key}", estimated_minutes=5,
    ) for key in (11, 12, 13)]
    metadata.append(ResourceMetadata(source_kind="source_document", source_id=21, scope=INORDER_SCOPE,
                                     resource_version="fixture:revision-1", reviewed=True, allowed_modes=["learn"], estimated_minutes=5))
    rows = BackendRows(
        based_on=basis, course=CourseRow(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
        graph=GraphRow(id=20, status="completed", is_public=True), preference=PreferenceRow(stu_id=101, personalization=False),
        history=HistoryRows(student_id=101, course_id=10, coverage="complete", help_history_complete=True,
                            records=[ExerciseRow(do_id=1, question_id=11, stu_id=101, course_id=10, assisted=True)]),
        binding=ScopeBinding(scope=INORDER_SCOPE, kg_id=20, node_uids=["fixture:node"]),
        questions=questions, materials=[project_material(dict(id=21, kg_graph_id=20, is_public=True, content="合成教材内容"))],
        metadata=metadata,
    )
    return goal, context, rows


class InputAdapterTests(unittest.TestCase):
    def setUp(self):
        self.goal, self.context, self.rows = fixture()
        self.adapter = PlanningInputAdapter()

    def changed(self, mutate):
        data = self.rows.model_dump()
        mutate(data)
        return BackendRows.model_validate(data)

    def codes(self, result):
        return {gap.code for gap in result.gaps}

    def reject(self, code, rows=None, context=None):
        with self.assertRaises(RoleRejected) as caught:
            self.adapter.adapt(self.goal, context or self.context, rows or self.rows)
        self.assertEqual(caught.exception.code, code)

    def test_complete_trusted_input_feeds_existing_planner(self):
        result = self.adapter.adapt(self.goal, self.context, self.rows)
        self.assertEqual(result.status, "ready")
        request = result.planning_input
        self.assertEqual(request.learner_snapshot.seen_resource_ids, ["backend:question:11"])
        self.assertEqual(request.learner_snapshot.assisted_resource_ids, ["backend:question:11"])
        self.assertFalse(request.learner_snapshot.personalization_enabled)
        self.assertEqual(PlanningAgent().plan(request, self.context).status, "proposed")
        self.assertEqual(self.rows.history.records[0].assisted, True)

    def test_source_port_receives_only_trusted_context_and_reads_once(self):
        calls = []
        rows = self.rows
        class Source:
            async def read(self, context):
                calls.append(context)
                return rows
        result = asyncio.run(self.adapter.from_source(self.goal, self.context, Source()))
        self.assertEqual(calls, [self.context])
        self.assertEqual(result.status, "ready")

    def test_projection_strips_answers_and_personal_fields(self):
        data = dict(question_id=11, course_id=10, kg_id=20, kg_node_uid="fixture:node", is_public=True,
                    question_answer="保密答案", stu_email="保密邮箱", owner_id=None)
        for row in (data, SimpleNamespace(**data)):
            projected = project_row(QuestionRow, row)
            self.assertNotIn("question_answer", projected.model_dump())
            self.assertNotIn("stu_email", projected.model_dump())
        with self.assertRaises(ValidationError):
            project_row(QuestionRow, {"question_id": 1, "course_id": 10})

    def test_projection_handles_real_in_memory_sql_query_mappings(self):
        with sqlite3.connect(":memory:") as db:
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE records (do_id INTEGER, question_id INTEGER, stu_id INTEGER, course_id INTEGER, assisted INTEGER)")
            db.execute("INSERT INTO records VALUES (1, 11, 101, 10, NULL)")
            row = dict(db.execute("SELECT * FROM records WHERE stu_id = ? AND course_id = ?", (101, 10)).fetchone())
            record = project_row(ExerciseRow, row)
        self.assertIsNone(record.assisted)
        self.assertEqual(record.stu_id, 101)

    def test_strict_projection_rejects_boolean_database_id_and_unknown_fields(self):
        with self.assertRaises(ValidationError):
            QuestionRow(question_id=True, course_id=10, is_public=True)
        with self.assertRaises(ValidationError):
            QuestionRow(question_id=1, course_id=10, is_public=True, question_answer="不能携带")

    def test_foreign_subject_course_and_preference_are_rejected(self):
        for mutate in (lambda d: d["history"].update(student_id=102), lambda d: d["course"].update(course_id=99),
                       lambda d: d["preference"].update(stu_id=102)):
            self.reject("SCOPE_DENIED", self.changed(mutate))

    def test_private_course_graph_question_and_material_are_rejected(self):
        for mutate in (lambda d: d["course"].update(is_public=False, owner_id=102),
                       lambda d: d["graph"].update(is_public=False, owner_id=102),
                       lambda d: d["questions"][0].update(is_public=False, owner_id=102),
                       lambda d: d["materials"][0].update(is_public=False, owner_id=102)):
            self.reject("RESOURCE_DENIED", self.changed(mutate))

    def test_private_own_resources_are_mapped_to_current_owner(self):
        rows = self.changed(lambda d: d["questions"][0].update(is_public=False, owner_id=101))
        candidate = self.adapter.adapt(self.goal, self.context, rows).planning_input.candidates[0]
        self.assertEqual((candidate.visibility, candidate.owner_id), ("private", "101"))

    def test_graph_course_and_resource_scope_cannot_be_switched(self):
        self.reject("GRAPH_MISMATCH", self.changed(lambda d: d["graph"].update(id=99)))
        self.reject("RESOURCE_DENIED", self.changed(lambda d: d["questions"][0].update(course_id=99)))
        self.reject("RESOURCE_DENIED", self.changed(lambda d: d["materials"][0].update(kg_graph_id=99)))
        self.reject("COURSE_DENIED", self.changed(lambda d: d["course"].update(course_name="其他学科")))

    def test_foreign_historical_records_are_rejected(self):
        self.reject("EVIDENCE_SCOPE_DENIED", self.changed(lambda d: d["history"]["records"][0].update(stu_id=102)))
        self.reject("EVIDENCE_SCOPE_DENIED", self.changed(lambda d: d["history"]["records"][0].update(course_id=99)))

    def test_missing_versions_or_graph_block_instead_of_inventing_defaults(self):
        for mutate, code in ((lambda d: d.update(based_on=None), "VERSIONS_UNAVAILABLE"),
                             (lambda d: d.update(graph=None), "GRAPH_UNAVAILABLE"),
                             (lambda d: d["graph"].update(status="processing"), "GRAPH_UNAVAILABLE")):
            result = self.adapter.adapt(self.goal, self.context, self.changed(mutate))
            self.assertEqual(result.status, "blocked")
            self.assertIsNone(result.planning_input)
            self.assertIn(code, self.codes(result))

    def test_five_stale_versions_are_rejected(self):
        for name in ("task_version", "goal_version", "snapshot_version", "evidence_version", "catalog_version"):
            self.reject("STALE_CONTEXT", context=replace(self.context, **{name: getattr(self.context, name) + 1}))

    def test_incomplete_exposure_or_help_history_cannot_prove_new_questions(self):
        for coverage in ("submissions_only", "partial", "complete"):
            rows = self.changed(lambda d: d["history"].update(coverage=coverage, help_history_complete=False))
            result = self.adapter.adapt(self.goal, self.context, rows)
            if coverage != "complete":
                self.assertIn("EXPOSURE_HISTORY_INCOMPLETE", self.codes(result))
            self.assertIn("ASSISTANCE_HISTORY_PARTIAL", self.codes(result))
            self.assertTrue(all("independent_check" not in item.allowed_modes for item in result.planning_input.candidates))
            self.assertEqual(PlanningAgent().plan(result.planning_input, self.context).status, "needs_resources")

    def test_latest_unassisted_record_still_marks_resource_seen(self):
        rows = self.changed(lambda d: (d["history"].update(coverage="submissions_only", help_history_complete=False),
                                       d["history"]["records"][0].update(assisted=False)))
        result = self.adapter.adapt(self.goal, self.context, rows)
        self.assertIn("backend:question:11", result.planning_input.learner_snapshot.seen_resource_ids)
        self.assertIn("ASSISTANCE_HISTORY_PARTIAL", self.codes(result))

    def test_help_and_exposure_without_submission_also_exclude_verification(self):
        rows = self.changed(lambda d: d["history"].update(exposed_question_ids=[12], helped_question_ids=[13]))
        result = self.adapter.adapt(self.goal, self.context, rows)
        self.assertTrue({"backend:question:12", "backend:question:13"}.issubset(result.planning_input.learner_snapshot.seen_resource_ids))
        self.assertEqual(PlanningAgent().plan(result.planning_input, self.context).status, "needs_resources")

    def test_old_null_course_record_only_excludes_seen_resource(self):
        rows = self.changed(lambda d: d["history"]["records"][0].update(course_id=None, assisted=None))
        result = self.adapter.adapt(self.goal, self.context, rows)
        self.assertIn("LEGACY_RECORD_SCOPE_UNKNOWN", self.codes(result))
        self.assertIn("backend:question:11", result.planning_input.learner_snapshot.seen_resource_ids)

    def test_missing_or_unreviewed_metadata_excludes_resource(self):
        for mutate, code in ((lambda d: d.update(metadata=[]), "RESOURCE_METADATA_MISSING"),
                             (lambda d: d["metadata"][0].update(resource_version=None), "RESOURCE_METADATA_INCOMPLETE"),
                             (lambda d: d["metadata"][0].update(reviewed=None, allowed_modes=None, estimated_minutes=None), "RESOURCE_METADATA_INCOMPLETE"),
                             (lambda d: d["metadata"][0].update(reviewed=False), "RESOURCE_NOT_REVIEWED")):
            result = self.adapter.adapt(self.goal, self.context, self.changed(mutate))
            self.assertIn(code, self.codes(result))
            self.assertNotIn("backend:question:11", [item.resource_id for item in result.planning_input.candidates])

    def test_missing_scope_binding_or_node_uid_cannot_be_replaced_by_name(self):
        no_binding = self.adapter.adapt(self.goal, self.context, self.changed(lambda d: d.update(binding=None)))
        self.assertEqual(no_binding.planning_input.candidates, [])
        self.assertIn("SCOPE_BINDING_UNAVAILABLE", self.codes(no_binding))
        result = self.adapter.adapt(self.goal, self.context, self.changed(lambda d: d["questions"][1].update(kg_node_uid=None)))
        self.assertIn("QUESTION_IDENTITY_UNVERIFIED", self.codes(result))
        self.assertNotIn("backend:question:12", [item.resource_id for item in result.planning_input.candidates])

    def test_missing_tree_shape_cannot_be_guessed_from_different_question_ids(self):
        result = self.adapter.adapt(self.goal, self.context, self.changed(lambda d: d["metadata"][1].update(tree_shape_id=None)))
        self.assertIn("INDEPENDENT_CHECK_UNVERIFIED", self.codes(result))
        self.assertEqual(PlanningAgent().plan(result.planning_input, self.context).status, "needs_resources")

    def test_inconsistent_or_duplicate_activity_permissions_are_rejected(self):
        self.reject("DUPLICATE_MODE", self.changed(lambda d: d["metadata"][0].update(allowed_modes=["practice", "practice"])))
        self.reject("ACTIVITY_DENIED", self.changed(lambda d: d["metadata"][3].update(allowed_modes=["practice"])))

    def test_binary_or_empty_material_does_not_become_learning_content(self):
        for content in (None, "   "):
            material = project_material(dict(id=21, kg_graph_id=20, is_public=True, content=content))
            result = self.adapter.adapt(self.goal, self.context, self.changed(lambda d: d.update(materials=[material.model_dump()])))
            self.assertIn("MATERIAL_CONTENT_UNAVAILABLE", self.codes(result))

    def test_missing_preference_disables_optional_personalization(self):
        result = self.adapter.adapt(self.goal, self.context, self.changed(lambda d: d.update(preference=None)))
        self.assertFalse(result.planning_input.learner_snapshot.personalization_enabled)
        self.assertIn("PREFERENCE_UNAVAILABLE", self.codes(result))

    def test_duplicate_or_unknown_metadata_is_rejected(self):
        for mutate in (lambda d: d["questions"].append(d["questions"][0]),
                       lambda d: d["metadata"].append(d["metadata"][0]),
                       lambda d: d["metadata"][0].update(source_id=999)):
            with self.assertRaises(ValidationError):
                self.changed(mutate)

    def test_overflow_is_blocked_without_truncating_history(self):
        rows = self.changed(lambda d: d["history"].update(exposed_question_ids=list(range(100, 1100))))
        result = self.adapter.adapt(self.goal, self.context, rows)
        self.assertEqual(result.status, "blocked")
        self.assertIn("HISTORY_TOO_LARGE", self.codes(result))

    def test_unavailable_history_never_enables_new_question_verification(self):
        rows = self.changed(lambda d: d["history"].update(coverage="unavailable", records=[], help_history_complete=False))
        result = self.adapter.adapt(self.goal, self.context, rows)
        self.assertFalse(result.planning_input.learner_snapshot.history_available)
        self.assertTrue(all("independent_check" not in item.allowed_modes for item in result.planning_input.candidates))


if __name__ == "__main__":
    unittest.main()

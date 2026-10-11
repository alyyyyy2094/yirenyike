"""主线新增学习载体的当前图/UID隔离：真实内存SQL，图与模型为显式替身。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery, StudentCourseMastery
from app.models.question import Question
from app.models.operation import OperationQuestion, OperationRecord
from app.models.plan import LearningPlan, PlanItem
from app.models.consolidation import ReviewItem, ReviewGradeLog
from app.models.document_chunk import DocumentChunkRow
from app.services.practice_service import PracticeService
from app.services.coverage_service import CoverageService
from app.services.operation_service import OperationService
from app.services.plan_service import PlanService
from app.services.insights_service import _correct
from app.services.consolidation_service import ReviewService
from test_review_cards import make_db


class NewIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (Course, KgGraph, StudentKnowledgeMastery, StudentCourseMastery,
                      Question, OperationQuestion, OperationRecord, LearningPlan, PlanItem,
                      ReviewItem, ReviewGradeLog, DocumentChunkRow):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        self.session.add(KgGraph(id=7, graph_name="scope", original_filename="test.md"))
        self.session.commit()
        self.data = {"nodes": [{"id": "c", "name": "第1章", "type": "Chapter"},
                              {"id": "s", "name": "栈", "uid": "stack", "description": "栈描述"}],
                     "edges": [{"source": "c", "target": "s", "relationship_name": "包含"}]}
        graph = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                      AsyncMock(side_effect=lambda _: self.data))
        graph.start()
        self.addCleanup(graph.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def item(self, **kw):
        return SimpleNamespace(**{**dict(question_description="栈题", question_answer="A",
            question_type="single_choice", question_options=["A. 对", "B. 错"],
            question_explanation="说明", question_difficulty=2, kg_node_name="栈"), **kw})

    async def test_ingest_rejects_unknown_stale_graph_and_uid(self):
        svc = PracticeService()
        for item in (self.item(kg_node_name="假节点"), self.item(kg_id=8), self.item(kg_node_uid="new")):
            self.assertEqual((await svc.ingest_questions(self.db, [item], 1))["ingested"], 0)
        self.assertEqual(self.session.query(Question).count(), 0)
        self.assertEqual((await svc.ingest_questions(self.db, [self.item()], 1))["ingested"], 1)
        self.assertEqual(self.session.query(Question).one().kg_node_uid, "stack")

    async def test_unavailable_graph_never_ingests(self):
        self.data = None
        with self.assertRaises(RuntimeError):
            await PracticeService().ingest_questions(self.db, [self.item()], 1)
        self.assertEqual(self.session.query(Question).count(), 0)

    async def test_coverage_ignores_old_graph_uid_and_zero_answers(self):
        self.session.add(Question(course_id=1, kg_id=8, kg_node_name="栈", question_description="旧题",
            question_answer="A", question_type="single_choice", question_difficulty=1))
        row = StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=7, kg_node_name="栈",
                                     kg_node_uid="conflict", kg_degree=5, answered_count=2)
        self.session.add(row)
        self.session.commit()
        svc = CoverageService()
        for graph, uid, count in [(7, "conflict", 2), (8, "stack", 2), (7, "stack", 0)]:
            row.kg_id, row.kg_node_uid, row.answered_count = graph, uid, count
            self.session.commit()
            result = await svc.coverage(1, 1, self.db)
            self.assertEqual(result["summary"]["uncovered"], 1)
            self.assertIsNone(result["priority_gaps"][0]["mastery"])

    async def test_plan_uid_recreation_and_generation_rebind(self):
        svc = PlanService()
        subjects = [{"status": "ok", "course_id": 1, "plan": {
            "plan_items": [{"node": "栈", "target_mastery": .8}]}}]
        await svc.save_generated(1, subjects, self.db)
        self.session.add(StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=7,
            kg_node_name="栈", kg_node_uid="replacement", kg_degree=5, answered_count=1))
        self.session.commit()
        self.data["nodes"][1]["uid"] = "replacement"
        self.assertIsNone((await svc.get_current(1, self.db))["plans"][0]["items"][0]["live_mastery"])
        self.assertEqual(await svc.check_and_complete(1, 1, "栈", self.db), 0)
        self.assertEqual(await svc.pending_nodes(1, self.db), [])
        self.assertEqual((await svc.save_generated(1, subjects, self.db, expected_graph_ids={1:8}))["plans_saved"], 0)
        self.assertEqual(self.session.query(LearningPlan).count(), 1)
        self.assertEqual((await svc.save_generated(1, subjects, self.db,
            expected_node_uids={1:{"栈":"stack"}}))["plans_saved"], 0)

    async def test_operation_stale_anchor_does_not_write_mastery(self):
        self.session.add(OperationQuestion(id=1, course_id=1, structure_type="stack", title="入栈",
            initial_state={"type":"stack", "slots":[None], "top":-1,
                           "_learning_identity":{"kg_id":8,"uid":"stack"}},
            expected_ops=[{"op":"push","value":"A"}], kg_node_name="栈", enabled=True))
        self.session.commit()
        result = await OperationService().submit(1, 1, [{"op":"pop"},{"op":"push","value":"A"}], self.db)
        self.assertTrue(result["is_correct"])
        self.assertFalse(result["mastery_recorded"])
        self.assertEqual(result["stuck_candidates"], [])
        self.assertEqual(self.session.query(StudentKnowledgeMastery).count(), 0)

    async def test_flashcard_uid_conflict_preserves_snapshot(self):
        svc = ReviewService()
        with patch.object(svc, "_fetch_graph_nodes", AsyncMock(return_value={"栈":"栈描述"})):
            await svc.generate_cards(1, self.db, ["栈"], "scope")
            self.data["nodes"][1]["uid"] = "replacement"
            result = await svc.generate_cards(1, self.db, ["栈"], "scope")
        self.assertEqual(result["skipped"][0]["reason"], "identity_conflict")
        self.assertEqual(self.session.query(ReviewItem).one().card_meta["identity"]["uid"], "stack")

    async def test_operation_failure_rolls_back_record(self):
        self.session.add(OperationQuestion(id=1, course_id=1, structure_type="stack", title="入栈",
            initial_state={"type":"stack", "slots":[None], "top":-1,
                           "_learning_identity":{"kg_id":7,"uid":"stack"}},
            expected_ops=[{"op":"push","value":"A"}], kg_node_name="栈", enabled=True))
        self.session.commit()
        with patch("app.services.mastery_service.MasteryService.update_knowledge_mastery",
                   AsyncMock(side_effect=RuntimeError("账本故障"))):
            with self.assertRaises(RuntimeError):
                await OperationService().submit(1, 1, [{"op":"push","value":"A"}], self.db)
        self.assertEqual(self.session.query(OperationRecord).count(), 0)
        self.assertEqual(self.db.commit.await_count, 0)

    async def test_operation_never_mixes_old_mastery(self):
        self.session.add(OperationQuestion(id=1, course_id=1, structure_type="stack", title="入栈",
            initial_state={"type":"stack", "slots":[None], "top":-1,
                           "_learning_identity":{"kg_id":7,"uid":"stack"}},
            expected_ops=[{"op":"push","value":"A"}], kg_node_name="栈", enabled=True))
        self.session.add(StudentKnowledgeMastery(stu_id=1, course_id=1, kg_id=8,
            kg_node_name="栈", kg_node_uid="stack", kg_degree=1, answered_count=2))
        self.session.commit()
        result = await OperationService().submit(1, 1, [{"op":"push","value":"A"}], self.db)
        self.assertFalse(result["mastery_recorded"])
        row = self.session.query(StudentKnowledgeMastery).one()
        self.assertEqual((row.kg_id, row.kg_degree, row.answered_count), (8, 1, 2))

    def test_weekly_numeric_grading_boundaries(self):
        for score, expected in [(5.9, False), (6, True), (10, True), (11, False),
                                (float("nan"), False), (float("inf"), False), (True, False)]:
            self.assertEqual(_correct(SimpleNamespace(do_isTrue=None, do_score=score)), expected)

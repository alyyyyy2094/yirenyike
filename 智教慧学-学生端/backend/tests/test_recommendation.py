"""推荐真实SQL与API契约回归；不连接业务库或模型。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
import test_mastery_batch  # noqa: F401  复用测试专用配置
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models import Course, Question, ExerciseRecord, StudentKnowledgeMastery
from app.services.recommendation_service import RecommendationService
from app.schemas.recommendation import RecommendationResponse


class RecommendationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (Course, Question, ExerciseRecord, StudentKnowledgeMastery):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.session.add_all([Course(is_public=True, course_id=9, course_name="数据结构", kg_id=12),
                              Course(is_public=True, course_id=10, course_name="非目标课程", kg_id=14)])
        self.session.add_all([self.question(101, "栈", 3), self.question(102, "栈", 1),
                              self.question(103, "队列", 1), self.question(201, "栈", 1, 10, 14),
                              self.question(202, "栈", 1, 9, 14)])
        self.session.commit()
        self.db = SimpleNamespace(scalar=AsyncMock(side_effect=self.session.scalar),
                                  execute=AsyncMock(side_effect=self.session.execute), commit=AsyncMock())

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        self.session.close()
        self.engine.dispose()

    @staticmethod
    def question(qid, node, difficulty, course_id=9, kg_id=12, uid="uid"):
        return Question(is_public=True, question_id=qid, course_id=course_id, kg_id=kg_id, kg_node_name=node,
                        kg_node_uid=uid, question_type="single_choice", question_difficulty=difficulty,
                        question_description=f"原创测试题{qid}", question_answer="A",
                        question_options={"A": "甲", "B": "乙"}, question_explanation="测试解析")

    def mastery(self, node, degree, student=7, graph=12, uid="uid", count=1):
        self.session.add(StudentKnowledgeMastery(stu_id=student, course_id=9, kg_id=graph,
                         kg_node_name=node, kg_node_uid=uid, kg_degree=degree,
                         answered_count=count, correct_count=0))
        self.session.commit()

    def record(self, rid, qid, correct=None, score=None, student=7, graph=12, course=9):
        question = self.session.get(Question, qid)
        self.session.add(ExerciseRecord(do_id=rid, question_id=qid, stu_id=student, course_id=course,
                         kg_id=graph, kg_node_name=question.kg_node_name, question_type="single_choice",
                         question_difficulty=1, do_stu_answer="B", do_isTrue=correct, do_score=score))
        self.session.commit()

    async def recommend(self, student=7, excluded=(), course=9):
        result = await RecommendationService().next_question(student, course, list(excluded), self.db)
        self.db.commit.assert_not_awaited()
        return RecommendationResponse.model_validate(result).model_dump()

    async def test_cold_start_safe_payload_and_session_exclusions(self):
        first = await self.recommend()
        self.assertEqual(first["reason_code"], "new_question")
        self.assertIsNone(first["evidence"]["mastery"])
        self.assertEqual(first["question"]["question_id"], 102)
        self.assertNotIn("question_answer", first["question"])
        self.assertNotIn("question_explanation", first["question"])
        second = await self.recommend(excluded=[102])
        self.assertEqual(second["question"]["question_id"], 103)
        self.assertEqual((await self.recommend(excluded=[101, 102, 103]))["reason_code"], "all_excluded")

    async def test_two_students_have_different_weak_recommendations(self):
        self.mastery("队列", 0, student=7)
        self.mastery("栈", 0, student=8)
        a, b = await self.recommend(7), await self.recommend(8)
        self.assertEqual(a["question"]["question_id"], 103)
        self.assertEqual(b["question"]["question_id"], 102)
        self.assertEqual(a["reason_code"], "weak_new")
        self.assertEqual(a["evidence"]["mastery"], 0)

    async def test_wrong_node_new_question_and_weak_priority(self):
        self.record(1, 101, False)
        result = await self.recommend()
        self.assertEqual(result["question"]["question_id"], 102)
        self.assertEqual(result["reason_code"], "mistake_new")
        self.assertEqual(result["evidence"]["current_wrong_question_count"], 1)
        self.assertEqual((await self.recommend(8))["evidence"]["current_wrong_question_count"], 0)
        self.mastery("队列", 0)
        self.assertEqual((await self.recommend())["question"]["question_id"], 103)

    async def test_mastery_rounding_matches_batch_threshold(self):
        self.mastery("队列", 1.49)
        result = await self.recommend(excluded=[101, 102])
        self.assertEqual(result["evidence"]["mastery"], .3)
        self.assertEqual(result["reason_code"], "new_question")

    async def test_no_new_falls_back_to_latest_wrong_not_corrected(self):
        self.record(1, 101, False)
        self.record(2, 102, True)
        self.record(3, 103, True)
        result = await self.recommend()
        self.assertEqual(result["mode"], "retry")
        self.assertEqual(result["question"]["question_id"], 101)
        self.assertEqual((await self.recommend(excluded=[101]))["status"], "exhausted")
        self.record(4, 101, True)
        result = await self.recommend()
        self.assertEqual(result["reason_code"], "completed")
        self.assertIsNone(result["question"])

    async def test_grade_boundary_and_ungraded_not_wrong(self):
        self.record(1, 101, score=5.9)
        self.record(2, 102, score=6)
        self.record(3, 103)
        result = await self.recommend()
        self.assertEqual((result["mode"], result["question"]["question_id"]), ("new", 103))
        self.record(4, 101, score=6)
        self.assertEqual((await self.recommend())["question"]["question_id"], 103)
        self.record(5, 103, True)
        self.assertEqual((await self.recommend())["reason_code"], "completed")

    async def test_ungraded_rows_do_not_exhaust_new_questions(self):
        for rid, qid in enumerate((101, 102, 103), 1):
            self.record(rid, qid)
        result = await self.recommend()
        self.assertEqual((result["mode"], result["question"]["question_id"]), ("new", 102))

    async def test_dashboard_new_question_uses_current_valid_latest_grade(self):
        from app.services.practice_service import PracticeService
        self.db.scalars = AsyncMock(side_effect=self.session.scalars)
        service = PracticeService()
        for rid, qid in enumerate((101, 102, 103), 1):
            self.record(rid, qid, True, graph=14)
        result = await service.get_random_new_question(7, 9, self.db)
        self.assertIsNotNone(result)
        self.assertIn(result.question_id, (101, 102, 103))
        self.assertIsNone(await service.get_random_new_question(7, 9, self.db, allowed_question_ids=[]))
        for rid, qid in enumerate((101, 102, 103), 4):
            self.record(rid, qid, True)
        self.assertIsNone(await service.get_random_new_question(7, 9, self.db))
        self.record(7, 102)
        result = await service.get_random_new_question(7, 9, self.db)
        self.assertEqual(result.question_id, 102)
        self.db.commit.assert_not_awaited()

    async def test_invalid_latest_identity_is_new_without_reviving_old_grade(self):
        self.record(1, 102, False)
        self.record(2, 102, True, graph=14)
        result = await self.recommend(excluded=[101, 103])
        self.assertEqual((result["mode"], result["question"]["question_id"]), ("new", 102))
        self.assertEqual(result["evidence"]["current_wrong_question_count"], 0)
        self.record(3, 102, True, course=10)
        self.assertEqual((await self.recommend(excluded=[101, 103]))["mode"], "new")

    async def test_uid_conflict_old_graph_and_zero_count_not_weak(self):
        for graph, uid, count in [(12, "changed", 1), (14, "uid", 1), (None, "uid", 1), (12, "uid", 0)]:
            self.mastery("队列", 0, graph=graph, uid=uid, count=count)
            result = await self.recommend(excluded=[101, 102])
            self.assertEqual(result["reason_code"], "new_question")
            self.assertIsNone(result["evidence"]["mastery"])
            self.session.delete(self.session.get(StudentKnowledgeMastery, (7, 9, "队列")))
            self.session.commit()

    async def test_course_graph_isolation_and_empty_bank(self):
        self.mastery("栈", 0)
        self.record(1, 101, False, graph=14)
        result = await self.recommend()
        self.assertNotIn(result["question"]["question_id"], (201, 202))
        self.assertEqual(result["evidence"]["current_wrong_question_count"], 0)
        self.session.get(Course, 9).kg_id = 99
        self.session.commit()
        self.assertEqual((await self.recommend())["reason_code"], "no_questions")

    async def test_unbound_course_and_unlinked_question(self):
        self.session.get(Course, 9).kg_id = None
        self.session.add(self.question(301, None, 1, kg_id=None, uid=None))
        self.session.commit()
        self.record(1, 301, False, graph=None)
        result = await self.recommend()
        self.assertEqual(result["reason_code"], "wrong_retry")
        self.assertIsNone(result["question"]["kg_node_name"])
        self.assertEqual(result["evidence"]["current_wrong_question_count"], 0)

    async def test_api_strict_auth_request_and_missing_course(self):
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            path = "/api/practice/recommendation/next"
            self.assertIn((await client.post(path, json={"course_id": 9})).status_code, (401, 403))
            self.assertEqual((await client.post(path, json={"course_id": 9},
                             headers={"Authorization": "Bearer invalid"})).status_code, 401)
            async def user_override():
                return {"id": 7, "user_type": "student"}
            app.dependency_overrides[get_current_user] = user_override
            for body in [{"course_id": 0}, {"course_id": 9, "student_id": 8},
                         {"course_id": 9, "exclude_question_ids": [0]},
                         {"course_id": 9, "exclude_question_ids": [1] * 101}]:
                self.assertEqual((await client.post(path, json=body)).status_code, 422)
            self.assertEqual((await client.post(path, json={"course_id": 999})).status_code, 404)
            self.assertEqual((await client.post(path, json={"course_id": 10})).status_code, 422)
            self.mastery("队列", 0, student=8)
            response = await client.post(path, json={"course_id": 9})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["reason_code"], "new_question")
            self.assertNotIn("question_answer", response.json()["question"])

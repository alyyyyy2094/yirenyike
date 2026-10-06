"""错题汇总真实内存 SQL 与接口回归，不使用本机业务数据。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import test_mastery_batch
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.exercise_record import ExerciseRecord
from app.services.mistake_service import MistakeService
from app.schemas.mistakes import MistakePatternsResponse


class SqlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        ExerciseRecord.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = SimpleNamespace(execute=AsyncMock(side_effect=self.session.execute))

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def add(self, record_id, question, student=7, course=9, graph=12, name="栈", correct=False, score=None, kind="single_choice"):
        self.session.add(ExerciseRecord(do_id=record_id, question_id=question, stu_id=student,
            course_id=course, kg_id=graph, kg_node_name=name, question_type=kind,
            do_stu_answer="测试答案", do_isTrue=correct, do_score=score,
            created_at=datetime(2026, 10, 5, 12)))
        self.session.commit()

    async def test_latest_result_dedup_and_grade_boundary(self):
        self.add(1, 1)
        self.add(2, 1, correct=True)
        self.add(3, 2)
        self.add(4, 2)
        self.add(5, 3, correct=None, score=5.9, kind="Q_A")
        self.add(6, 4, correct=None, score=6, kind="Q_A")
        self.add(7, 5, correct=None, score=None)
        self.add(8, 6, student=8)
        result = await MistakeService().patterns(7, self.db)
        self.assertEqual(result["total_wrong_questions"], 2)
        self.assertEqual(result["items"][0]["question_type_counts"], {"single_choice": 1, "Q_A": 1})
        self.assertIn("2 道", result["items"][0]["summary"])
        MistakePatternsResponse.model_validate(result)

    async def test_course_graph_unlinked_and_limit(self):
        self.add(1, 1)
        self.add(2, 2, course=10)
        self.add(3, 3, graph=13)
        self.add(4, 4, name=None, kind=None)
        all_rows = await MistakeService().patterns(7, self.db, limit=1)
        self.assertEqual(all_rows["total_patterns"], 4)
        self.assertEqual(len(all_rows["items"]), 1)
        filtered = await MistakeService().patterns(7, self.db, course_id=9)
        self.assertEqual(filtered["total_wrong_questions"], 3)
        self.assertTrue(any(item["node_name"] is None for item in filtered["items"]))
        self.assertEqual((await MistakeService().patterns(99, self.db))["items"], [])

    async def test_retake_updates_same_record(self):
        self.add(1, 1)
        self.assertEqual((await MistakeService().patterns(7, self.db))["total_wrong_questions"], 1)
        record = self.session.get(ExerciseRecord, 1)
        record.do_isTrue = True
        record.iserror_firstly = True
        self.session.commit()
        self.assertEqual((await MistakeService().patterns(7, self.db))["total_wrong_questions"], 0)


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_login_identity_and_validation(self):
        async def db_override():
            yield None
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_db] = db_override
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                self.assertIn((await client.get("/api/mistakes/patterns")).status_code, (401, 403))
                app.dependency_overrides[get_current_user] = user_override
                with patch.object(MistakeService, "patterns", new=AsyncMock(return_value={
                    "total_wrong_questions": 0, "total_patterns": 0, "items": []})) as service:
                    response = await client.get("/api/mistakes/patterns?student_id=999&course_id=9&limit=10")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(service.call_args.args, (7, None, 9, 10))
                    self.assertIn("非作答次数", response.json()["basis"])
                self.assertEqual((await client.get("/api/mistakes/patterns?limit=0")).status_code, 422)
                self.assertEqual((await client.get("/api/mistakes/patterns?course_id=-1")).status_code, 422)
        finally:
            app.dependency_overrides.clear()

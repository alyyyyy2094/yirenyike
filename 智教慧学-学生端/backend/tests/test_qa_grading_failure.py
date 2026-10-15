"""简答判分故障不可记零分：真实SQL/ASGI隔离，无模型或业务库调用。"""
import unittest
from unittest.mock import AsyncMock, patch
import test_mastery_batch
import httpx
from fastapi import HTTPException
from sqlalchemy import select, func
from test_practice_next import make_engine, make_db
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.course import Course
from app.models.question import Question
from app.models.exercise_record import ExerciseRecord
from app.schemas.practice import ExerciseRecordCreate
from app.services.practice_service import PracticeService, QAScoreUnavailableError


class ScoreTests(unittest.IsolatedAsyncioTestCase):
    async def score(self, body=None, status=200, failure=None):
        def upstream(request):
            if failure:
                raise failure("上游内部细节", request=request)
            return httpx.Response(status, json=body)
        client_type = httpx.AsyncClient
        with patch("httpx.AsyncClient", side_effect=lambda **kwargs: client_type(transport=httpx.MockTransport(upstream))):
            return await PracticeService()._score_qa("题干", "参考答案", "学生答案")

    async def test_valid_zero_and_rounding(self):
        for value, expected in [(0, 0.0), (10, 10.0), (6.126, 6.13)]:
            self.assertEqual(await self.score({"score": value}), expected)
        self.assertEqual(await self.score({"score": 0, "reason": "未答出要点"}), 0)

    async def test_existing_ai_failure_markers_are_not_student_zero(self):
        for reason in ("评分失败，默认 0 分", "解析失败"):
            with self.assertRaises(QAScoreUnavailableError) as error:
                await self.score({"score": 0.0, "reason": reason})

    async def test_invalid_missing_scores_never_clamped_or_defaulted(self):
        for body in [{}, {"score": None}, {"score": True}, {"score": "6"},
                     {"score": -1}, {"score": 11}, [], {"score": "NaN"}]:
            with self.subTest(body=body), self.assertRaises(QAScoreUnavailableError) as error:
                await self.score(body)
        # 非标准JSON中的非有限float也不可进入账本。
        from unittest.mock import MagicMock
        response = MagicMock()
        response.json.return_value = {"score": float("nan")}
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.post = AsyncMock(return_value=response)
        with patch("httpx.AsyncClient", return_value=client), self.assertRaises(QAScoreUnavailableError):
            await PracticeService()._score_qa("题", "答案", "回答")

    async def test_timeout_connection_and_http_failure(self):
        for failure in (httpx.ConnectError, httpx.ReadTimeout):
            with self.assertRaises(QAScoreUnavailableError) as error:
                await self.score(failure=failure)
            self.assertNotIn("内部细节", str(error.exception))
        with self.assertRaises(QAScoreUnavailableError):
            await self.score({"score": 0}, status=500)


class SubmitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session, self.db = make_db(self.engine)
        self.session.add(Course(is_public=True, course_id=1, course_name="数据结构"))
        for qid in (1, 2):
            self.session.add(Question(is_public=True, question_id=qid, course_id=1, question_type="Q_A",
                question_difficulty=1, question_description="解释栈", question_answer="后进先出"))
        self.session.add(ExerciseRecord(do_id=1, stu_id=7, question_id=1, course_id=1,
            question_type="Q_A", question_difficulty=1, do_stu_answer="旧答案", do_score=8,
            iserror_firstly=False))
        self.session.commit()
        async def db_override():
            yield self.db
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        self.session.close()
        self.engine.dispose()

    def payload(self, qid):
        return {"question_id": qid, "course_id": 1, "question_type": "Q_A",
                "question_difficulty": 1, "do_stu_answer": "新答案"}

    async def test_new_and_repeat_failure_do_not_write_or_update_learning(self):
        with patch.object(PracticeService, "_score_qa", new=AsyncMock(side_effect=HTTPException(503, "评分暂不可用"))), \
             patch.object(PracticeService, "_update_mastery", new=AsyncMock()) as mastery, \
             patch.object(PracticeService, "_enqueue_review", new=AsyncMock()) as review:
            for qid in (1, 2):
                response = await self.client.post("/api/practice/submit", json=self.payload(qid))
                self.assertEqual(response.status_code, 503)
            mastery.assert_not_awaited()
            review.assert_not_awaited()
        self.db.commit.assert_not_awaited()
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)), 1)
        old = self.session.get(ExerciseRecord, 1)
        self.assertEqual((old.do_stu_answer, old.do_score, old.iserror_firstly), ("旧答案", 8, False))

    async def test_submit_requires_login(self):
        app.dependency_overrides.pop(get_current_user)
        response = await self.client.post("/api/practice/submit", json=self.payload(2))
        self.assertIn(response.status_code, (401, 403))
        self.db.commit.assert_not_awaited()

    async def test_unbound_question_does_not_inherit_current_course_graph(self):
        self.session.get(Course, 1).kg_id = 12
        question = self.session.get(Question, 2)
        question.kg_node_name = "栈"
        self.session.commit()
        with patch.object(PracticeService, "_score_qa", new=AsyncMock(return_value=10)), \
             patch.object(PracticeService, "_update_mastery", new=AsyncMock()) as mastery, \
             patch.object(PracticeService, "_enqueue_review", new=AsyncMock()), \
             patch.object(PracticeService, "_check_plan_items", new=AsyncMock()), \
             patch.object(PracticeService, "_invalidate_daily_profile", new=AsyncMock()):
            for _ in range(2):
                response = await PracticeService().submit_exercise(
                    7, ExerciseRecordCreate(**self.payload(2)), self.db)
                self.assertIsNone(response.kg_id)
                self.assertIsNone(mastery.await_args.kwargs["kg_id"])
        self.assertIsNone(question.kg_id)

    async def test_duplicate_history_resubmit_updates_latest_and_keeps_old_row(self):
        self.session.add(ExerciseRecord(do_id=2, stu_id=7, question_id=1, course_id=1,
            question_type="Q_A", question_difficulty=1, do_stu_answer="最近旧答案",
            do_score=5, iserror_firstly=True))
        self.session.commit()
        with patch.object(PracticeService, "_score_qa", new=AsyncMock(return_value=10)), \
             patch.object(PracticeService, "_update_mastery", new=AsyncMock()), \
             patch.object(PracticeService, "_enqueue_review", new=AsyncMock()), \
             patch.object(PracticeService, "_check_plan_items", new=AsyncMock()), \
             patch.object(PracticeService, "_invalidate_daily_profile", new=AsyncMock()):
            response = await PracticeService().submit_exercise(
                7, ExerciseRecordCreate(**self.payload(1)), self.db)
        self.assertEqual((response.do_id, response.do_score, response.iserror_firstly), (2, 10, True))
        old = self.session.get(ExerciseRecord, 1)
        self.assertEqual((old.do_stu_answer, old.do_score, old.iserror_firstly), ("旧答案", 8, False))
        self.assertEqual(self.session.scalar(select(func.count()).select_from(ExerciseRecord)), 2)

    async def test_valid_score_still_saves(self):
        with patch.object(PracticeService, "_score_qa", new=AsyncMock(return_value=6.5)), \
             patch.object(PracticeService, "_update_mastery", new=AsyncMock()) as mastery, \
             patch.object(PracticeService, "_enqueue_review", new=AsyncMock()) as review:
            result = await PracticeService().submit_exercise(7, ExerciseRecordCreate(**self.payload(2)), self.db)
        self.assertEqual(result.do_score, 6.5)
        self.assertFalse(result.iserror_firstly)
        mastery.assert_awaited_once()
        review.assert_awaited_once()

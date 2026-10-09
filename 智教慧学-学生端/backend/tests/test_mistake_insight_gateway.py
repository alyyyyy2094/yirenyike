"""错题共性误区归纳回归：真实内存 SQL（明细查询口径）+ ASGI 网关契约（身份/校验/降级）。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.exercise_record import ExerciseRecord
from app.models.question import Question
from app.services.mistake_service import MistakeService, INSIGHT_DETAIL_LIMIT

INSIGHT_PATH = "/api/mistakes/insight"


class WrongDetailsSqlTests(unittest.IsolatedAsyncioTestCase):
    """wrong_details 口径：最新行判错、join 题目文本、limit 截断语义"""

    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        ExerciseRecord.__table__.create(self.engine)
        Question.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = SimpleNamespace(
            scalars=AsyncMock(side_effect=self.session.scalars),
        )
        self.session.add(Question(question_id=1, course_id=9, question_type="single_choice",
                                  question_description="循环队列队满条件", question_answer="(rear+1)%M==front",
                                  question_difficulty=1))
        self.session.add(Question(question_id=2, course_id=9, question_type="Q_A",
                                  question_description="简述哈希冲突处理", question_answer="开放定址等",
                                  question_difficulty=3))
        self.session.commit()

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def add_wrong(self, do_id, question_id, student=7, name="栈"):
        self.session.add(ExerciseRecord(do_id=do_id, question_id=question_id, stu_id=student,
                                        course_id=9, kg_id=12, kg_node_name=name,
                                        question_type="single_choice", do_stu_answer="答案",
                                        do_isTrue=False, created_at=datetime(2026, 10, 5, 12)))
        self.session.commit()

    async def test_details_join_texts_and_latest_row_semantics(self):
        self.add_wrong(1, 1)
        # 重做改对：最新行正确，不进明细
        self.session.add(ExerciseRecord(do_id=2, question_id=1, stu_id=7, course_id=9, kg_id=12,
                                        kg_node_name="栈", question_type="single_choice",
                                        do_stu_answer="改对", do_isTrue=True,
                                        created_at=datetime(2026, 10, 6, 12)))
        self.add_wrong(3, 2, name="哈希")
        self.session.commit()
        details, truncated = await MistakeService().wrong_details(7, self.db)
        self.assertFalse(truncated)
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]["node_name"], "哈希")
        self.assertEqual(details[0]["question_description"], "简述哈希冲突处理")
        self.assertEqual(details[0]["question_answer"], "开放定址等")
        self.assertEqual(details[0]["stu_answer"], "答案")

    async def test_limit_truncation_flag(self):
        # 口径按题目去重：截断需要 INSIGHT_DETAIL_LIMIT+1 道不同的错题
        for i in range(1, INSIGHT_DETAIL_LIMIT + 2):
            self.session.add(Question(question_id=100 + i, course_id=9, question_type="single_choice",
                                      question_description=f"题{i}", question_answer="A", question_difficulty=1))
            self.add_wrong(i, 100 + i)
        self.session.commit()
        details, truncated = await MistakeService().wrong_details(7, self.db)
        self.assertEqual(len(details), INSIGHT_DETAIL_LIMIT)
        self.assertTrue(truncated)


class InsightApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    def _ai_client(self, captured, insights):
        resp = MagicMock()
        resp.json.return_value = {"insights": insights}

        async def post(*args, **kwargs):
            captured.append(kwargs.get("json"))
            return resp

        client = MagicMock()
        client.post = post
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=client)
        context.__aexit__ = AsyncMock(return_value=False)
        return context

    def _patch_service(self, details, truncated):
        return patch.object(MistakeService, "wrong_details", new=AsyncMock(return_value=(details, truncated)))

    async def test_insight_requires_login(self):
        response = await self.client.post(INSIGHT_PATH, json={})
        self.assertIn(response.status_code, (401, 403))

    async def test_invalid_course_id_rejected(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        for bad in ({"course_id": 0}, {"course_id": -1}, {"course_id": "9"}):
            response = await self.client.post(INSIGHT_PATH, json=bad)
            self.assertEqual(response.status_code, 400)

    async def test_no_wrong_questions_skips_llm(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        with self._patch_service([], False):
            response = await self.client.post(INSIGHT_PATH, json={})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"insights": [], "detail_count": 0, "truncated": False})

    async def test_insight_forwards_details_and_returns_result(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        details = [{"node_name": "栈", "question_type": "single_choice", "question_description": "题干",
                    "stu_answer": "B", "question_answer": "A"}]
        captured = []
        with self._patch_service(details, False), \
             patch("app.api.mistakes.httpx.AsyncClient",
                   return_value=self._ai_client(captured, [{"node_name": "栈", "mistake": "m", "suggestion": "s"}])):
            response = await self.client.post(INSIGHT_PATH, json={"course_id": 9})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["insights"][0]["mistake"], "m")
        self.assertEqual(body["detail_count"], 1)
        self.assertFalse(body["truncated"])
        self.assertEqual(captured[-1]["wrong_questions"], details)

    async def test_ai_failure_degrades_to_empty_insights(self):
        async def user_override():
            return {"id": 7, "user_type": "student"}
        app.dependency_overrides[get_current_user] = user_override
        details = [{"node_name": "栈", "question_type": "single_choice", "question_description": "题干",
                    "stu_answer": "B", "question_answer": "A"}]
        context = MagicMock()
        context.__aenter__ = AsyncMock(side_effect=RuntimeError("ai down"))
        context.__aexit__ = AsyncMock(return_value=False)
        with self._patch_service(details, True), \
             patch("app.api.mistakes.httpx.AsyncClient", return_value=context):
            response = await self.client.post(INSIGHT_PATH, json={})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["insights"], [])
        self.assertEqual(body["detail_count"], 1)
        self.assertTrue(body["truncated"])


if __name__ == "__main__":
    unittest.main()

"""两套下一题入口口径一致回归：已做/跳过/当前错题分类一致、选中同题、保留响应字段差异。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Course, Question, ExerciseRecord, StudentKnowledgeMastery
from app.schemas.recommendation import RecommendationResponse
from app.services.practice_service import PracticeService
from app.services.recommendation_service import RecommendationService


class RecommendationConsistencyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        for model in (Course, Question, ExerciseRecord, StudentKnowledgeMastery):
            model.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.session.add(Course(is_public=True, course_id=9, course_name="数据结构", kg_id=12))
        for qid, node in ((101, "栈"), (102, "栈"), (103, "队列")):
            self.session.add(Question(
                is_public=True, question_id=qid, course_id=9, kg_id=12,
                kg_node_name=node, kg_node_uid=f"uid-{node}",
                question_type="single_choice", question_difficulty=1,
                question_description=f"题{qid}", question_answer="A",
                question_options={"A": "甲", "B": "乙"}, question_explanation="解析",
            ))
        self.session.commit()
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            scalar=AsyncMock(side_effect=self.session.scalar),
            scalars=AsyncMock(side_effect=self.session.scalars),
            commit=AsyncMock(),
        )

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def record(self, qid, *, status, rid=1):
        q = self.session.get(Question, qid)
        if status == "skipped":
            answer, is_true, score = "__skipped__", None, None
        elif status == "right":
            answer, is_true, score = "A", True, None
        elif status == "wrong":
            answer, is_true, score = "B", False, None
        else:
            answer, is_true, score = "A", None, None
        self.session.add(ExerciseRecord(
            do_id=rid, question_id=qid, stu_id=7, course_id=q.course_id, kg_id=q.kg_id,
            kg_node_name=q.kg_node_name, kg_node_uid=q.kg_node_uid,
            question_type=q.question_type, question_difficulty=q.question_difficulty,
            do_stu_answer=answer, do_isTrue=is_true, do_score=score,
        ))
        self.session.commit()

    async def _recommend(self, excluded=()):
        result = await RecommendationService().next_question(7, 9, list(excluded), self.db)
        return RecommendationResponse.model_validate(result)

    async def _next(self, excluded=()):
        return await PracticeService().get_next_question(
            7, 9, self.db, exclude_question_ids=list(excluded))

    async def test_untouched_precedes_skipped_and_same_question(self):
        self.record(101, status="skipped", rid=1)
        # 102/103 未做；排除 103 后两入口都应选 102（未做优先于跳过）
        rec = await self._recommend(excluded=[103])
        nxt = await self._next(excluded=[103])
        self.assertEqual(rec.question.question_id, 102)
        self.assertEqual(nxt["question"].question_id, 102)
        self.assertEqual(nxt["stats"]["served_tier"], "untouched")
        # 排除未做的 102/103 后，两入口都落到跳过档选 101
        rec = await self._recommend(excluded=[102, 103])
        nxt = await self._next(excluded=[102, 103])
        self.assertEqual(rec.question.question_id, 101)
        self.assertEqual(rec.reason_code, "skipped_retry")
        self.assertEqual(nxt["question"].question_id, 101)
        self.assertEqual(nxt["stats"]["served_tier"], "skipped")

    async def test_wrong_precedes_skipped_and_same_question(self):
        self.record(101, status="skipped", rid=1)
        self.record(102, status="wrong", rid=2)
        # 103 未做先被选；排除后错题 102 优先于跳过 101
        rec = await self._recommend(excluded=[103])
        nxt = await self._next(excluded=[103])
        self.assertEqual(rec.question.question_id, 102)
        self.assertEqual(rec.reason_code, "wrong_retry")
        self.assertEqual(nxt["question"].question_id, 102)
        self.assertEqual(nxt["stats"]["served_tier"], "wrong")
        # 错题也被排除后，两边落到跳过题 101
        rec = await self._recommend(excluded=[102, 103])
        nxt = await self._next(excluded=[102, 103])
        self.assertEqual(rec.question.question_id, 101)
        self.assertEqual(rec.reason_code, "skipped_retry")
        self.assertEqual(nxt["question"].question_id, 101)
        self.assertEqual(nxt["stats"]["served_tier"], "skipped")

    async def test_done_questions_not_recommended_and_response_difference_kept(self):
        for rid, qid in enumerate((101, 102, 103), 1):
            self.record(qid, status="right", rid=rid)
        rec = await self._recommend()
        nxt = await self._next()
        self.assertIsNone(rec.question)
        self.assertEqual(rec.reason_code, "completed")
        self.assertIsNone(nxt["question"])
        self.assertEqual(nxt["reason_code"], "completed")

        # 有未做题时：推荐接口不返回答案，下一题接口保留可带答案的旧差异
        self.session.query(ExerciseRecord).delete()
        self.session.commit()
        rec = await self._recommend(excluded=[102, 103])
        nxt = await self._next(excluded=[102, 103])
        self.assertEqual(rec.question.question_id, 101)
        self.assertEqual(nxt["question"].question_id, 101)
        payload = await RecommendationService().next_question(7, 9, [102, 103], self.db)
        validated = RecommendationResponse.model_validate(payload)
        self.assertNotIn("question_answer", validated.model_dump()["question"])
        self.assertEqual(nxt["question"].question_answer, "A")


if __name__ == "__main__":
    unittest.main()

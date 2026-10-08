"""刷题流抽题（get_next_question）回归：未做优先/错题重现/按来源试卷过滤。不用本机业务数据。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.question import Question
from app.services.practice_service import PracticeService


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    Course.__table__.create(engine)
    Question.__table__.create(engine)
    ExerciseRecord.__table__.create(engine)
    return engine


def make_db(engine):
    session = Session(engine)
    # service 会 db.execute/commit/refresh：代理到真实 session（同 test_exam 模式）
    db = SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        refresh=AsyncMock(side_effect=session.refresh),
    )
    return session, db


def add_question(session, source_paper_id=None):
    q = Question(
        question_description="题干",
        question_answer="A",
        question_type="single_choice",
        question_difficulty=2,
        course_id=1,
        source_paper_id=source_paper_id,
    )
    session.add(q)
    session.commit()
    return q


def add_record(session, question_id, is_true):
    session.add(ExerciseRecord(
        question_id=question_id, stu_id=7, course_id=1,
        do_stu_answer="A", do_isTrue=is_true,
    ))
    session.commit()


class NextQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session, self.db = make_db(self.engine)
        # 卷A 3 题（q1 已做对）、卷B 2 题（q4 做错过）、卷C 1 题（已做对）、题库散题 2 题
        self.q1 = add_question(self.session, source_paper_id=1)
        self.q2 = add_question(self.session, source_paper_id=1)
        self.q3 = add_question(self.session, source_paper_id=1)
        self.q4 = add_question(self.session, source_paper_id=2)
        self.q5 = add_question(self.session, source_paper_id=2)
        self.q6 = add_question(self.session, source_paper_id=3)
        self.q7 = add_question(self.session)
        self.q8 = add_question(self.session)
        add_record(self.session, self.q1.question_id, True)
        add_record(self.session, self.q4.question_id, False)
        add_record(self.session, self.q6.question_id, True)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    async def test_paper_scope_filters_pool_and_stats(self):
        result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=1)
        self.assertEqual(result["stats"]["total"], 3)
        self.assertEqual(result["stats"]["untouched"], 2)
        self.assertEqual(result["stats"]["done_right"], 1)
        self.assertEqual(result["stats"]["wrong"], 0)
        self.assertIsNotNone(result["question"])
        self.assertIn(result["question"].question_id, {self.q2.question_id, self.q3.question_id})

    async def test_paper_scope_prefers_untouched(self):
        result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=2)
        self.assertEqual(result["stats"]["total"], 2)
        self.assertEqual(result["stats"]["untouched"], 1)
        self.assertEqual(result["stats"]["wrong"], 1)
        # 未做优先：抽中的是没做过的 q5
        self.assertEqual(result["question"].question_id, self.q5.question_id)

    async def test_exhausted_paper_returns_none(self):
        # 卷C 唯一一题已做对：未做/错题池皆空 → question 为 None（前端显示刷完汇总）
        result = await PracticeService().get_next_question(7, 1, self.db, source_paper_id=3)
        self.assertEqual(result["stats"]["total"], 1)
        self.assertEqual(result["stats"]["done_right"], 1)
        self.assertIsNone(result["question"])

    async def test_no_paper_scope_keeps_whole_course(self):
        result = await PracticeService().get_next_question(7, 1, self.db)
        self.assertEqual(result["stats"]["total"], 8)


if __name__ == "__main__":
    unittest.main()

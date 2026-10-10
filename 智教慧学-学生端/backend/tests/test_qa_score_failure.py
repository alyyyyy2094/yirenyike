"""简答题评分失败语义回归（失败=未提交）：重试一次 / 仍失败明牌报错 / 不落 0 分记录。

2026-10-09 修复前行为：评分失败静默降级 0 分并照常落库——污染掌握度与错题账本。
"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.question import Question
from app.schemas.practice import ExerciseRecordCreate
from app.services.practice_service import PracticeService, QAScoreUnavailableError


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


def add_qa_question(session):
    q = Question(
        question_description="简述栈的特性",
        question_answer="后进先出（LIFO）",
        question_type="Q_A",
        question_difficulty=3,
        course_id=1,
    )
    session.add(q)
    session.commit()
    return q


class _FakeAsyncClient:
    """按脚本逐次响应的 httpx.AsyncClient 替身（类属性 script 逐条弹出：Exception 抛出 / dict 作响应）。"""

    script: list = []

    def __init__(self, **kwargs):
        self._kwargs = kwargs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        action = type(self).script.pop(0)
        if isinstance(action, Exception):
            raise action
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: action)


class QAScoreRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_once_then_success(self):
        """首次失败（连接错误）重试一次后成功 → 返回评分，不报错。"""
        _FakeAsyncClient.script = [httpx.ConnectError("boom"), {"score": 7.5}]
        with patch("httpx.AsyncClient", _FakeAsyncClient):
            score = await PracticeService()._score_qa("题干", "参考答案", "学生回答")
        self.assertEqual(score, 7.5)
        self.assertEqual(_FakeAsyncClient.script, [])  # 两次调用都被消费

    async def test_both_attempts_fail_raises(self):
        """两次尝试都失败 → 抛 QAScoreUnavailableError（不再静默 0 分）。"""
        _FakeAsyncClient.script = [
            httpx.ConnectError("boom1"),
            httpx.ConnectError("boom2"),
        ]
        with patch("httpx.AsyncClient", _FakeAsyncClient):
            with self.assertRaises(QAScoreUnavailableError):
                await PracticeService()._score_qa("题干", "参考答案", "学生回答")

    async def test_zero_is_valid_score_not_failure(self):
        """评分为 0 是有效评分结果（学生答错了），不触发失败语义。"""
        _FakeAsyncClient.script = [{"score": 0.0}]
        with patch("httpx.AsyncClient", _FakeAsyncClient):
            score = await PracticeService()._score_qa("题干", "参考答案", "学生回答")
        self.assertEqual(score, 0.0)


class SubmitFailureNoRecordTests(unittest.IsolatedAsyncioTestCase):
    async def test_submit_qa_when_scoring_fails_writes_nothing(self):
        """评分失败 → submit_exercise 上抛异常，exercise_records 零落库（失败=未提交）。"""
        engine = make_engine()
        session, db = make_db(engine)
        try:
            q = add_qa_question(session)
            service = PracticeService()
            data = ExerciseRecordCreate(
                question_id=q.question_id,
                course_id=1,
                question_type="Q_A",
                question_difficulty=3,
                do_stu_answer="先进先出",
            )
            with patch.object(
                PracticeService,
                "_score_qa",
                new=AsyncMock(side_effect=QAScoreUnavailableError("AI 评分服务暂不可用")),
            ):
                with self.assertRaises(QAScoreUnavailableError):
                    await service.submit_exercise(7, data, db)
            rows = session.scalars(select(ExerciseRecord)).all()
            self.assertEqual(rows, [])
        finally:
            session.close()
            engine.dispose()


if __name__ == "__main__":
    unittest.main()

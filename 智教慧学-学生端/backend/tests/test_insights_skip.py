"""跳过题不污染学情回归：calendar/weekly/streak/answered/correct/mastered_nodes 排除 __skipped__。"""
import unittest
from datetime import datetime, timedelta, time as _time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.consolidation import ReviewGradeLog, StuckPoint, UserPreference
from app.models.course import Course
from app.models.exercise_record import ExerciseRecord
from app.models.kg_graph import KgGraph
from app.models.learning import StudentKnowledgeMastery
from app.models.study_time import StudyTimeLog
from app.services.insights_service import InsightsService, _monday_of, _utcnow


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (Course, KgGraph, ExerciseRecord, StudentKnowledgeMastery,
                  StuckPoint, ReviewGradeLog, StudyTimeLog, UserPreference):
        table.__table__.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        scalar=AsyncMock(side_effect=session.scalar),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
    )


def _dt(days_ago: int, hour: int = 12) -> datetime:
    return datetime.combine((_utcnow() - timedelta(days=days_ago)).date(), datetime.min.time()) + timedelta(hours=hour)


class InsightsSkipTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = InsightsService()
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        self.session.add(KgGraph(id=7, graph_name="skip-test", original_filename="test.md"))
        self.session.commit()
        graph = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                      AsyncMock(return_value={"nodes": [{"name": n} for n in ("链表", "栈")]}))
        graph.start()
        self.addCleanup(graph.stop)

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def seed(self, *, skipped: bool, istrue=None, score=None, days_ago=0, node="链表", hour=12):
        self.session.add(ExerciseRecord(
            question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name=node,
            do_stu_answer="__skipped__" if skipped else "A",
            do_isTrue=None if skipped else istrue,
            do_score=None if skipped else score,
            created_at=_dt(days_ago, hour),
        ))

    async def test_calendar_and_streak_exclude_skipped_only_days(self):
        self.seed(skipped=True, days_ago=0)
        self.seed(skipped=True, days_ago=1)
        self.seed(skipped=False, istrue=True, days_ago=2)
        self.session.commit()
        result = await self.svc.calendar(1, self.db, weeks=4)
        by_date = {d["date"]: d for d in result["days"]}
        today = _utcnow().date().isoformat()
        yesterday = (_utcnow() - timedelta(days=1)).date().isoformat()
        self.assertEqual(by_date[today]["answered"], 0)
        self.assertEqual(by_date[today]["correct"], 0)
        self.assertEqual(by_date[yesterday]["answered"], 0)
        # 跳过不算作答：今天没作答时从昨天回溯也不断（昨天也是 0）→ streak 为 0
        self.assertEqual(result["streak"], 0)

    async def test_calendar_skipped_does_not_break_real_streak(self):
        self.seed(skipped=False, istrue=True, days_ago=0)
        self.seed(skipped=True, days_ago=0, hour=13)
        self.seed(skipped=False, istrue=True, days_ago=1)
        self.session.commit()
        result = await self.svc.calendar(1, self.db, weeks=4)
        by_date = {d["date"]: d for d in result["days"]}
        today = _utcnow().date().isoformat()
        self.assertEqual(by_date[today]["answered"], 1)
        self.assertEqual(by_date[today]["correct"], 1)
        self.assertEqual(result["streak"], 2)

    async def test_weekly_excludes_skipped_from_answered_correct_and_nodes(self):
        monday = _monday_of(_utcnow().date())
        created = datetime.combine(monday, _time.min) + timedelta(hours=10)
        # 本周：一条真实答对 + 一条跳过（同一节点）；跳过不应增加作答/正确/节点
        self.session.add(ExerciseRecord(
            question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name="栈",
            do_stu_answer="A", do_isTrue=True, created_at=created))
        self.session.add(ExerciseRecord(
            question_id=2, stu_id=1, course_id=1, kg_id=7, kg_node_name="链表",
            do_stu_answer="__skipped__", do_isTrue=None, do_score=None, created_at=created))
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_id=7, kg_node_name="链表", kg_degree=5.0, answered_count=2))
        self.session.commit()
        result = await self.svc.weekly(1, self.db)
        self.assertEqual(result["this_week"]["answered"], 1)
        self.assertEqual(result["this_week"]["correct"], 1)
        self.assertEqual(result["this_week"]["mastered_nodes"], 0)  # 仅跳过节点不得算“新掌握”

    async def test_skipped_only_week_has_zero_answered(self):
        monday = _monday_of(_utcnow().date())
        created = datetime.combine(monday, _time.min) + timedelta(hours=10)
        self.session.add(ExerciseRecord(
            question_id=2, stu_id=1, course_id=1, kg_id=7, kg_node_name="链表",
            do_stu_answer="__skipped__", do_isTrue=None, do_score=None, created_at=created))
        self.session.commit()
        result = await self.svc.weekly(1, self.db)
        self.assertEqual(result["this_week"]["answered"], 0)
        self.assertEqual(result["this_week"]["correct"], 0)
        self.assertEqual(result["this_week"]["mastered_nodes"], 0)


if __name__ == "__main__":
    unittest.main()

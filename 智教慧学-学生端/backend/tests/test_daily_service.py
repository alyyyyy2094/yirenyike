"""每日触达回归（每日画像/每日一题）：惰性生成幂等/快照口径/实时做题核对/抽题冷启动。不用本机业务数据。"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.course import Course
from app.models.daily import DailyProfile, DailyQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.models.question import Question
from app.models.user import Student
from app.models.kg_graph import KgGraph
from app.services.daily_service import DailyService, _utcnow


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (KgGraph, Student, Course, Question, StudentKnowledgeMastery, StudentCourseMastery,
                  ExerciseRecord, DailyProfile, DailyQuestion):
        table.__table__.create(engine)
    return engine


def make_db(session: Session):
    return SimpleNamespace(
        execute=AsyncMock(side_effect=session.execute),
        scalars=AsyncMock(side_effect=session.scalars),
        get=AsyncMock(side_effect=session.get),
        add=session.add,
        delete=AsyncMock(side_effect=session.delete),
        commit=AsyncMock(side_effect=session.commit),
        rollback=AsyncMock(side_effect=session.rollback),
    )


def _utc(date_like: datetime) -> datetime:
    return date_like.replace(tzinfo=timezone.utc)


class DailyServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.session.add(Student(stu_id=1, stu_name="测试学生"))
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        self.session.add(KgGraph(id=7, graph_name="daily", original_filename="test.md", status="completed"))
        self.graph_data = {"nodes": [{"id": "c", "name": "章", "type": "Chapter"},
            {"id": "a", "name": "链表", "uid": "chain"}, {"id": "b", "name": "栈", "uid": "stack"}],
            "edges": [{"source": "c", "target": "a", "relationship_name": "包含"},
                      {"source": "c", "target": "b", "relationship_name": "包含"}]}
        self.graph_patch = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                                 AsyncMock(side_effect=lambda _: self.graph_data))
        self.graph_patch.start()
        self.session.commit()
        self.svc = DailyService()

    async def asyncTearDown(self):
        self.graph_patch.stop()
        self.session.close()

    def _seed_mastery(self):
        # 两个有作答记录的节点：链表薄弱 1.0/5、栈较好 4.0/5
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_id=7, kg_node_name="链表", kg_degree=1.0, answered_count=2))
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_id=7, kg_node_name="栈", kg_degree=4.0, answered_count=3))
        self.session.add(StudentCourseMastery(
            stu_id=1, course_id=1, course_degree=2.5, course_process=0.4))

    def _seed_questions(self):
        for i in range(3):
            self.session.add(Question(
                question_id=i + 1, question_description=f"测试题{i+1}", question_answer="A",
                question_type="single_choice", question_difficulty=2, course_id=1,
                kg_id=7, kg_node_name="链表"))
        self.session.commit()

    async def test_ensure_today_lazy_and_idempotent(self):
        self._seed_mastery()
        self._seed_questions()
        await self.svc.ensure_today(1, self.db)
        await self.svc.ensure_today(1, self.db)  # 幂等：重复调用不追加行
        self.assertEqual(len(self.session.query(DailyProfile).all()), 1)
        self.assertEqual(len(self.session.query(DailyQuestion).all()), 1)

    async def test_snapshot_weak_top_and_yesterday_stats(self):
        self._seed_mastery()
        self._seed_questions()
        # 昨日（UTC）两笔作答：一对一错；更早一笔不计入
        yesterday = _utcnow() - timedelta(days=1)
        self.session.add(ExerciseRecord(
            do_id=2, question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name="链表", do_stu_answer="A",
            do_isTrue=True, created_at=datetime.combine(yesterday.date(), datetime.min.time()) + timedelta(hours=12)))
        self.session.add(ExerciseRecord(
            do_id=3, question_id=2, stu_id=1, course_id=1, kg_id=7, kg_node_name="链表", do_stu_answer="B",
            do_isTrue=False, created_at=datetime.combine(yesterday.date(), datetime.min.time()) + timedelta(hours=13)))
        self.session.add(ExerciseRecord(
            do_id=1, question_id=1, stu_id=1, course_id=1, do_stu_answer="A",
            do_isTrue=True, created_at=_utcnow() - timedelta(days=3)))
        # 今日一笔作答（答完回刷语义：判分钩子失效快照后重算可见）
        self.session.add(ExerciseRecord(
            do_id=4, question_id=3, stu_id=1, course_id=1, kg_id=7, kg_node_name="链表", do_stu_answer="A",
            do_isTrue=True, created_at=_utcnow()))
        self.session.commit()

        result = await self.svc.get_today(1, self.db)
        course = result["profile"]["courses"][0]
        self.assertEqual(course["course_name"], "数据结构")
        self.assertEqual(course["mastery_avg"], 0.5)  # (1.0+4.0)/2/5
        self.assertEqual(course["process"], 1.0)  # 当前图实时聚合，不借旧课程进度
        self.assertEqual(course["answered_yesterday"], 2)
        self.assertEqual(course["correct_yesterday"], 1)
        self.assertEqual(course["answered_today"], 1)
        self.assertEqual(course["correct_today"], 1)
        # 薄弱 Top 按掌握度升序，链表(0.2)在最前
        self.assertEqual(course["weak_top"][0]["node"], "链表")
        self.assertEqual(course["weak_top"][0]["mastery"], 0.2)

    async def test_daily_question_unanswered_and_realtime_status(self):
        self._seed_mastery()
        self._seed_questions()
        result = await self.svc.get_today(1, self.db)
        q = result["question"]
        self.assertIsNotNone(q)
        self.assertIn(q["question_id"], {1, 2, 3})
        self.assertFalse(q["answered_today"])

        # 今日作答后 answered_today 实时翻转（不落库存）
        self.session.add(ExerciseRecord(
            question_id=q["question_id"], stu_id=1, course_id=1, kg_id=7, kg_node_name="链表",
            do_stu_answer="A", do_isTrue=True, created_at=_utcnow()))
        self.session.commit()
        result2 = await self.svc.get_today(1, self.db)
        self.assertTrue(result2["question"]["answered_today"])
        # 当日一题固定：重开仍是同一题
        self.assertEqual(result2["question"]["question_id"], q["question_id"])

    async def test_cold_start_profile_without_mastery(self):
        # 冷启动：无掌握度记录 → mastery_avg 为 null、每日一题退化为纯随机仍能给出
        self._seed_questions()
        result = await self.svc.get_today(1, self.db)
        course = result["profile"]["courses"][0]
        self.assertIsNone(course["mastery_avg"])
        self.assertEqual(course["weak_top"], [])
        self.assertIsNotNone(result["question"])

    async def test_refresh_all_over_students(self):
        self._seed_mastery()
        self._seed_questions()
        result = await self.svc.refresh_all(self.db)
        self.assertEqual(result, {"students": 1, "ok": 1, "fail": 0})
        self.assertEqual(len(self.session.query(DailyProfile).all()), 1)

    async def test_invalidate_today_drops_profile_keeps_question(self):
        """判分回刷语义：失效只删画像（重算掌握度/统计），每日一题当日固定不换"""
        self._seed_mastery()
        self._seed_questions()
        await self.svc.ensure_today(1, self.db)
        self.assertEqual(len(self.session.query(DailyProfile).all()), 1)
        question_before = self.session.query(DailyQuestion).one().question_id

        await self.svc.invalidate_today(1, self.db)
        self.assertEqual(len(self.session.query(DailyProfile).all()), 0)   # 画像已失效
        self.assertEqual(len(self.session.query(DailyQuestion).all()), 1)  # 一题不动
        self.assertEqual(self.session.query(DailyQuestion).one().question_id, question_before)

        # 再次失效零副作用；随后惰性重算恢复画像
        await self.svc.invalidate_today(1, self.db)
        result = await self.svc.get_today(1, self.db)
        self.assertIsNotNone(result["profile"])
        self.assertEqual(result["question"]["question_id"], question_before)

    async def test_practice_hook_swallows_failure(self):
        """判分钩子失效失败安静降级：DailyService 抛异常不外溢（不阻断做题提交）"""
        from app.services.practice_service import PracticeService

        broken_db = SimpleNamespace(
            scalars=AsyncMock(side_effect=RuntimeError("db down")),
            commit=AsyncMock(side_effect=RuntimeError("db down")),
        )
        await PracticeService()._invalidate_daily_profile(1, broken_db)  # 不抛即通过

    async def test_old_graph_uid_conflict_and_zero_answers_are_unknown(self):
        self._seed_mastery()
        self.session.commit()
        rows = self.session.query(StudentKnowledgeMastery).all()
        rows[0].kg_id = 8
        rows[1].kg_node_uid = "conflict"
        self.session.commit()
        snapshot = await self.svc.build_profile_snapshot(1, self.db)
        self.assertIsNone(snapshot["courses"][0]["mastery_avg"])
        self.assertEqual(snapshot["courses"][0]["weak_top"], [])
        self.assertEqual(snapshot["courses"][0]["process"], 0)
        rows[0].kg_id, rows[0].answered_count = 7, 0
        rows[1].kg_node_uid, rows[1].kg_degree = None, 0
        self.session.commit()
        snapshot = await self.svc.build_profile_snapshot(1, self.db)
        self.assertEqual(snapshot["courses"][0]["mastery_avg"], 0)
        self.assertEqual([n["node"] for n in snapshot["courses"][0]["weak_top"]], ["栈"])

    async def test_rebinding_invalidates_snapshot_and_hides_old_daily(self):
        self._seed_mastery()
        self._seed_questions()
        before = await self.svc.get_today(1, self.db)
        daily_id = before["question"]["question_id"]
        self.session.get(Course, 1).kg_id = 8
        self.session.add(KgGraph(id=8, graph_name="new_daily", original_filename="new.md", status="completed"))
        self.session.commit()
        result = await self.svc.get_today(1, self.db)
        self.assertIsNone(result["profile"]["courses"][0]["mastery_avg"])
        self.assertIsNone(result["question"])
        self.assertEqual(self.session.query(DailyQuestion).one().question_id, daily_id)
        self.assertEqual(self.session.query(StudentKnowledgeMastery).count(), 2)

    async def test_changed_graph_uid_and_failure_never_reuse_cached_mastery(self):
        self._seed_mastery()
        self.session.commit()
        self.session.query(StudentKnowledgeMastery).filter_by(kg_node_name="链表").one().kg_node_uid = "chain"
        self.session.commit()
        await self.svc.get_today(1, self.db)
        self.graph_data["nodes"][1]["uid"] = "new-chain"
        result = await self.svc.get_today(1, self.db)
        self.assertEqual(result["profile"]["courses"][0]["mastery_avg"], .8)
        self.graph_data = None
        result = await self.svc.get_today(1, self.db)
        self.assertIsNone(result["profile"]["courses"][0]["mastery_avg"])
        self.assertIsNone(result["profile"]["courses"][0]["process"])

    async def test_latest_invalid_record_does_not_complete_daily(self):
        self._seed_questions()
        qid = (await self.svc.get_today(1, self.db))["question"]["question_id"]
        self.session.add_all([
            ExerciseRecord(do_id=101, question_id=qid, stu_id=1, course_id=1,
                kg_id=7, kg_node_name="链表", do_stu_answer="A", do_isTrue=True, created_at=_utcnow()),
            ExerciseRecord(do_id=102, question_id=qid, stu_id=1, course_id=1,
                kg_id=8, kg_node_name="链表", do_stu_answer="A", do_isTrue=True, created_at=_utcnow()),
        ])
        self.session.commit()
        result = await self.svc.get_today(1, self.db)
        self.assertFalse(result["question"]["answered_today"])
        await self.svc.invalidate_today(1, self.db)
        result = await self.svc.get_today(1, self.db)
        self.assertEqual(result["profile"]["courses"][0]["answered_today"], 0)

    async def test_subjective_score_threshold_and_student_isolation(self):
        self._seed_questions()
        for q in self.session.query(Question).all():
            q.question_type = "Q_A"
        self.session.add_all([
            ExerciseRecord(do_id=101, question_id=1, stu_id=1, course_id=1, kg_id=7,
                kg_node_name="链表", do_stu_answer="答案", do_score=6, created_at=_utcnow()),
            ExerciseRecord(do_id=102, question_id=2, stu_id=1, course_id=1, kg_id=7,
                kg_node_name="链表", do_stu_answer="答案", do_score=5.9, created_at=_utcnow()),
            ExerciseRecord(do_id=103, question_id=3, stu_id=2, course_id=1, kg_id=7,
                kg_node_name="链表", do_stu_answer="答案", do_score=10, created_at=_utcnow()),
        ])
        self.session.commit()
        result = await self.svc.build_profile_snapshot(1, self.db)
        self.assertEqual(result["courses"][0]["answered_today"], 2)
        self.assertEqual(result["courses"][0]["correct_today"], 1)

    async def test_deleted_and_foreign_course_daily_question_hidden(self):
        self._seed_questions()
        qid = (await self.svc.get_today(1, self.db))["question"]["question_id"]
        q = self.session.get(Question, qid)
        q.course_id = 2
        self.session.commit()
        self.assertIsNone((await self.svc.get_today(1, self.db))["question"])
        self.session.delete(q)
        self.session.commit()
        self.assertIsNone((await self.svc.get_today(1, self.db))["question"])

    async def test_daily_rejects_question_uid_conflict_and_empty_allowed_scope(self):
        self._seed_questions()
        for q in self.session.query(Question).all():
            q.kg_node_uid = "wrong"
        self.session.commit()
        self.assertIsNone(await self.svc.pick_daily_question(1, self.db))
        q = self.session.get(Question, 1)
        q.kg_node_uid = "chain"
        self.session.commit()
        result = await self.svc.get_today(1, self.db)
        self.assertEqual(result["question"]["question_id"], 1)
        self.graph_data["nodes"][1]["uid"] = "new"
        self.assertIsNone((await self.svc.get_today(1, self.db))["question"])

    async def test_unbound_cold_start_and_other_subject_not_selected(self):
        self._seed_questions()
        self.session.get(Course, 1).kg_id = None
        for q in self.session.query(Question).all():
            q.kg_id = None
        self.session.add(Course(course_id=0, course_name="其它课程", kg_id=7))
        self.session.commit()
        result = await self.svc.get_today(1, self.db)
        self.assertEqual([c["course_id"] for c in result["profile"]["courses"]], [1])
        self.assertIsNone(result["profile"]["courses"][0]["mastery_avg"])
        self.assertEqual(result["question"]["course_id"], 1)


if __name__ == "__main__":
    unittest.main()

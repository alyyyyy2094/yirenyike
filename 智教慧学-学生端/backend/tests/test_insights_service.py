"""学习日历/周报回归：UTC 日分桶/streak 断签与回溯/周窗口六指标/近似口径边界。不用本机业务数据。

口径（立项拍板）：明细实时聚合不读快照；周起始周一；streak=连续有作答（今天缺从昨天回溯）；
新掌握=窗口有作答且当前 kg_degree≥3.0（近似）；复习完成数取 review_grade_log 流水。
"""
from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境变量引导
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.consolidation import ReviewGradeLog, StuckPoint, UserPreference
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.study_time import StudyTimeLog
from app.services.insights_service import InsightsService, _monday_of, _utcnow


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    for table in (Course, KgGraph, ExerciseRecord, StudentKnowledgeMastery, StuckPoint, ReviewGradeLog, StudyTimeLog, UserPreference):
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


class InsightsCalendarTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = InsightsService()

    async def asyncTearDown(self):
        self.session.close()

    def _seed_record(self, days_ago: int, istrue: bool = True, node: str | None = "链表"):
        self.session.add(ExerciseRecord(
            question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name=node,
            do_stu_answer="A", do_isTrue=istrue, created_at=_dt(days_ago)))

    async def test_calendar_daily_buckets(self):
        self._seed_record(0, istrue=True)
        self._seed_record(0, istrue=False)
        self._seed_record(1, istrue=True)
        self._seed_record(40, istrue=True)  # 窗口外不计（26 周内但用于 streak 断开验证）
        self.session.commit()
        result = await self.svc.calendar(1, self.db, weeks=26)
        by_date = {d["date"]: d for d in result["days"]}
        today = _utcnow().date().isoformat()
        yesterday = (_utcnow() - timedelta(days=1)).date().isoformat()
        self.assertEqual(by_date[today]["answered"], 2)
        self.assertEqual(by_date[today]["correct"], 1)
        self.assertEqual(by_date[yesterday]["answered"], 1)
        # 起点对齐周一，天数为 start..today 连续闭区间
        self.assertEqual(result["days"][0]["date"], result["start_date"])
        self.assertEqual(len(result["days"]),
                         (_utcnow().date() - datetime.fromisoformat(result["start_date"]).date()).days + 1)

    async def test_streak_counts_and_yesterday_fallback(self):
        self._seed_record(0)
        self._seed_record(1)
        self._seed_record(2)
        self._seed_record(10)  # 断开：连续段止于今天起 3 天
        self.session.commit()
        result = await self.svc.calendar(1, self.db)
        self.assertEqual(result["streak"], 3)

        # 今天未作答：从昨天回溯不断签
        engine2 = make_engine()
        session2 = Session(engine2)
        db2 = make_db(session2)
        try:
            for d in (1, 2):
                session2.add(ExerciseRecord(
                    question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name="链表",
                    do_stu_answer="A", do_isTrue=True, created_at=_dt(d)))
            session2.commit()
            result2 = await InsightsService().calendar(1, db2)
            self.assertEqual(result2["streak"], 2)
        finally:
            session2.close()

    async def test_streak_cold_start_zero(self):
        result = await self.svc.calendar(1, self.db)
        self.assertEqual(result["streak"], 0)
        self.assertTrue(all(d["answered"] == 0 for d in result["days"]))


class InsightsWeeklyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = InsightsService()
        self.session.add(Course(course_id=1, course_name="数据结构", kg_id=7))
        self.session.add(KgGraph(id=7, graph_name="weekly", original_filename="test.md"))
        self.session.commit()
        graph = patch("app.services.mastery_service.MasteryService._fetch_graph_data",
                      AsyncMock(return_value={"nodes": [{"name": n} for n in ("A", "B", "C")]}))
        graph.start()
        self.addCleanup(graph.stop)

    async def asyncTearDown(self):
        self.session.close()

    def _seed_mastery(self, name: str, degree: float):
        self.session.add(StudentKnowledgeMastery(
            stu_id=1, course_id=1, kg_id=7, kg_node_name=name, kg_degree=degree, answered_count=2))

    async def test_weekly_six_indicators(self):
        # 本周：答 3 对 2；节点 A(3.5≥3 计入新掌握) + B(1.0 不计) + C 仅上周
        for istrue in (True, True, False):
            self._seed_record_this_week(istrue, node="A" if istrue else "B")
        self._seed_record_last_week(node="C")
        self._seed_record_last_week(node="C", istrue=True)
        self._seed_mastery("A", 3.5)
        self._seed_mastery("B", 1.0)
        self._seed_mastery("C", 4.0)
        # 卡点：本周解决 1、上周解决 1、未解决 1 不计
        monday = _monday_of(_utcnow().date())
        from datetime import datetime as _dtc, time as _t
        this_monday_dt = _dtc.combine(monday, _t.min)
        self.session.add(StuckPoint(
            stu_id=1, description="d", status="resolved", resolved_at=_utcnow(),
            created_at=this_monday_dt + timedelta(days=1),
            updated_at=this_monday_dt + timedelta(days=1, hours=3)))
        self.session.add(StuckPoint(
            stu_id=1, description="d", status="resolved", resolved_at=_utcnow(),
            created_at=this_monday_dt - timedelta(days=5),
            updated_at=this_monday_dt - timedelta(days=5)))
        self.session.add(StuckPoint(stu_id=1, description="d", status="open"))
        # 复习流水：本周 2、上周 1
        self.session.add(ReviewGradeLog(
            stu_id=1, review_item_id=1, target_type="question", grade="good",
            created_at=this_monday_dt + timedelta(days=2)))
        self.session.add(ReviewGradeLog(
            stu_id=1, review_item_id=2, target_type="card", grade="forget",
            created_at=this_monday_dt + timedelta(days=3)))
        self.session.add(ReviewGradeLog(
            stu_id=1, review_item_id=3, target_type="question", grade="good",
            created_at=this_monday_dt - timedelta(days=2)))
        self.session.commit()

        result = await self.svc.weekly(1, self.db)
        self.assertEqual(result["this_week"]["answered"], 3)
        self.assertEqual(result["this_week"]["correct"], 2)
        self.assertEqual(result["this_week"]["mastered_nodes"], 1)  # 仅 A 达 3.0 线
        self.assertEqual(result["this_week"]["stuck_resolved"], 1)
        self.assertEqual(result["this_week"]["review_done"], 2)
        self.assertEqual(result["last_week"]["answered"], 2)
        self.assertEqual(result["last_week"]["correct"], 1)
        self.assertEqual(result["last_week"]["mastered_nodes"], 1)  # C 有作答且当前 4.0（近似口径）
        self.assertEqual(result["last_week"]["stuck_resolved"], 1)
        self.assertEqual(result["last_week"]["review_done"], 1)

    def _seed_record_this_week(self, istrue: bool, node: str):
        from datetime import datetime as _dtc, time as _t
        monday = _monday_of(_utcnow().date())
        created = _dtc.combine(monday, _t.min) + timedelta(days=_utcnow().weekday(), hours=10)
        self.session.add(ExerciseRecord(
            question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name=node,
            do_stu_answer="A", do_isTrue=istrue, created_at=created))

    def _seed_record_last_week(self, node: str, istrue: bool = False):
        from datetime import datetime as _dtc, time as _t
        monday = _monday_of(_utcnow().date())
        created = _dtc.combine(monday, _t.min) - timedelta(days=2)  # 上周六，恒在上周窗口内
        self.session.add(ExerciseRecord(
            question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name=node,
            do_stu_answer="A", do_isTrue=istrue, created_at=created))

    async def test_weekly_offset_looks_back(self):
        from datetime import datetime as _dtc, time as _t
        monday = _monday_of(_utcnow().date())
        created = _dtc.combine(monday, _t.min) - timedelta(days=3)  # 上周（相对当前周恒成立）
        self.session.add(ExerciseRecord(
            question_id=1, stu_id=1, course_id=1, kg_id=7, kg_node_name="A",
            do_stu_answer="A", do_isTrue=True, created_at=created))
        self.session.commit()
        this = await self.svc.weekly(1, self.db)
        back = await self.svc.weekly(1, self.db, offset=1)
        self.assertEqual(this["this_week"]["answered"], 0)
        self.assertEqual(this["last_week"]["answered"], 1)
        self.assertEqual(back["this_week"]["answered"], 1)  # offset=1 后上周变"本周"

    async def test_weekly_cold_start_zeroes(self):
        result = await self.svc.weekly(1, self.db)
        for week in (result["this_week"], result["last_week"]):
            self.assertEqual(week["answered"], 0)
            self.assertEqual(week["mastered_nodes"], 0)
            self.assertEqual(week["stuck_resolved"], 0)
            self.assertEqual(week["review_done"], 0)
            self.assertEqual(week["minutes"], 0)


class StudyTimeTests(unittest.IsolatedAsyncioTestCase):
    """时长埋点：scene 白名单/单段 clamp/批量上限/日历与周报分钟数聚合。"""

    async def asyncSetUp(self):
        self.engine = make_engine()
        self.session = Session(self.engine)
        self.db = make_db(self.session)
        self.svc = InsightsService()

    async def asyncTearDown(self):
        self.session.close()

    @staticmethod
    def _item(scene="practice", duration=300, minute_of_day=120, meta=None, day_offset=0):
        """锚定"当天零点起第 N 分钟"造段，避开午夜附近 hours_ago 跨天的时界抖动"""
        from datetime import datetime as _dtc, time as _t
        base = (_utcnow() + timedelta(days=day_offset)).date()
        start = _dtc.combine(base, _t.min) + timedelta(minutes=minute_of_day)
        return {
            "scene": scene,
            "duration_seconds": duration,
            "started_at": start,
            "ended_at": start + timedelta(seconds=duration),
            "meta": meta,
        }

    async def test_record_time_scene_whitelist_and_clamp(self):
        items = [
            self._item(scene="practice", duration=1800),
            self._item(scene="chat", duration=600),            # 白名单外跳过
            self._item(scene="review", duration=999999),        # clamp 到 3600
            self._item(scene="knowledge", duration=-5),         # 负值 clamp 到 0（保留行）
        ]
        recorded = await self.svc.record_time(1, self.db, items)
        self.assertEqual(recorded, 3)
        rows = self.session.query(StudyTimeLog).all()
        self.assertEqual(len(rows), 3)
        by_scene = {r.scene: r.duration_seconds for r in rows}
        self.assertEqual(by_scene["practice"], 1800)
        self.assertEqual(by_scene["review"], 3600)
        self.assertEqual(by_scene["knowledge"], 0)

    async def test_record_time_batch_cap_and_bad_time_skipped(self):
        items = [self._item(duration=60, minute_of_day=i + 1) for i in range(60)]
        items.append({"scene": "practice", "duration_seconds": 60,
                      "started_at": "not-a-date", "ended_at": None})
        recorded = await self.svc.record_time(1, self.db, items)
        self.assertEqual(recorded, 50)  # 批量上限 50；坏时间项被跳过
        self.assertEqual(len(self.session.query(StudyTimeLog).all()), 50)

    async def test_record_time_aware_datetime_stripped_to_naive_utc(self):
        """客户端 toISOString() 带 UTC 时区（aware）——剥 tzinfo 转 naive UTC 落库。

        真实缺陷（2026-10-11）：不剥 tzinfo 时 asyncpg 插入 naive 列直接
        DataError，用户浏览器全部时长上报静默丢失。
        """
        from datetime import datetime, timezone, timedelta
        aware_start = datetime.now(timezone.utc) - timedelta(seconds=60)
        aware_end = datetime.now(timezone.utc)
        recorded = await self.svc.record_time(1, self.db, [{
            "scene": "practice", "duration_seconds": 60,
            "started_at": aware_start, "ended_at": aware_end,
        }])
        self.assertEqual(recorded, 1)
        row = self.session.query(StudyTimeLog).one()
        self.assertIsNone(row.started_at.tzinfo)  # naive 落库
        self.assertIsNone(row.ended_at.tzinfo)
        # UTC 对齐：剥的是 tzinfo 不是值（naive 值 == 原 aware 的 UTC 值；
        # 不能用 .timestamp() 比——naive 按本地时区解释会差时区偏移）
        self.assertEqual(
            row.ended_at, aware_end.astimezone(timezone.utc).replace(tzinfo=None))

    async def test_calendar_minutes_bucketed_per_day(self):
        await self.svc.record_time(1, self.db, [
            self._item(duration=1800, minute_of_day=120),
            self._item(scene="review", duration=900, minute_of_day=300),
        ])
        # 昨天一段（day_offset=-1）
        await self.svc.record_time(1, self.db, [
            self._item(scene="knowledge", duration=600, day_offset=-1)])
        result = await self.svc.calendar(1, self.db, weeks=4)
        by_date = {d["date"]: d for d in result["days"]}
        today = _utcnow().date().isoformat()
        yesterday = (_utcnow() - timedelta(days=1)).date().isoformat()
        self.assertEqual(by_date[today]["minutes"], 45)  # (1800+900)//60
        self.assertEqual(by_date[yesterday]["minutes"], 10)

    async def test_weekly_minutes_windows(self):
        await self.svc.record_time(1, self.db, [
            self._item(duration=1200, minute_of_day=600),
            self._item(scene="review", duration=3000, day_offset=-2),
        ])
        result = await self.svc.weekly(1, self.db)
        # day_offset=-2 在本周窗口内的前提是周一距今 ≥2 天；周一当天跑测试会落上周
        monday = _monday_of(_utcnow().date())
        if _utcnow().date() >= monday + timedelta(days=2):
            self.assertGreaterEqual(result["this_week"]["minutes"], 20)
        else:
            self.assertGreaterEqual(
                result["last_week"]["minutes"] + result["this_week"]["minutes"], 20)


if __name__ == "__main__":
    unittest.main()

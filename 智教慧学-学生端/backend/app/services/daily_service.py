"""每日画像 / 每日一题服务 — 每日触达（STATUS 已知问题 1 收口）

口径纪律：
- 快照是纯只读聚合（掌握度账本 + 做题记录），展示层专用，不回写任何账本；
- 每日一题复用既有加权抽题（PracticeService.get_random_new_question，
  薄弱知识点未做题优先、冷启动中值随机），不引入第二套抽题逻辑；
- 时钟统一 UTC（与 consolidation_service 的 _utcnow 同纪律），日切按 UTC；
- 幂等：每学生每天至多一行（唯一约束），当日行缺失时惰性生成——
  定时任务（ai APScheduler → /api/internal/daily/refresh）只是预热，
  本机凌晨不开机也不穿帮。
"""
from app.core.unit_of_work import commit_or_flush, reset_session_after_error
import logging
import math
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select, or_, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.graph_snapshot import GraphUnavailable, load_graph_snapshot
from app.services.kg_identity import same_identity

from app.models.course import Course
from app.models.daily import DailyProfile, DailyQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.question import Question
from app.services.practice_service import PracticeService, OBJECTIVE_TYPES, FILL_TYPES, QA_TYPES
from app.services.mastery_service import MasteryService

logger = logging.getLogger(__name__)

WEAK_TOP_LIMIT = 5


def _utcnow() -> datetime:
    """naive UTC，与账本/SM-2 调度同时钟"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DailyService:
    @staticmethod
    def _question_valid(question, course, data):
        if question.course_id != course.course_id or question.kg_id != course.kg_id:
            return False
        if course.kg_id is None or not question.kg_node_name:
            return True
        nodes = [n for n in (data or {}).get("nodes", []) if n.get("name") == question.kg_node_name]
        return len(nodes) == 1 and (not question.kg_node_uid or not nodes[0].get("uid")
                                   or question.kg_node_uid == nodes[0]["uid"])

    async def _scope(self, db):
        courses = (await db.scalars(select(Course).where(
            Course.course_name == "数据结构").order_by(Course.course_id))).all()
        data_by_course = {}
        svc = MasteryService()
        for course in courses:
            graph = await svc._get_graph(course, db)
            if graph:
                try:
                    data_by_course[course.course_id] = (
                        await load_graph_snapshot(graph, svc._fetch_graph_data)
                    ).data
                except GraphUnavailable:
                    data_by_course[course.course_id] = None
        # 快照只记录身份签名；换绑、改名、UID变化或上游失效后不沿用旧图快照。
        signature = [[c.course_id, c.kg_id, sorted(
            [[n.get("name") or "", n.get("uid") or ""] for n in
             (data_by_course.get(c.course_id) or {}).get("nodes", [])]),
             sorted([[e.get("source") or "", e.get("target") or "", e.get("relationship_name") or ""]
                     for e in (data_by_course.get(c.course_id) or {}).get("edges", [])]),
             data_by_course.get(c.course_id) is not None]
            for c in courses]
        return courses, data_by_course, signature

    @staticmethod
    def _judged(record, question):
        if question.question_type in OBJECTIVE_TYPES:
            return record.do_isTrue
        if question.question_type in FILL_TYPES | QA_TYPES:
            score = record.do_score
            if not isinstance(score, bool) and isinstance(score, (int, float)) and math.isfinite(score) and 0 <= score <= 10:
                return score >= 6
        return None

    async def build_profile_snapshot(self, student_id: int, db: AsyncSession, *, scope=None) -> dict:
        """聚合学生画像快照：分课程掌握概况 + 薄弱 Top5 + 昨日/今日做题统计"""
        today = _utcnow().date()
        yesterday = today - timedelta(days=1)
        yesterday_start = datetime.combine(yesterday, time.min)
        today_start = datetime.combine(today, time.min)
        courses, data_by_course, signature = scope or await self._scope(db)
        by_course = {c.course_id: c for c in courses}
        nodes_by_course = {}
        for cid, data in data_by_course.items():
            nodes = {}
            for node in (data or {}).get("nodes", []):
                nodes.setdefault(node.get("name"), []).append(node)
            nodes_by_course[cid] = nodes

        # 分课程掌握与薄弱 Top5（只算有作答记录的节点；P2：先过时间衰减，按衰减值取最弱）
        from app.services.mastery_service import effective_degree
        now = _utcnow()
        mastery_rows = (await db.scalars(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == student_id,
                StudentKnowledgeMastery.answered_count > 0,
            )
        )).all()
        sum_by_course: dict[int, list[float]] = {}
        collected: dict[int, list[tuple[float, str]]] = {}
        for row in mastery_rows:
            course = by_course.get(row.course_id)
            nodes = nodes_by_course.get(row.course_id, {}).get(row.kg_node_name, [])
            if course is None or course.kg_id is None or row.kg_id != course.kg_id or len(nodes) != 1:
                continue
            if row.kg_node_uid and nodes[0].get("uid") and row.kg_node_uid != nodes[0]["uid"]:
                continue
            degree = effective_degree(
                row.kg_degree, row.answered_count,
                getattr(row, "last_answered_at", None), now,
            )
            sum_by_course.setdefault(row.course_id, []).append(degree)
            collected.setdefault(row.course_id, []).append((degree, row.kg_node_name))
        weak_by_course: dict[int, list[dict]] = {}
        for cid, items in collected.items():
            items.sort(key=lambda t: t[0])
            weak_by_course[cid] = [{"node": n, "mastery": round(d / 5, 2)}
                                   for d, n in items[:WEAK_TOP_LIMIT]]

        # 课程进度（掌握度聚合链路维护的 course_process）
        process_by_course = {}
        for course in courses:
            data = data_by_course.get(course.course_id)
            if data is not None:
                try:
                    hierarchy = await MasteryService().get_mastery_hierarchy(
                        student_id, course.course_id, db, graph_data=data)
                except GraphUnavailable:
                    # 图谱不可用时跳过该课程进度，不把故障写成 0 进度。
                    continue
                process_by_course[course.course_id] = hierarchy["course_process"]

        # 昨日 + 今日统计：先取每题最大do_id，再核对身份/判分/UTC日期；
        # 不能在日期或身份过滤后回退较旧行，重做覆盖也不伪装完整事件历史。
        recent_records = (await db.execute(
            select(ExerciseRecord, Question).join(Question,
                Question.question_id == ExerciseRecord.question_id).where(
                ExerciseRecord.stu_id == student_id,
            )
        )).all()
        course_stats: dict[str, list[int]] = {}
        latest = {}
        for record, question in recent_records:
            if question.question_id not in latest or record.do_id > latest[question.question_id][0].do_id:
                latest[question.question_id] = (record, question)
        for record, question in latest.values():
            course = by_course.get(question.course_id)
            if (course is None
                    or not self._question_valid(question, course, data_by_course.get(course.course_id))
                    or (record.course_id, record.kg_id) != (question.course_id, question.kg_id)
                    or not same_identity(record.kg_node_name, record.kg_node_uid,
                                         question.kg_node_name, question.kg_node_uid)):
                continue
            judged = self._judged(record, question)
            if judged is None or not yesterday_start <= record.created_at < datetime.combine(today + timedelta(days=1), time.min):
                continue
            is_today = record.created_at >= today_start
            key = f"{'today' if is_today else 'yesterday'}_{record.course_id}"
            total, correct = course_stats.get(key, [0, 0])
            course_stats[key] = [total + 1, correct + int(judged)]

        snapshot_courses = []
        for course in courses:
            degrees = sum_by_course.get(course.course_id, [])
            y_total, y_correct = course_stats.get(f"yesterday_{course.course_id}", [0, 0])
            t_total, t_correct = course_stats.get(f"today_{course.course_id}", [0, 0])
            process = process_by_course.get(course.course_id)
            snapshot_courses.append({
                "course_id": course.course_id,
                "course_name": course.course_name,
                "mastery_avg": round(sum(degrees) / len(degrees) / 5, 2) if degrees else None,
                "process": round(float(process), 2) if process is not None else None,
                "weak_top": weak_by_course.get(course.course_id, []),
                "answered_yesterday": y_total,
                "correct_yesterday": y_correct,
                "answered_today": t_total,
                "correct_today": t_correct,
            })

        return {
            "identity_scope": signature,
            "courses": snapshot_courses,
            "generated_at": _utcnow().isoformat(timespec="seconds"),
        }

    async def pick_daily_question(self, student_id: int, db: AsyncSession, *, scope=None) -> DailyQuestion | None:
        """从学生第一门课程加权抽一题（复用"为你推荐"口径），抽不到（全部做完）返回 None"""
        courses, data_by_course, _ = scope or await self._scope(db)
        if not courses:
            return None
        course = courses[0]
        course_id = course.course_id
        candidates = (await db.scalars(select(Question).where(Question.course_id == course_id))).all()
        allowed = [q.question_id for q in candidates if self._question_valid(
            q, course, data_by_course.get(course_id))]
        question = await PracticeService().get_random_new_question(student_id, course_id, db,
                                                                   allowed_question_ids=allowed)
        if question is None:
            return None
        return DailyQuestion(
            stu_id=student_id, question_date=_utcnow().date(),
            course_id=course_id, question_id=question.question_id,
        )

    async def ensure_today(self, student_id: int, db: AsyncSession, *, scope=None) -> None:
        """当日画像/一题缺失则生成（幂等，唯一约束冲突静默让位并发方）"""
        today = _utcnow().date()
        scope = scope or await self._scope(db)
        has_profile = (await db.scalars(
            select(DailyProfile.id).where(
                DailyProfile.stu_id == student_id, DailyProfile.profile_date == today,
            ).limit(1)
        )).first() is not None
        if not has_profile:
            snapshot = await self.build_profile_snapshot(student_id, db, scope=scope)
            try:
                db.add(DailyProfile(stu_id=student_id, profile_date=today, snapshot=snapshot))
                await commit_or_flush(db)
            except IntegrityError:
                await reset_session_after_error(db)

        has_question = (await db.scalars(
            select(DailyQuestion.id).where(
                DailyQuestion.stu_id == student_id, DailyQuestion.question_date == today,
            ).limit(1)
        )).first() is not None
        if not has_question:
            daily = await self.pick_daily_question(student_id, db, scope=scope)
            if daily is not None:
                try:
                    db.add(daily)
                    await commit_or_flush(db)
                except IntegrityError:
                    await reset_session_after_error(db)

    async def invalidate_today(self, student_id: int, db: AsyncSession, *, commit: bool = True) -> None:
        """当日画像快照失效（做题判分后调用）：下次 GET /api/daily/today 惰性重算。

        只删画像不动每日一题（当日一题固定不变，答完不换题）；
        无当日行时零副作用；失败由调用方安静降级。
        回执/任务事务内调用时传 ``commit=False``，由外层 UnitOfWork 统一提交。
        """
        today = _utcnow().date()
        rows = (await db.scalars(
            select(DailyProfile).where(
                DailyProfile.stu_id == student_id, DailyProfile.profile_date == today,
            )
        )).all()
        if not rows:
            return
        for row in rows:
            await db.delete(row)
        if commit:
            await commit_or_flush(db)
        else:
            await db.flush()

    async def get_today(self, student_id: int, db: AsyncSession) -> dict:
        """当日画像 + 每日一题（含实时做题状态），供 GET /api/daily/today"""
        scope = await self._scope(db)
        await self.ensure_today(student_id, db, scope=scope)
        today = _utcnow().date()
        today_start = datetime.combine(today, time.min)

        profile = (await db.scalars(
            select(DailyProfile).where(
                DailyProfile.stu_id == student_id, DailyProfile.profile_date == today,
            ).limit(1)
        )).first()
        if profile is not None and profile.snapshot.get("identity_scope") != scope[2]:
            profile.snapshot = await self.build_profile_snapshot(student_id, db, scope=scope)
            await commit_or_flush(db)

        daily = (await db.scalars(
            select(DailyQuestion).where(
                DailyQuestion.stu_id == student_id, DailyQuestion.question_date == today,
            ).limit(1)
        )).first()

        question_payload = None
        if daily is not None:
            q = (await db.scalars(
                select(Question).join(Course, Course.course_id == Question.course_id).where(
                    Question.question_id == daily.question_id,
                    Question.course_id == daily.course_id,
                    Course.course_name == "数据结构", or_(Question.kg_id == Course.kg_id,
                        and_(Question.kg_id.is_(None), Course.kg_id.is_(None)))).limit(1)
            )).first()
            course = next((c for c in scope[0] if c.course_id == daily.course_id), None)
            if q is not None and course is not None and self._question_valid(q, course, scope[1].get(course.course_id)):
                # 实时核对当日是否已作答（不落库存，避免状态漂移）
                latest = (await db.scalars(
                    select(ExerciseRecord).where(
                        ExerciseRecord.stu_id == student_id,
                        ExerciseRecord.question_id == daily.question_id,
                    ).order_by(ExerciseRecord.do_id.desc()).limit(1)
                )).first()
                answered_today = bool(
                    latest is not None
                    and today_start <= latest.created_at < today_start + timedelta(days=1)
                    and (latest.course_id, latest.kg_id) == (q.course_id, q.kg_id)
                    and same_identity(latest.kg_node_name, latest.kg_node_uid,
                                      q.kg_node_name, q.kg_node_uid)
                    and self._judged(latest, q) is not None
                )
                question_payload = {
                    "question_id": q.question_id,
                    "question_description": q.question_description,
                    "question_type": q.question_type,
                    "question_difficulty": q.question_difficulty,
                    "kg_node_name": q.kg_node_name,
                    "course_id": q.course_id,
                    "answered_today": answered_today,
                }

        return {
            "date": today.isoformat(),
            "profile": profile.snapshot if profile else None,
            "question": question_payload,
        }

    async def refresh_all(self, db: AsyncSession) -> dict:
        """内部刷新入口（定时任务预热）：遍历全部学生 ensure_today"""
        from app.models.user import Student
        stu_ids = list((await db.scalars(select(Student.stu_id))).all())
        ok, fail = 0, 0
        for stu_id in stu_ids:
            try:
                await self.ensure_today(int(stu_id), db)
                ok += 1
            except Exception:
                fail += 1
                logger.exception("每日触达刷新失败 stu_id=%s", stu_id)
        return {"students": len(stu_ids), "ok": ok, "fail": fail}

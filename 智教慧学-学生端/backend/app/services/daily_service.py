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
import logging
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.course import Course
from app.models.daily import DailyProfile, DailyQuestion
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.models.question import Question
from app.services.practice_service import PracticeService

logger = logging.getLogger(__name__)

WEAK_TOP_LIMIT = 5


def _utcnow() -> datetime:
    """naive UTC，与账本/SM-2 调度同时钟"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DailyService:
    async def build_profile_snapshot(self, student_id: int, db: AsyncSession) -> dict:
        """聚合学生画像快照：分课程掌握概况 + 薄弱 Top5 + 昨日/今日做题统计"""
        today = _utcnow().date()
        yesterday = today - timedelta(days=1)
        yesterday_start = datetime.combine(yesterday, time.min)
        today_start = datetime.combine(today, time.min)
        courses = (await db.scalars(select(Course).order_by(Course.course_id))).all()

        # 分课程掌握与薄弱 Top5（只算有作答记录的节点，与画像注入口径一致）
        mastery_rows = (await db.scalars(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == student_id,
                StudentKnowledgeMastery.answered_count > 0,
            ).order_by(StudentKnowledgeMastery.kg_degree.asc())
        )).all()
        sum_by_course: dict[int, list[float]] = {}
        weak_by_course: dict[int, list[dict]] = {}
        for row in mastery_rows:
            degree = float(row.kg_degree or 0)
            sum_by_course.setdefault(row.course_id, []).append(degree)
            nodes = weak_by_course.setdefault(row.course_id, [])
            if len(nodes) < WEAK_TOP_LIMIT:
                nodes.append({"node": row.kg_node_name, "mastery": round(degree / 5, 2)})

        # 课程进度（掌握度聚合链路维护的 course_process）
        process_rows = (await db.scalars(
            select(StudentCourseMastery).where(StudentCourseMastery.stu_id == student_id)
        )).all()
        process_by_course = {row.course_id: row.course_process for row in process_rows}

        # 昨日 + 今日做题统计（UTC 日切；拉明细行 Python 聚合，
        # 与 get_question_status 的逐行判口径一致；今日段由判分钩子失效快照后反映最新）
        recent_records = (await db.scalars(
            select(ExerciseRecord).where(
                ExerciseRecord.stu_id == student_id,
                ExerciseRecord.created_at >= yesterday_start,
            )
        )).all()
        course_stats: dict[int, list[int]] = {}
        for record in recent_records:
            is_today = record.created_at >= today_start
            key = f"{'today' if is_today else 'yesterday'}_{record.course_id}"
            total, correct = course_stats.get(key, [0, 0])
            course_stats[key] = [total + 1, correct + (1 if record.do_isTrue else 0)]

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
            "courses": snapshot_courses,
            "generated_at": _utcnow().isoformat(timespec="seconds"),
        }

    async def pick_daily_question(self, student_id: int, db: AsyncSession) -> DailyQuestion | None:
        """从学生第一门课程加权抽一题（复用"为你推荐"口径），抽不到（全部做完）返回 None"""
        first_mastery = (await db.scalars(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == student_id,
            ).order_by(StudentKnowledgeMastery.course_id.asc()).limit(1)
        )).first()
        if first_mastery is not None:
            course_id = first_mastery.course_id
        else:
            # 冷启动无账本记录：退到第一门课程（单科平台即唯一课程）
            course = (await db.scalars(select(Course).order_by(Course.course_id).limit(1))).first()
            if course is None:
                return None
            course_id = course.course_id
        question = await PracticeService().get_random_new_question(student_id, course_id, db)
        if question is None:
            return None
        return DailyQuestion(
            stu_id=student_id, question_date=_utcnow().date(),
            course_id=course_id, question_id=question.question_id,
        )

    async def ensure_today(self, student_id: int, db: AsyncSession) -> None:
        """当日画像/一题缺失则生成（幂等，唯一约束冲突静默让位并发方）"""
        today = _utcnow().date()
        has_profile = (await db.scalars(
            select(DailyProfile.id).where(
                DailyProfile.stu_id == student_id, DailyProfile.profile_date == today,
            ).limit(1)
        )).first() is not None
        if not has_profile:
            snapshot = await self.build_profile_snapshot(student_id, db)
            try:
                db.add(DailyProfile(stu_id=student_id, profile_date=today, snapshot=snapshot))
                await db.commit()
            except IntegrityError:
                await db.rollback()

        has_question = (await db.scalars(
            select(DailyQuestion.id).where(
                DailyQuestion.stu_id == student_id, DailyQuestion.question_date == today,
            ).limit(1)
        )).first() is not None
        if not has_question:
            daily = await self.pick_daily_question(student_id, db)
            if daily is not None:
                try:
                    db.add(daily)
                    await db.commit()
                except IntegrityError:
                    await db.rollback()

    async def invalidate_today(self, student_id: int, db: AsyncSession) -> None:
        """当日画像快照失效（做题判分后调用）：下次 GET /api/daily/today 惰性重算。

        只删画像不动每日一题（当日一题固定不变，答完不换题）；
        无当日行时零副作用；失败由调用方安静降级。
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
        await db.commit()

    async def get_today(self, student_id: int, db: AsyncSession) -> dict:
        """当日画像 + 每日一题（含实时做题状态），供 GET /api/daily/today"""
        await self.ensure_today(student_id, db)
        today = _utcnow().date()
        today_start = datetime.combine(today, time.min)

        profile = (await db.scalars(
            select(DailyProfile).where(
                DailyProfile.stu_id == student_id, DailyProfile.profile_date == today,
            ).limit(1)
        )).first()

        daily = (await db.scalars(
            select(DailyQuestion).where(
                DailyQuestion.stu_id == student_id, DailyQuestion.question_date == today,
            ).limit(1)
        )).first()

        question_payload = None
        if daily is not None:
            q = (await db.scalars(
                select(Question).where(Question.question_id == daily.question_id).limit(1)
            )).first()
            if q is not None:
                # 实时核对当日是否已作答（不落库存，避免状态漂移）
                answered_today = (await db.scalars(
                    select(ExerciseRecord.do_id).where(
                        ExerciseRecord.stu_id == student_id,
                        ExerciseRecord.question_id == daily.question_id,
                        ExerciseRecord.created_at >= today_start,
                    ).limit(1)
                )).first() is not None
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

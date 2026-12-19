"""学习日历 / 周报 — 纵向触达（docs/plans/一人一课-学习日历与周报-纵向触达.md）

口径纪律（立项拍板记录 2026-10-11）：
- 聚合一律从明细表实时计算（exercise_records 是唯一作答真相），
  不读 daily_profiles 快照（快照是时点值且当日不回刷）；
- 日切 UTC（与账本 / SM-2 调度同时钟）；周起始为周一（UTC 周）；
- streak = 连续"有作答"天数（宽口径）：今天未作答时从昨天回溯，不断签；
- "新掌握知识点"= 窗口内有作答且当前 kg_degree≥3.0（0.6 档）的知识点数——
  无掌握度历史快照，严格"首次达到"不可回溯，属近似口径（界面明牌）；
- 卡点解决数按 stuck_points.updated_at 落在窗口内近似（resolved 状态变更触发 onupdate）；
- 复习完成数取 review_grade_log 流水（2026-10-11 起积累），此前日期如实为 0。

聚合模式与 daily_service 同款：拉明细行 + Python 分桶（跨 SQLite/PG 可复算）。
"""
from app.core.config import settings
from app.core.unit_of_work import commit_or_flush
from datetime import date, datetime, time, timedelta, timezone
import math

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consolidation import ReviewGradeLog, StuckPoint
from app.models.exercise_record import ExerciseRecord
from app.models.learning import StudentKnowledgeMastery
from app.models.study_time import SCENES, StudyTimeLog
from app.models.course import Course
from app.services.course_scope import load_scope, matches
from app.services.learning_process_service import process_recording_allowed
from app.services.learning_result_rules import is_skipped_record


def _correct(record):
    if isinstance(record.do_isTrue, bool):
        return record.do_isTrue
    score = record.do_score
    return bool(isinstance(score, (int, float)) and not isinstance(score, bool)
                and math.isfinite(score) and 6 <= score <= 10)

STATUS_RESOLVED = "resolved"
# "已掌握"档线：kg_degree 5 分制下 3.0 分（=归一 0.6，接近染色绿档下沿的近似口径）
MASTERY_BAR = 3.0
MAX_WEEKS = 53
MAX_OFFSET = 52
# 时长埋点闸门（口径见 models/study_time.py 与立项文档）：单段服务端 clamp、批量上限
MAX_TIME_SEGMENT_SECONDS = 3600
MAX_TIME_BATCH = 50


def _utcnow() -> datetime:
    """naive UTC，与账本 / SM-2 调度同时钟"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _monday_of(day: date) -> date:
    """该日期所在 UTC 周的周一（周起始=周一，拍板记录）"""
    return day - timedelta(days=day.weekday())


class InsightsService:
    async def record_time(self, student_id: int, db: AsyncSession, items: list[dict]) -> int:
        """批量落学习时长流水：非法项安静跳过（scene 白名单/时长 clamp/批量上限）。

        服务端 clamp ≤3600s 是防虚增第二闸（第一闸在客户端 30min 封顶）；
        上报是锦上添花的非关键路径，任何单条非法都不影响其余条目落库。
        """
        clean = []
        recording = await process_recording_allowed(db, student_id)
        effective_cap = int(getattr(settings, "LEARNING_EFFECTIVE_TIME_CAP_SECONDS", 600) or 600)
        for raw in items[:MAX_TIME_BATCH]:
            scene = (raw.get("scene") or "").strip()
            if scene not in SCENES:
                continue
            try:
                duration = int(raw.get("duration_seconds") or 0)
                started_at = raw.get("started_at")
                ended_at = raw.get("ended_at")
                if not isinstance(started_at, datetime) or not isinstance(ended_at, datetime):
                    continue
            except (TypeError, ValueError):
                continue
            duration = max(0, min(duration, MAX_TIME_SEGMENT_SECONDS))
            # 客户端 toISOString() 带 UTC 时区（aware），PG 列 naive——剥 tzinfo 转
            # naive UTC（与全库 UTC 时钟纪律一致）；不剥插入直接 DataError 丢数据
            if started_at.tzinfo is not None:
                started_at = started_at.astimezone(timezone.utc).replace(tzinfo=None)
            if ended_at.tzinfo is not None:
                ended_at = ended_at.astimezone(timezone.utc).replace(tzinfo=None)
            question_id = None
            effective_seconds = None
            effective_capped = False
            if recording:
                raw_qid = raw.get("question_id")
                if isinstance(raw_qid, int) and not isinstance(raw_qid, bool) and 0 < raw_qid < 2**63:
                    question_id = raw_qid
                raw_effective = raw.get("effective_seconds")
                if raw_effective is not None:
                    try:
                        eff = int(raw_effective)
                    except (TypeError, ValueError):
                        eff = None
                    if eff is not None:
                        effective_capped = bool(raw.get("effective_capped")) or eff > effective_cap
                        effective_seconds = max(0, min(eff, effective_cap))
            clean.append(StudyTimeLog(
                stu_id=student_id,
                scene=scene,
                duration_seconds=duration,
                question_id=question_id,
                effective_seconds=effective_seconds,
                effective_capped=effective_capped,
                started_at=started_at,
                ended_at=ended_at,
                meta=raw.get("meta") if isinstance(raw.get("meta"), dict) else None,
            ))
        for row in clean:
            db.add(row)
        if clean:
            await commit_or_flush(db)
        return len(clean)

    async def calendar(self, student_id: int, db: AsyncSession, weeks: int = 26) -> dict:
        """热力日历数据：近 N 周按日做题聚合 + 连续作答天数（streak）。"""
        weeks = max(1, min(weeks, MAX_WEEKS))
        today = _utcnow().date()
        first_day = today - timedelta(days=weeks * 7 - 1)
        start = _monday_of(first_day)  # 网格按周一列对齐
        start_dt = datetime.combine(start, time.min)

        rows = (await db.execute(
            select(ExerciseRecord).where(
                ExerciseRecord.stu_id == student_id,
                ExerciseRecord.created_at >= start_dt,
            )
        )).scalars().all()
        buckets: dict[str, dict] = {}
        for record in rows:
            if is_skipped_record(record):
                continue
            day = buckets.setdefault(record.created_at.date().isoformat(), {"answered": 0, "correct": 0, "minutes": 0})
            day["answered"] += 1
            if _correct(record):
                day["correct"] += 1

        # 学习时长（页面可见时长近似，time-on-task 埋点）：按日聚合分钟数
        time_rows = (await db.execute(
            select(StudyTimeLog.started_at, StudyTimeLog.duration_seconds).where(
                StudyTimeLog.stu_id == student_id,
                StudyTimeLog.started_at >= start_dt,
            )
        )).all()
        for started_at, duration_seconds in time_rows:
            day = buckets.setdefault(started_at.date().isoformat(), {"answered": 0, "correct": 0, "minutes": 0})
            day["minutes"] += int(duration_seconds or 0)

        days = []
        cursor = start
        while cursor <= today:
            b = buckets.get(cursor.isoformat(), {})
            days.append({
                "date": cursor.isoformat(),
                "answered": b.get("answered", 0),
                "correct": b.get("correct", 0),
                "minutes": b.get("minutes", 0) // 60,
            })
            cursor += timedelta(days=1)
        return {
            "start_date": start.isoformat(),
            "today": today.isoformat(),
            "days": days,
            "streak": self._streak(buckets, today),
        }

    async def weekly(self, student_id: int, db: AsyncSession, offset: int = 0) -> dict:
        """周报：本周（可回看 offset 周）vs 上周的六个指标对比块。"""
        offset = max(0, min(offset, MAX_OFFSET))
        today = _utcnow().date()
        this_monday = _monday_of(today) - timedelta(weeks=offset)
        last_monday = this_monday - timedelta(weeks=1)
        window_start = datetime.combine(last_monday, time.min)
        this_start = datetime.combine(this_monday, time.min)
        this_end = this_start + timedelta(days=7)
        last_end = this_start

        records = (await db.scalars(
            select(ExerciseRecord).where(
                ExerciseRecord.stu_id == student_id,
                ExerciseRecord.created_at >= window_start,
            )
        )).all()
        this_answered, this_correct, this_nodes = self._agg(records, this_start, this_end)
        last_answered, last_correct, last_nodes = self._agg(records, window_start, last_end)

        # 学习时长（time-on-task 埋点）：两窗口分钟数
        time_rows = (await db.execute(
            select(StudyTimeLog.started_at, StudyTimeLog.duration_seconds).where(
                StudyTimeLog.stu_id == student_id,
                StudyTimeLog.started_at >= window_start,
            )
        )).all()
        this_minutes = sum(
            int(d or 0) for started, d in time_rows if this_start <= started < this_end
        ) // 60
        last_minutes = sum(
            int(d or 0) for started, d in time_rows if window_start <= started < last_end
        ) // 60

        mastered_by_name = await self._mastery_map(student_id, db, this_nodes | last_nodes)
        stuck_by_week = await self._stuck_resolved_counts(
            student_id, db, [(this_start, this_end), (window_start, last_end)])
        review_by_week = await self._review_done_counts(
            student_id, db, [(this_start, this_end), (window_start, last_end)])

        return {
            "week_start": this_monday.isoformat(),
            "this_week": {
                "answered": this_answered,
                "correct": this_correct,
                "mastered_nodes": self._count_mastered(this_nodes, mastered_by_name),
                "stuck_resolved": stuck_by_week[0],
                "review_done": review_by_week[0],
                "minutes": this_minutes,
            },
            "last_week": {
                "answered": last_answered,
                "correct": last_correct,
                "mastered_nodes": self._count_mastered(last_nodes, mastered_by_name),
                "stuck_resolved": stuck_by_week[1],
                "review_done": review_by_week[1],
                "minutes": last_minutes,
            },
        }

    @staticmethod
    def _agg(records: list, start: datetime, end: datetime) -> tuple[int, int, set]:
        answered = correct = 0
        nodes: set = set()
        for r in records:
            if start <= r.created_at < end:
                if is_skipped_record(r):
                    continue
                answered += 1
                if _correct(r):
                    correct += 1
                if r.kg_node_name:
                    nodes.add((r.course_id, r.kg_id, r.kg_node_name))
        return answered, correct, nodes

    async def _mastery_map(self, student_id: int, db: AsyncSession, names: set) -> dict:
        """知识点名 → 当前最高掌握度（5 分制；同名跨课程取最高，避免低估）"""
        if not names:
            return {}
        rows = (await db.scalars(
            select(StudentKnowledgeMastery).where(
                StudentKnowledgeMastery.stu_id == student_id,
                StudentKnowledgeMastery.answered_count > 0,
            )
        )).all()
        best: dict[str, float] = {}
        scopes = {}
        from app.services.mastery_service import effective_degree
        now = _utcnow()
        for row in rows:
            key = (row.course_id, row.kg_id, row.kg_node_name)
            if key not in names:
                continue
            if row.course_id not in scopes:
                try:
                    scopes[row.course_id] = await load_scope(db, row.course_id)
                except (ValueError, RuntimeError):
                    scopes[row.course_id] = None
            scope = scopes[row.course_id]
            if scope is None or not matches(row, scope[0], scope[2]):
                continue
            degree = effective_degree(
                row.kg_degree, row.answered_count,
                getattr(row, "last_answered_at", None), now,
            )
            best[key] = degree
        return best

    @staticmethod
    def _count_mastered(names: set, mastery_by_name: dict) -> int:
        return sum(1 for n in names if mastery_by_name.get(n, 0.0) >= MASTERY_BAR)

    async def _stuck_resolved_counts(self, student_id: int, db: AsyncSession,
                                     windows: list) -> list[int]:
        counts = []
        for start, end in windows:
            n = await db.scalar(
                select(func.count()).select_from(StuckPoint).where(
                    StuckPoint.stu_id == student_id,
                    StuckPoint.status == STATUS_RESOLVED,
                    StuckPoint.updated_at >= start,
                    StuckPoint.updated_at < end,
                )
            )
            counts.append(int(n or 0))
        return counts

    async def _review_done_counts(self, student_id: int, db: AsyncSession,
                                  windows: list) -> list[int]:
        counts = []
        for start, end in windows:
            n = await db.scalar(
                select(func.count()).select_from(ReviewGradeLog).where(
                    ReviewGradeLog.stu_id == student_id,
                    ReviewGradeLog.created_at >= start,
                    ReviewGradeLog.created_at < end,
                )
            )
            counts.append(int(n or 0))
        return counts

    @staticmethod
    def _streak(buckets: dict, today) -> int:
        """连续有作答天数：今天未作答从昨天回溯（宽口径，鼓励入场不苛责）"""
        cursor = today
        if not buckets.get(cursor.isoformat(), {}).get("answered"):
            cursor -= timedelta(days=1)
        streak = 0
        while buckets.get(cursor.isoformat(), {}).get("answered"):
            streak += 1
            cursor -= timedelta(days=1)
        return streak

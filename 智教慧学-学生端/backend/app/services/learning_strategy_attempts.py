"""教学策略尝试：只读历史与归因报告。

记录来自 P4 提示阶梯；本服务不判分、不写掌握度，也不改变任务或路线。
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.models.consolidation import ReviewGradeLog
from app.models.learning_run import (
    LearningAttempt,
    LearningRun,
    LearningStrategyAttempt,
)
from app.schemas.learning_personalization import LearnerStrategyAttempt
from app.services.learning_run_service import now


def _to_schema(row: LearningStrategyAttempt) -> LearnerStrategyAttempt:
    return LearnerStrategyAttempt(
        strategy=row.strategy,
        scaffold_level=int(row.scaffold_level or 0),
        hint_rung=int(row.hint_rung or 0),
        outcome=str(row.outcome or ""),
        evidence_ref=str(row.evidence_ref or ""),
        created_at=row.created_at,
    )


class LearningStrategyAttemptService:
    """记录和读取策略尝试；写入由 P4 在同一事务内调用。"""

    async def record(self, db, student: int, course_id: int, teaching,
                     attempt) -> LearningStrategyAttempt:
        row = LearningStrategyAttempt(
            stu_id=student,
            course_id=course_id,
            run_id=teaching.run_id,
            anchor_id=None,
            section_uid=teaching.section_uid,
            strategy=attempt.strategy,
            scaffold_level=int(attempt.scaffold_level),
            hint_rung=int(attempt.hint_rung),
            outcome=attempt.outcome,
            evidence_ref=attempt.evidence_ref,
        )
        db.add(row)
        await db.flush()
        return row

    async def list(self, db, student: int, course_id: int, *,
                   anchor_id: str | None = None, limit: int = 20) -> list[LearnerStrategyAttempt]:
        query = select(LearningStrategyAttempt).where(
            LearningStrategyAttempt.stu_id == student,
            LearningStrategyAttempt.course_id == course_id,
        )
        if anchor_id:
            query = query.where(LearningStrategyAttempt.anchor_id == anchor_id)
        rows = (await db.execute(
            query.order_by(LearningStrategyAttempt.created_at.desc(), LearningStrategyAttempt.id.desc())
            .limit(min(max(limit, 1), 100))
        )).scalars().all()
        return [_to_schema(row) for row in rows]

    async def report(self, db, student: int, course_id: int) -> dict:
        """按策略汇总尝试次数、独立通过和受助结果；只读，不做因果结论。"""
        rows = (await db.execute(select(LearningStrategyAttempt).where(
            LearningStrategyAttempt.stu_id == student,
            LearningStrategyAttempt.course_id == course_id,
        ).order_by(LearningStrategyAttempt.created_at.desc()).limit(500))).scalars().all()
        by_strategy: dict[str, dict] = {}
        for row in rows:
            bucket = by_strategy.setdefault(row.strategy, {
                "strategy": row.strategy, "attempts": 0, "independent_correct": 0,
                "assisted_correct": 0, "incorrect": 0, "hint_requested": 0,
                "avg_hint_rung": 0.0, "_rung_total": 0,
            })
            bucket["attempts"] += 1
            bucket["_rung_total"] += int(row.hint_rung or 0)
            outcome = str(row.outcome or "")
            if outcome == "independent_correct":
                bucket["independent_correct"] += 1
            elif outcome == "assisted_correct":
                bucket["assisted_correct"] += 1
            elif outcome == "hint_requested":
                bucket["hint_requested"] += 1
            elif outcome.endswith("incorrect"):
                bucket["incorrect"] += 1
        for bucket in by_strategy.values():
            total = bucket["attempts"]
            bucket["avg_hint_rung"] = round(bucket.pop("_rung_total") / total, 2) if total else 0.0
            bucket["independent_rate"] = (
                round(bucket["independent_correct"] / total, 3) if total else None
            )
        return {
            "course_id": course_id,
            "sample_size": len(rows),
            "by_strategy": sorted(by_strategy.values(), key=lambda item: -item["attempts"]),
            "note": "只做策略使用与结果汇总，不把相关性写成教学因果。",
        }

    async def long_term_report(self, db, student: int, course_id: int, *,
                               window_days: int = 30, limit: int = 200) -> dict:
        """跨后续验证/复习的长期归因；只做时间关联，不写成教学因果。

        - 后续验证：策略尝试之后同课程、同学生的已提交作答；
        - 后续保持：策略尝试之后同课程的复习评分流水；旧日志没有课程字段，
          无法确认归属，不计入课程级保持。
        """
        window_days = min(max(int(window_days), 1), 180)
        cutoff = now() - timedelta(days=window_days)
        attempts = (await db.execute(select(LearningStrategyAttempt).where(
            LearningStrategyAttempt.stu_id == student,
            LearningStrategyAttempt.course_id == course_id,
            LearningStrategyAttempt.created_at >= cutoff,
        ).order_by(LearningStrategyAttempt.created_at.asc()).limit(min(max(limit, 1), 500)))).scalars().all()
        if not attempts:
            return {
                "course_id": course_id, "window_days": window_days,
                "sample_size": 0, "by_strategy": [],
                "note": "窗口内没有策略尝试；不能判断长期效果。",
            }
        attempt_rows = (await db.execute(select(LearningAttempt).join(
            LearningRun, LearningRun.id == LearningAttempt.run_id,
        ).where(
            LearningRun.stu_id == student,
            LearningRun.course_id == course_id,
            LearningAttempt.submitted_at.is_not(None),
            LearningAttempt.submitted_at >= cutoff,
        ).order_by(LearningAttempt.submitted_at.asc()).limit(2000))).scalars().all()
        review_rows = (await db.execute(select(ReviewGradeLog).where(
            ReviewGradeLog.stu_id == student,
            ReviewGradeLog.course_id == course_id,
            ReviewGradeLog.created_at >= cutoff,
        ).order_by(ReviewGradeLog.created_at.asc()).limit(2000))).scalars().all()

        by_strategy: dict[str, dict] = {}
        for attempt in attempts:
            bucket = by_strategy.setdefault(attempt.strategy, {
                "strategy": attempt.strategy, "attempts": 0,
                "followup_attempts": 0, "followup_correct": 0,
                "independent_followup_correct": 0,
                "retention_reviews": 0, "retention_good": 0,
            })
            bucket["attempts"] += 1
            followups = [row for row in attempt_rows
                         if row.submitted_at and row.submitted_at > attempt.created_at]
            bucket["followup_attempts"] += len(followups)
            bucket["followup_correct"] += sum(1 for row in followups if row.correct is True)
            bucket["independent_followup_correct"] += sum(
                1 for row in followups if row.correct is True and not row.assisted
            )
            reviews = [row for row in review_rows if row.created_at > attempt.created_at]
            bucket["retention_reviews"] += len(reviews)
            bucket["retention_good"] += sum(1 for row in reviews if row.grade in ("good", "hard"))
        for bucket in by_strategy.values():
            total = bucket["followup_attempts"]
            bucket["followup_accuracy"] = (
                round(bucket["followup_correct"] / total, 3) if total else None
            )
            bucket["independent_followup_rate"] = (
                round(bucket["independent_followup_correct"] / total, 3) if total else None
            )
            reviews = bucket["retention_reviews"]
            bucket["retention_rate"] = (
                round(bucket["retention_good"] / reviews, 3) if reviews else None
            )
        return {
            "course_id": course_id,
            "window_days": window_days,
            "sample_size": len(attempts),
            "by_strategy": sorted(by_strategy.values(), key=lambda item: -item["attempts"]),
            "note": ("按策略尝试后的同课程作答和复习流水做时间关联；"
                     "旧复习日志无课程字段，不计入课程级保持；"
                     "不能解释为策略因果或掌握度结论。"),
        }

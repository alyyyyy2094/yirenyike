"""教学策略尝试：只读历史与归因报告。

记录来自 P4 提示阶梯；本服务不判分、不写掌握度，也不改变任务或路线。
"""
from __future__ import annotations

from sqlalchemy import select

from app.models.learning_run import LearningStrategyAttempt
from app.schemas.learning_personalization import LearnerStrategyAttempt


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

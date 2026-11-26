"""题目难度校准（CTT p 值）：用作答数据核对静态难度标签。

只读统计，不自动改题库难度；数据不足时明确返回 insufficient。
"""
from __future__ import annotations

from sqlalchemy import case, func, select

from app.models.exercise_record import ExerciseRecord
from app.models.question import Question


def observed_band(p_value: float | None) -> str:
    if p_value is None:
        return "insufficient"
    if p_value >= 0.85:
        return "easy"
    if p_value >= 0.6:
        return "medium"
    if p_value >= 0.4:
        return "hard"
    return "very_hard"


def _row(question: Question, total: int, correct: int, *, min_attempts: int) -> dict:
    p_value = round(correct / total, 3) if total else None
    band = observed_band(p_value)
    label_band = "easy" if question.question_difficulty <= 2 else (
        "medium" if question.question_difficulty == 3 else "hard"
    )
    return {
        "question_id": question.question_id,
        "question_difficulty": question.question_difficulty,
        "label_band": label_band,
        "attempts": total,
        "correct": correct,
        "p_value": p_value,
        "observed_band": band,
        "calibration": ("insufficient" if total < min_attempts else
                        "aligned" if band == label_band else "mismatch"),
    }


async def calibrate_question(db, question_id: int, *, min_attempts: int = 3) -> dict | None:
    question = await db.get(Question, question_id)
    if question is None:
        return None
    total, correct = (await db.execute(select(
        func.count(ExerciseRecord.do_id),
        func.sum(case((ExerciseRecord.do_isTrue.is_(True), 1), else_=0)),
    ).where(ExerciseRecord.question_id == question_id))).one()
    total = int(total or 0)
    correct = int(correct or 0)
    return _row(question, total, correct, min_attempts=min_attempts)


async def calibrate_course(db, course_id: int, *, min_attempts: int = 3,
                           limit: int = 200) -> dict:
    rows = (await db.execute(select(
        Question,
        func.count(ExerciseRecord.do_id).label("attempts"),
        func.sum(case((ExerciseRecord.do_isTrue.is_(True), 1), else_=0)).label("correct"),
    ).join(
        ExerciseRecord, ExerciseRecord.question_id == Question.question_id,
    ).where(
        Question.course_id == course_id,
        ExerciseRecord.do_isTrue.is_not(None),
    ).group_by(Question.question_id).order_by(
        func.count(ExerciseRecord.do_id).desc(), Question.question_id,
    ).limit(min(max(limit, 1), 500)))).all()
    items = [_row(question, int(attempts or 0), int(correct or 0), min_attempts=min_attempts)
             for question, attempts, correct in rows]
    return {
        "course_id": course_id,
        "min_attempts": min_attempts,
        "total": len(items),
        "mismatch": sum(1 for item in items if item["calibration"] == "mismatch"),
        "items": items,
        "note": "CTT p 值只用于难度校准，不自动改题、不影响判分。",
    }

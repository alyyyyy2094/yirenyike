"""答案型工具不靠浏览器传入的活动标识判断是否可用。"""
from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun


async def require_answer_tool_access(db, student: int):
    pending = await db.scalar(
        select(LearningAttempt.id)
        .join(LearningActivity, LearningActivity.id == LearningAttempt.activity_id)
        .join(LearningRun, LearningRun.id == LearningAttempt.run_id)
        .where(
            LearningAttempt.stu_id == student,
            LearningAttempt.status == "open", LearningAttempt.assisted.is_(False),
            LearningActivity.mode == "independent_check",
            LearningRun.status.in_(("active", "paused")),
        ).limit(1)
    )
    if pending is not None:
        raise HTTPException(409, "有一道未受助的独立验证题。请回到当前任务，先确认求助或完成作答。")

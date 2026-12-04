"""SRL 交互式反思：任务前/中/后记录 + 确定性反馈 + 教学策略回流。

反馈只检查反思是否包含可执行信息，不判断学生写得“对不对”，也不写掌握度。
"""
from __future__ import annotations
from app.core.unit_of_work import commit_or_flush

import re

from sqlalchemy import select

from app.models.learning_run import LearningReflection
from app.schemas.learning_personalization import (
    ReflectionCheck,
    ReflectionCreate,
    ReflectionFeedback,
    ReflectionOut,
)

PROMPTS = {
    "before": "开始前：写一句本次目标、打算先做什么、预计几分钟。",
    "during": "进行中：先预测下一步，再写你卡在哪里或用了什么提示。",
    "after": "结束后：用自己的话复述关键区别，并写一个仍不确定的点。",
}

_CHECKS = {
    "before": (
        ("目标", r"目标|学会|弄懂|掌握|搞清楚"),
        ("计划", r"先|步骤|计划|分钟|时间|今天"),
        ("成功标准", r"独立|做对|验证|通过|完成"),
    ),
    "during": (
        ("预测下一步", r"预测|下一步|先想|先猜|如果"),
        ("卡点", r"卡|不会|不确定|为什么|难点"),
        ("策略", r"提示|例子|对照|画|回看|拆"),
    ),
    "after": (
        ("复述关键区别", r"复述|区别|关键|原来|现在明白"),
        ("错误/误区", r"错|误区|混淆|改正|之前"),
        ("下一步", r"下次|再练|还不确定|继续|复习"),
    ),
}

_SUGGESTIONS = {
    "before": "补上目标、第一步和预计时间，系统才能给出更合适的起点。",
    "during": "补一句“我预测下一步是……，因为……”，或写清卡在哪一步。",
    "after": "补一句“原来我错在……，现在用……区分”，再写一个仍不确定的点。",
}


def feedback_for(phase: str, response: str, self_rating: int | None = None) -> ReflectionFeedback:
    text = (response or "").strip()
    checks = _CHECKS.get(phase, ())
    items = []
    met_count = 0
    for label, pattern in checks:
        met = bool(re.search(pattern, text, re.IGNORECASE))
        met_count += int(met)
        items.append(ReflectionCheck(item=label, met=met))
    if self_rating is not None and self_rating <= 2 and met_count > 0:
        met_count = max(0, met_count - 1)
    if met_count >= 2:
        suggestion = "反思已经包含可执行信息，可以按它继续；下次保持同样的具体程度。"
    else:
        missing = "、".join(item.item for item in items if not item.met)[:120]
        suggestion = f"{_SUGGESTIONS.get(phase, '再具体一点。')} 还缺：{missing or '具体步骤'}。"
    next_prompt = {
        "before": "开始后做一小步，再回来写一次预测和卡点。",
        "during": "完成后用自己的话复述关键区别，并写一个仍不确定的点。",
        "after": "下一次开始前，先写目标、第一步和预计分钟。",
    }.get(phase, "继续记录下一步和卡点。")
    return ReflectionFeedback(
        score=min(3, met_count),
        checklist=items,
        suggestion=suggestion[:300],
        next_prompt=next_prompt,
    )


def _out(row: LearningReflection) -> ReflectionOut:
    raw = row.feedback if isinstance(row.feedback, dict) else {}
    try:
        feedback = ReflectionFeedback.model_validate(raw)
    except Exception:
        feedback = ReflectionFeedback()
    return ReflectionOut(
        id=int(row.id), course_id=int(row.course_id), phase=row.phase,
        run_id=row.run_id, section_uid=row.section_uid, prompt=str(row.prompt or ""),
        response=str(row.response or ""), feedback=feedback,
        self_rating=row.self_rating, created_at=row.created_at,
    )


class LearningReflectionService:
    async def create(self, db, student: int, data: ReflectionCreate) -> ReflectionOut:
        feedback = feedback_for(data.phase, data.response, data.self_rating)
        row = LearningReflection(
            stu_id=student, course_id=data.course_id, run_id=data.run_id,
            section_uid=data.section_uid, phase=data.phase,
            prompt=PROMPTS[data.phase], response=data.response.strip(),
            feedback=feedback.model_dump(mode="json"), self_rating=data.self_rating,
        )
        db.add(row)
        await commit_or_flush(db)
        await db.refresh(row)
        return _out(row)

    async def list(self, db, student: int, course_id: int, *,
                   run_id: str | None = None, phase: str | None = None,
                   limit: int = 20) -> list[ReflectionOut]:
        query = select(LearningReflection).where(
            LearningReflection.stu_id == student,
            LearningReflection.course_id == course_id,
        )
        if run_id:
            query = query.where(LearningReflection.run_id == run_id)
        if phase:
            query = query.where(LearningReflection.phase == phase)
        rows = (await db.execute(
            query.order_by(LearningReflection.created_at.desc(), LearningReflection.id.desc())
            .limit(min(max(limit, 1), 50))
        )).scalars().all()
        return [_out(row) for row in rows]

    async def recent(self, db, student: int, course_id: int, *, limit: int = 3) -> list[ReflectionOut]:
        return await self.list(db, student, course_id, limit=limit)

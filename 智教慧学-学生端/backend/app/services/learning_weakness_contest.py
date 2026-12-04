"""弱点异议：记录学生不认同的画像条目，并安排一次核验。

不直接改弱点证据、掌握度或任务；核验仍走原独立验证/复习入口。
"""
from __future__ import annotations
from app.core.unit_of_work import commit_or_flush

from sqlalchemy import select

from app.models.learning_run import LearningWeaknessContest
from app.schemas.learning_personalization import WeaknessContestCreate, WeaknessContestOut
from app.services.learning_weakness_profile import LearningWeaknessProfileService


def _out(row: LearningWeaknessContest) -> WeaknessContestOut:
    return WeaknessContestOut(
        id=int(row.id),
        course_id=int(row.course_id),
        weakness_id=row.weakness_id,
        section_uid=row.section_uid,
        claim=str(row.claim or ""),
        reason=str(row.reason or ""),
        status=row.status,
        resolution=str(row.resolution or ""),
        created_at=row.created_at,
        updated_at=row.updated_at,
        next_probe=("已记录异议；请用一道同形式新题核验，通过后再更新画像。"
                    if row.status == "open" else "异议已处理；证据仍以独立验证为准。"),
    )


class LearningWeaknessContestService:
    async def create(self, db, student: int, data: WeaknessContestCreate) -> WeaknessContestOut:
        profile = await LearningWeaknessProfileService().build(db, student, data.course_id)
        item = next((row for row in profile.weaknesses if row.weakness_id == data.weakness_id), None)
        if item is None:
            raise LookupError("弱点不存在或已解决，不能提出异议")
        existing = (await db.execute(select(LearningWeaknessContest).where(
            LearningWeaknessContest.stu_id == student,
            LearningWeaknessContest.course_id == data.course_id,
            LearningWeaknessContest.weakness_id == data.weakness_id,
            LearningWeaknessContest.status == "open",
        ).order_by(LearningWeaknessContest.id.desc()).limit(1))).scalars().first()
        if existing is not None:
            existing.reason = data.reason or existing.reason
            existing.claim = item.claim
            existing.section_uid = item.section_uid
            await commit_or_flush(db)
            await db.refresh(existing)
            return _out(existing)
        row = LearningWeaknessContest(
            stu_id=student, course_id=data.course_id, weakness_id=data.weakness_id,
            section_uid=item.section_uid, claim=item.claim, reason=data.reason,
            status="open", resolution="",
        )
        db.add(row)
        await commit_or_flush(db)
        await db.refresh(row)
        return _out(row)

    async def list(self, db, student: int, course_id: int, *, limit: int = 50) -> dict:
        rows = (await db.execute(select(LearningWeaknessContest).where(
            LearningWeaknessContest.stu_id == student,
            LearningWeaknessContest.course_id == course_id,
        ).order_by(LearningWeaknessContest.created_at.desc(), LearningWeaknessContest.id.desc())
        .limit(min(max(limit, 1), 100)))).scalars().all()
        return {"course_id": course_id, "items": [_out(row) for row in rows], "total": len(rows)}

    async def resolve(self, db, student: int, contest_id: int, *,
                      status: str, resolution: str = "") -> WeaknessContestOut:
        if status not in {"verified", "upheld", "rejected"}:
            raise ValueError("异议状态只能是 verified/upheld/rejected")
        row = await db.get(LearningWeaknessContest, contest_id)
        if row is None or int(row.stu_id) != int(student):
            raise LookupError("异议不存在")
        row.status = status
        row.resolution = resolution[:40]
        await commit_or_flush(db)
        await db.refresh(row)
        return _out(row)

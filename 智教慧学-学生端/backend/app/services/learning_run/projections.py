"""任务只读投影：诊断、辅导与决策的公开字段；不导入任何任务服务，避免读路径成环。"""
from __future__ import annotations

from sqlalchemy import select

from app.models.learning_run import LearningAgentDecision


def public_diagnosis(row):
    return dict(id=row.id, attempt_id=row.attempt_id, status=row.status, result=row.result,
                error_code=row.error_code, created_at=row.started_at.isoformat(),
                finished_at=row.finished_at.isoformat() if row.finished_at else None)


def public_tutoring(row):
    return dict(id=row.id, activity_id=row.activity_id, attempt_id=row.attempt_id, target_kind=row.target_kind,
                reply_to_id=(row.model_input or {}).get("reply_to_id"), model_reserved=row.model_reserved,
                request_kind=row.request_kind, student_question=row.student_question, status=row.status,
                result=row.result, error_code=row.error_code, created_at=row.started_at.isoformat(),
                finished_at=row.finished_at.isoformat() if row.finished_at else None)


async def public_decisions(db, run):
    rows = (await db.execute(select(LearningAgentDecision).where(
        LearningAgentDecision.run_id == run.id,
        LearningAgentDecision.stu_id == run.stu_id,
    ).order_by(LearningAgentDecision.started_at).execution_options(populate_existing=True))).scalars().all()
    return [dict(id=row.id, status=row.status, evidence_ids=row.evidence_ids, diagnosis_id=row.diagnosis_id,
                 proposal=row.proposal, return_activity_id=row.return_activity_id, error_code=row.error_code)
            for row in rows]

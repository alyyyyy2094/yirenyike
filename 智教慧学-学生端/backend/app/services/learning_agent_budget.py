"""本人锁内统一占用预算；旧计数保守折算，读取不回填或调用模型。"""
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from app.models.learning_run import LearningAgentCall, LearningDiagnosis, LearningTutoring

LIMIT = 12
ROLE_LIMITS = {'planning': 4, 'diagnosis': 4, 'tutoring': 8}


async def usage(db, run):
    calls = list((await db.execute(select(LearningAgentCall).where(
        LearningAgentCall.run_id == run.id, LearningAgentCall.stu_id == run.stu_id)
        .execution_options(populate_existing=True))).scalars().all())
    counts = {'planning': run.planning_requests or 0}
    for role, model in (('diagnosis', LearningDiagnosis), ('tutoring', LearningTutoring)):
        rows = (await db.execute(select(model).where(model.run_id == run.id, model.stu_id == run.stu_id)
            .execution_options(populate_existing=True))).scalars().all()
        counts[role] = sum(bool(r.model_reserved) for r in rows)
    # 旧字段与新审计一一对应，用较大值防止历史缺少统计，也不双计。
    counts = {role: max(counts[role], sum(c.role == role for c in calls)) for role in ROLE_LIMITS}
    total = sum(counts.values())
    return dict(limit=LIMIT, reserved=total, remaining=max(0, LIMIT-total),
        roles={r: max(0, min(ROLE_LIMITS[r]-counts[r], LIMIT-total)) for r in counts}), calls


async def reserve(db, run, role, key, source='manual'):
    state, calls = await usage(db, run)
    existing = next((c for c in calls if c.call_key == key), None)
    if existing:
        raise HTTPException(409, '这次模型请求已预留，发送状态未知时不能重发')
    if state['remaining'] <= 0 or state['roles'][role] <= 0:
        raise HTTPException(409, '模型累计或角色额度已用完，仍可继续原活动')
    row = LearningAgentCall(id=str(uuid4()), stu_id=run.stu_id, run_id=run.id,
        role=role, call_key=key, source=source, status='reserved',
        started_at=datetime.now(timezone.utc).replace(tzinfo=None))
    db.add(row)
    await db.flush()
    return row


async def finish(db, run, key, status, record=None):
    row = (await db.execute(select(LearningAgentCall).where(LearningAgentCall.run_id == run.id,
        LearningAgentCall.stu_id == run.stu_id, LearningAgentCall.call_key == key)
        .execution_options(populate_existing=True))).scalars().first()
    if row:
        row.status = status
        # 输入者必须先验证委托，未知用量不补造0。
        row.usage = record
        row.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)

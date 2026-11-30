"""本人锁内保留调用预留和审计，不以累计次数限制学习交互。"""
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import func, select
from app.models.learning_run import LearningAgentCall, LearningDiagnosis, LearningTutoring

LEGACY_POLICY = dict(total=12, planning=4, diagnosis=4, tutoring=8,
    diagnosis_attempt=2, tutoring_activity=2)


def new_policy():
    from app.core.config import settings
    return {key: getattr(settings, 'LEARNING_AGENT_' + key.upper() + '_LIMIT') for key in LEGACY_POLICY}


def policy(run):
    saved = getattr(run, 'agent_policy', None)
    if saved is None:
        return dict(LEGACY_POLICY)
    if (not isinstance(saved, dict) or set(saved) != set(LEGACY_POLICY) or
        any(type(v) is not int or v < 1 or v > 200 for v in saved.values())):
        raise HTTPException(409, '任务调用策略异常，请先核对记录')
    return dict(saved)


def tutoring_usage(run, rows, activities, state):
    limits = {} if state.get('unlimited') else policy(run)
    reserved = sum(bool(r.model_reserved) for r in rows)
    unlimited = state.get('unlimited', False)
    remaining = None if unlimited else max(0, min(limits['tutoring'] - reserved, state['roles']['tutoring']))
    known = [r.call_record['usage']['model_requests'] for r in rows if r.model_reserved and
             isinstance(r.call_record, dict) and isinstance(r.call_record.get('usage'), dict) and
             type(r.call_record['usage'].get('model_requests')) is int and r.call_record['usage']['model_requests'] in (0, 1)]
    return dict(unlimited=unlimited, limit=state['role_limits']['tutoring'],
        activity_limit=None if unlimited else min(limits['tutoring_activity'], state['role_limits']['tutoring']), reserved=reserved,
        completed=sum(r.status == 'completed' for r in rows), failed=sum(r.status in ('failed', 'stale') for r in rows),
        pending=sum(r.status == 'pending' for r in rows), known_model_requests=sum(known),
        unknown_reservations=reserved-len(known), remaining=remaining,
        remaining_by_activity={a.id: None if unlimited else max(0, min(remaining, limits['tutoring_activity'] -
            sum(bool(r.model_reserved) and r.activity_id == a.id for r in rows))) for a in activities})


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
    counts = {role: max(counts[role], sum(c.role == role for c in calls)) for role in counts}
    total = sum(counts.values())
    return dict(unlimited=True, limit=None, reserved=total, remaining=None,
        role_limits={r: None for r in counts}, roles={r: None for r in counts}), calls


async def reserve(db, run, role, key, source='manual'):
    state, calls = await usage(db, run)
    existing = next((c for c in calls if c.call_key == key), None)
    if existing:
        raise HTTPException(409, '这次模型请求已预留，发送状态未知时不能重发')
    from app.core.config import settings
    daily_limit = settings.LEARNING_AGENT_DAILY_MODEL_LIMIT
    if daily_limit > 0:
        # 0 表示保持历史 unlimited；大于 0 时按学生 UTC 日累计预留数做硬上限。
        day_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
        used = await db.scalar(select(func.count(LearningAgentCall.id)).where(
            LearningAgentCall.stu_id == run.stu_id,
            LearningAgentCall.started_at >= day_start,
        ))
        if (used or 0) >= daily_limit:
            raise HTTPException(429, '今日 Agent 模型调用额度已用完')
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

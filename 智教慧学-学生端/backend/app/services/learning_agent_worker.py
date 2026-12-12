"""数据库持久待办消费者；模型预留后未知结果不自动重发。"""
import asyncio
import logging
from sqlalchemy import select, or_, case
from datetime import timedelta
from app.core.execution_site import owned, site, trace_dispatch
from app.core.account_scope import actor_id
from app.core.database import async_session
from app.core.unit_of_work import commit_or_flush, reset_session_after_error
from app.models.learning_run import LearningAgentDecision, LearningRun
from app.services.learning_agent_decision_service import LearningAgentDecisionService
from app.services.learning_run_service import now

logger = logging.getLogger(__name__)


async def consume_once():
    async with async_session() as db:
        rows = (await db.execute(select(LearningAgentDecision.id, LearningAgentDecision.stu_id)
            .join(LearningRun, LearningRun.id == LearningAgentDecision.run_id).where(
                owned(LearningAgentDecision.execution_site), LearningRun.status != 'paused', or_(LearningAgentDecision.status.in_(('queued', 'waiting_diagnosis')),
                LearningAgentDecision.status.in_(('diagnosing', 'awaiting_patch')) &
                (LearningAgentDecision.started_at < now()-timedelta(seconds=90))))
            .order_by(case((LearningAgentDecision.status == 'queued', 0), else_=1),
                LearningAgentDecision.started_at).limit(20))).all()
    for decision_id, student in rows:
        await process_one(student, decision_id)


async def process_one(student, decision_id):
    token = actor_id.set(student)
    try:
        async with async_session() as db:
            service = LearningAgentDecisionService()
            # process 在学生锁内复核归属，避免额外的无锁预读。
            with trace_dispatch() as audit:
                try:
                    await service.process(db, student, decision_id)
                except Exception:
                    await reset_session_after_error(db)
                    await service.control._lock_student(db, student)
                    row = await service._row(db, student, decision_id)
                    if (row.execution_site or "ecs") != site():
                        return
                    if row.status in ('queued', 'diagnosing', 'waiting_diagnosis', 'awaiting_patch'):
                        row.status, row.error_code = 'failed', 'DECISION_UNAVAILABLE'
                        row.finished_at = now()
                        from app.services.learning_agent_budget import finish
                        run = await service.control._run(db, student, row.run_id)
                        await finish(db, run, 'local:' + row.id, 'failed')
                        await commit_or_flush(db)
                if audit.calls:
                    await service.control._lock_student(db, student)
                    row = await service._row(db, student, decision_id)
                    row.dispatch_trace = [*(row.dispatch_trace or []), *audit.calls][-32:]
                    await commit_or_flush(db)
    finally:
        actor_id.reset(token)


async def consume_forever():
    while True:
        try:
            await consume_once()
        except Exception:
            logger.warning('学习决策待办暂不可读；请核对迁移及数据库连接')
        await asyncio.sleep(2)

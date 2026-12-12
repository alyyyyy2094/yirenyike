"""常驻端只负责发现云端待办。独立短时签名绑定学生、作业类型和唯一标识。"""
import asyncio
import logging
from datetime import timedelta

import httpx
from sqlalchemy import or_, select

from app.core.account_scope import actor_id
from app.core.agentarts_workspace import workspace_session
from app.core.config import settings
from app.core.database import async_session
from app.core.execution_site import CLOUD, site
from app.core.security import create_access_token
from app.models.learning_run import LearningAgentDecision as Decision, LearningRun
from app.models.teaching_runtime import LearningTurn as Turn
from app.services.teaching_runtime.p3.common import utcnow

logger = logging.getLogger(__name__)
AUDIENCE = "agentarts-recovery"
PATH = "_recover"


def pending_turn():
    # 给受理后立即启动的本地协程留出时间，已失效的执行仍由租约互斥。
    now = utcnow()
    return (
        Turn.execution_site == CLOUD, Turn.deleted_at.is_(None),
        or_((Turn.status == "accepted") & (Turn.created_at < now - timedelta(seconds=5)),
            (Turn.status == "running") & or_(Turn.lease_expires_at.is_(None), Turn.lease_expires_at < now)),
    )


def pending_decision():
    return (
        Decision.execution_site == CLOUD, LearningRun.status != "paused",
        or_(Decision.status.in_(("queued", "waiting_diagnosis")),
            Decision.status.in_(("diagnosing", "awaiting_patch")) &
            (Decision.started_at < utcnow() - timedelta(seconds=90))),
    )


def queued():
    return select(Decision).join(LearningRun, LearningRun.id == Decision.run_id).where(*pending_decision())


async def recover_cloud_job(student, kind, job_id):
    if site() != CLOUD:
        return False
    token = actor_id.set(student)
    try:
        async with async_session() as db:
            if kind == "turn":
                from app.services.teaching_runtime.p4 import build_teaching_runtime
                from app.services.teaching_runtime.rollout import runtime_version_for_turn
                turn = await db.scalar(select(Turn).where(
                    Turn.id == job_id, Turn.stu_id == student, *pending_turn()))
                if turn is None:
                    return False
                runtime = build_teaching_runtime(db, runtime_version=runtime_version_for_turn(turn))
                return await runtime.run_turn(job_id, owner="recovery:" + runtime.owner) is not None
            if kind != "decision" or await db.scalar(queued().where(
                Decision.id == job_id, Decision.stu_id == student)) is None:
                return False
        from app.services.learning_agent_worker import process_one
        await process_one(student, job_id)
        return True
    finally:
        actor_id.reset(token)


async def delegate(client, kind, job_id, student):
    signed = create_access_token(
        {"sub": str(student), "aud": AUDIENCE, "kind": kind, "job_id": job_id},
        expires_delta=timedelta(seconds=90),
    )
    try:
        result = await client.post(settings.AGENTARTS_WORKSPACE_INVOKE_URL,
            headers={"Authorization": "Bearer " + settings.AGENTARTS_WORKSPACE_API_KEY.get_secret_value(),
                     "X-Hw-Agentarts-Session-Id": workspace_session(student)},
            json={"method": "POST", "path": PATH, "credential": signed})
        if result.status_code != 200 or not isinstance(result.json().get("handled"), bool):
            raise ValueError
    except (httpx.HTTPError, ValueError, AttributeError):
        logger.warning("云端待办委托失败，保留原执行归属 kind=%s id=%s", kind, job_id)


async def delegate_forever():
    # 两类各自限量，避免云端超时阻塞常驻端领取。失败后延时重试，绝不在本地执行。
    async with httpx.AsyncClient(trust_env=False, timeout=settings.AGENTARTS_TIMEOUT_SECONDS) as client:
        while True:
            try:
                async with async_session() as db:
                    jobs = []
                    if settings.TEACHING_RUNTIME_WORKER_ENABLED:
                        rows = await db.execute(select(Turn.id, Turn.stu_id).where(*pending_turn())
                                                .order_by(Turn.created_at).limit(5))
                        jobs.extend(("turn", *row) for row in rows)
                    rows = await db.execute(queued().with_only_columns(Decision.id, Decision.stu_id)
                                            .order_by(Decision.started_at).limit(5))
                    jobs.extend(("decision", *row) for row in rows)
                await asyncio.gather(*(delegate(client, *job) for job in jobs))
            except Exception:
                logger.warning("云端待办扫描暂不可用")
            await asyncio.sleep(5)

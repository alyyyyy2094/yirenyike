"""P3 执行租约、代际检查与恢复扫描。"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update

from app.core.execution_site import owned
from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit, reset_session_after_error
from app.models.learning_run import LearningWorkspaceContext
from app.models.teaching_runtime import LearningConversation, LearningExecution, LearningTurn
from app.services.teaching_runtime.contracts import (
    TurnStatus,
)
from app.services.teaching_runtime.p3.common import (
    RUNNABLE_TURN_STATUSES,
    utcnow,
)


logger = logging.getLogger(__name__)


class LeaseMixin:
    async def claim_turn(self, turn_id: str, *, owner: str, lease_seconds: float | None = None) -> bool:
        """取得执行权；新执行器接管时递增执行代际。

        代际只表示“哪一次执行拥有写权”，不承载取消或删除版本。取消只写
        `cancel_requested`，删除只写墓碑；这样接管不会把取消吞掉，取消也不会
        让另一个进程误以为自己是新代际。
        """
        ttl = max(
            float(lease_seconds or settings.TEACHING_RUNTIME_LEASE_SECONDS),
            float(settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS) + 5,
        )
        now = utcnow()
        expires = now + timedelta(seconds=ttl)
        query = select(LearningTurn).where(
            LearningTurn.id == turn_id, LearningTurn.deleted_at.is_(None), owned(LearningTurn.execution_site)
        )
        if self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        turn = (await self.db.execute(query)).scalars().first()
        if turn is None or turn.status not in RUNNABLE_TURN_STATUSES:
            return False
        context = await self._turn_context(turn)
        same_owner = bool(
            turn.lease_owner == owner
            and turn.lease_expires_at is not None
            and turn.lease_expires_at > now
        )
        context_blocks = bool(
            context.lease_owner and context.lease_owner != owner
            and context.lease_expires_at and context.lease_expires_at > now
            # 本回合自己的租约已过期时允许接管，即使会话租约还未来得及清理；
            # 没有本回合租约（新回合）则仍要尊重新回合的会话锁。
            and (turn.lease_expires_at is None or turn.lease_expires_at > now)
        )
        if context_blocks:
            await reset_session_after_error(self.db)
            return False
        observed_generation = int(turn.generation or 0)
        generation = observed_generation if same_owner else observed_generation + 1
        if turn.status == TurnStatus.RUNNING.value and not same_owner and turn.execution_id:
            # 旧执行器的快照保留供恢复读取，但执行尝试本身以 superseded 收口；
            # 旧进程之后即使跑完，也会因代际/租约不匹配而无法提交。
            await self.db.execute(
                update(LearningExecution).where(
                    LearningExecution.id == turn.execution_id,
                    LearningExecution.generation == observed_generation,
                    LearningExecution.status.in_(("running", "suspended")),
                ).values(status="failed", error_code="EXECUTION_SUPERSEDED",
                         error_message="租约到期后由新执行器接管",
                         finished_at=now)
            )
        context.lease_owner = owner
        context.lease_expires_at = expires
        context.updated_at = now
        conditions = [
            LearningTurn.id == turn_id,
            LearningTurn.deleted_at.is_(None),
            owned(LearningTurn.execution_site),
            LearningTurn.generation == observed_generation,
        ]
        if not same_owner:
            conditions.append(or_(
                LearningTurn.status == TurnStatus.ACCEPTED.value,
                and_(
                    LearningTurn.status == TurnStatus.RUNNING.value,
                    or_(
                        LearningTurn.lease_expires_at.is_(None),
                        LearningTurn.lease_expires_at < now,
                    ),
                ),
            ))
        result = await self.db.execute(
            update(LearningTurn).where(*conditions).values(
                status=TurnStatus.RUNNING.value,
                generation=generation,
                lease_owner=owner,
                lease_expires_at=expires,
                started_at=func.coalesce(LearningTurn.started_at, now),
                updated_at=now,
            )
        )
        if result.rowcount != 1:
            await reset_session_after_error(self.db)
            return False
        await checkpoint_or_commit(self.db)
        return True

    async def renew_lease(self, turn_id: str, *, owner: str, generation: int,
                          lease_seconds: float | None = None) -> bool:
        """用同一执行代际续租；失去执行权时返回 False。"""
        ttl = max(
            float(lease_seconds or settings.TEACHING_RUNTIME_LEASE_SECONDS),
            float(settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS) + 5,
        )
        now = utcnow()
        expires = now + timedelta(seconds=ttl)
        result = await self.db.execute(
            update(LearningTurn).where(
                LearningTurn.id == turn_id,
                LearningTurn.deleted_at.is_(None),
                LearningTurn.status == TurnStatus.RUNNING.value,
                LearningTurn.generation == generation,
                LearningTurn.lease_owner == owner,
            ).values(lease_expires_at=expires, updated_at=now)
        )
        if result.rowcount != 1:
            await reset_session_after_error(self.db)
            return False
        turn = (await self.db.execute(
            select(LearningTurn).where(LearningTurn.id == turn_id)
        )).scalars().first()
        if turn is not None:
            context = await self._turn_context(turn)
            if context.lease_owner == owner:
                context.lease_expires_at = expires
                context.updated_at = now
        await checkpoint_or_commit(self.db)
        return True

    async def _release_lease(self, turn: LearningTurn, owner: str, *, generation: int | None = None) -> None:
        turn_conditions = [
            LearningTurn.id == turn.id,
            LearningTurn.lease_owner == owner,
        ]
        if generation is not None:
            turn_conditions.append(LearningTurn.generation == generation)
        if turn.conversation_id.startswith("chat-"):
            statement = update(LearningConversation).where(
                LearningConversation.id == turn.conversation_id, LearningConversation.lease_owner == owner,
            )
        else:
            statement = update(LearningWorkspaceContext).where(
                LearningWorkspaceContext.stu_id == turn.stu_id,
                LearningWorkspaceContext.course_id == self._course_id(turn),
                LearningWorkspaceContext.lease_owner == owner,
            )
        await self.db.execute(statement.values(lease_owner=None, lease_expires_at=None, updated_at=utcnow()))
        await self.db.execute(
            update(LearningTurn).where(*turn_conditions).values(lease_owner=None, lease_expires_at=None)
        )
        await checkpoint_or_commit(self.db)

    async def recoverable_turns(self, *, limit: int = 10) -> list[str]:
        now = utcnow()
        rows = (await self.db.execute(
            select(LearningTurn.id).where(
                owned(LearningTurn.execution_site),
                LearningTurn.deleted_at.is_(None),
                or_(
                    LearningTurn.status == TurnStatus.ACCEPTED.value,
                    and_(
                        LearningTurn.status == TurnStatus.RUNNING.value,
                        or_(
                            LearningTurn.lease_expires_at.is_(None),
                            LearningTurn.lease_expires_at < now,
                        ),
                    ),
                ),
            ).order_by(LearningTurn.created_at).limit(max(1, min(limit, 50)))
        )).scalars().all()
        return list(rows)

    async def recover_once(self, *, limit: int = 10) -> list[str]:
        recovered = []
        for turn_id in await self.recoverable_turns(limit=limit):
            result = await self.run_turn(turn_id)
            if result is not None:
                recovered.append(turn_id)
        return recovered

"""P3 运行态清理：删除墓碑与事件/执行快照保留期清理。"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit
from app.models.learning_run import LearningWorkspaceContext
from app.models.teaching_runtime import LearningConversation, LearningEvent, LearningExecution, LearningTurn
from app.services.teaching_runtime.contracts import ErrorCode
from app.services.teaching_runtime.p3.common import TERMINAL_TURN_STATUSES, problem, utcnow


class CleanupMixin:
    async def delete_turn(self, student: int, turn_id: str) -> dict[str, Any]:
        turn = await self._turn(student, turn_id, lock=True)
        if turn.status not in TERMINAL_TURN_STATUSES:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "运行中的回合需先取消再删除")
        turn.deleted_at = utcnow()
        turn.updated_at = utcnow()
        await checkpoint_or_commit(self.db)
        return {"deleted": True, "turn_id": turn.id}

    async def cleanup(
        self,
        *,
        event_retention_days: int | None = None,
        turn_retention_days: int | None = None,
    ) -> dict[str, int]:
        """按保留期清理已发布事件与已删除回合；游标下限随之推进。

        清理只删除持久事件/执行快照，不改正式学习账本。删除回合先以
        `deleted_at` 墓碑挡住后台回写，过期后再物理清理。
        """
        event_days = max(1, int(event_retention_days or settings.TEACHING_RUNTIME_EVENT_RETENTION_DAYS))
        turn_days = max(1, int(turn_retention_days or settings.TEACHING_RUNTIME_TURN_RETENTION_DAYS))
        now = utcnow()
        event_cutoff = now - timedelta(days=event_days)
        turn_cutoff = now - timedelta(days=turn_days)

        conversations = (await self.db.execute(
            select(LearningEvent.conversation_id).where(
                LearningEvent.published_at.is_not(None),
                LearningEvent.created_at < event_cutoff,
            ).distinct()
        )).scalars().all()
        events_deleted = 0
        for conversation_id in conversations:
            max_seq = await self.db.scalar(
                select(func.max(LearningEvent.seq)).where(
                    LearningEvent.conversation_id == conversation_id,
                    LearningEvent.published_at.is_not(None),
                    LearningEvent.created_at < event_cutoff,
                )
            )
            result = await self.db.execute(
                delete(LearningEvent).where(
                    LearningEvent.conversation_id == conversation_id,
                    LearningEvent.published_at.is_not(None),
                    LearningEvent.created_at < event_cutoff,
                )
            )
            events_deleted += int(result.rowcount or 0)
            if max_seq:
                try:
                    if conversation_id.startswith("chat-"):
                        context = await self.db.get(LearningConversation, conversation_id, with_for_update=True)
                    else:
                        _, student_part, course_part = conversation_id.split(":")
                        context = await self.db.get(
                            LearningWorkspaceContext, (int(student_part), int(course_part)), with_for_update=True,
                        )
                except (ValueError, TypeError):
                    context = None
                if context is not None:
                    context.event_floor = max(int(context.event_floor or 0), int(max_seq))

        doomed = (await self.db.execute(
            select(LearningTurn).where(
                LearningTurn.deleted_at.is_not(None),
                LearningTurn.deleted_at < turn_cutoff,
            ).limit(200)
        )).scalars().all()
        turns_deleted = 0
        for turn in doomed:
            await self.db.execute(delete(LearningEvent).where(LearningEvent.turn_id == turn.id))
            await self.db.execute(delete(LearningExecution).where(LearningExecution.turn_id == turn.id))
            await self.db.execute(delete(LearningTurn).where(LearningTurn.id == turn.id))
            turns_deleted += 1
        await checkpoint_or_commit(self.db)
        return {"events_deleted": events_deleted, "turns_deleted": turns_deleted}

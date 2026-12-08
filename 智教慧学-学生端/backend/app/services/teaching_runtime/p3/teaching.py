"""P3 快照、教学状态、事件分页、等待恢复与取消。"""
from __future__ import annotations

import logging
from uuid import uuid4

from sqlalchemy import select

from app.core.unit_of_work import checkpoint_or_commit
from app.models.teaching_runtime import (
    LearningEvent,
    LearningExecution,
    LearningExpertCall,
    LearningTurn,
)
from app.schemas.teaching_runtime import (
    CancelRuntimeExecution,
    ResumeRuntimeWait,
    RuntimeArtifact,
    RuntimeCancelResult,
    RuntimeEventPage,
    RuntimeTurnSnapshot,
    RuntimeTurnSummary,
    RuntimeWait,
    RuntimeWaitResumed,
)
from app.services.teaching_runtime.capabilities import (
    FREE_TEXT_OPTION,
)
from app.services.teaching_runtime.contracts import (
    CONTRACT_VERSION,
    ErrorCode,
    TurnStatus,
    WaitKind,
    WaitStatus,
    WaitOption,
)
from app.services.teaching_runtime.legacy_p4_state import load_state, public_state
from app.services.teaching_runtime.p3.common import (
    TERMINAL_TURN_STATUSES,
    canonical_hash,
    iso,
    problem,
    utcnow,
)

_LEGACY_P4_VERSIONS = {"p4", "p5"}


logger = logging.getLogger(__name__)


class TeachingReadMixin:
    async def snapshot(self, student: int, turn_id: str) -> RuntimeTurnSnapshot:
        turn = await self._turn(student, turn_id)
        context = await self._turn_context(turn, lock=False)
        base = self._snapshot(turn, event_floor=int(context.event_floor or 0))
        version = (turn.input or {}).get("_runtime_version")
        if version not in _LEGACY_P4_VERSIONS:
            return base
        # AM-08 退场后旧 P4/P5 回合仍可读：把原 P4 快照扩展字段在这里补齐，
        # 不依赖已删除的 P4 执行栈。新 P3 回合不受影响。
        teaching = load_state(context.teaching_state)
        execution = (await self.db.execute(
            select(LearningExecution).where(LearningExecution.turn_id == turn_id)
            .order_by(LearningExecution.attempt_no.desc()).limit(1)
        )).scalars().first()
        turn_budget = dict((execution.snapshot or {}).get("budget") or {}) if execution else {}
        rows = (await self.db.execute(
            select(LearningExpertCall).where(LearningExpertCall.turn_id == turn_id)
            .order_by(LearningExpertCall.created_at.asc()).limit(8)
        )).scalars().all()
        result = dict(base.result or {})
        if not result:
            result = {
                "text": (base.wait.prompt if base.wait else ""),
                "artifacts": [],
                "capability": teaching.capability,
                "capability_label": teaching.capability,
                "status": "waiting" if base.status.value == "waiting" else base.status.value,
                "response_text": (base.wait.prompt if base.wait else ""),
                "sources": [], "render_hints": {"capability": True},
                "usage": {}, "error": None, "trace": [], "trace_ref": None,
            }
        return base.model_copy(update={
            "result": result,
            "capability": teaching.capability,
            "capability_state": dict(teaching.capability_state),
            "teaching_state_version": int(context.teaching_version or 0),
            "strategy": teaching.strategy.intent,
            "hypotheses": [item.model_dump(mode="json") for item in teaching.hypotheses],
            "budget": teaching.budget.model_dump(mode="json"),
            "turn_budget": turn_budget,
            "expert_calls": [
                {"id": row.id, "role": row.role, "purpose": row.purpose, "status": row.status,
                 "latency_ms": row.latency_ms, "error_code": row.error_code}
                for row in rows
            ],
        })

    def _snapshot(self, turn: LearningTurn, *, event_floor: int = 0) -> RuntimeTurnSnapshot:
        wait = None
        if turn.wait_id and turn.wait_kind:
            wait_payload = dict(turn.wait_payload or {})
            wait = RuntimeWait(
                wait_id=turn.wait_id,
                kind=WaitKind(turn.wait_kind),
                status=WaitStatus(turn.wait_status or "open"),
                prompt=str(wait_payload.get("prompt", "")),
                binding=dict(wait_payload.get("binding", {})),
                expires_at=iso(turn.wait_expires_at),
                consumed_by_turn=turn.consumed_by_turn,
                options=tuple(
                    WaitOption.model_validate(item) for item in (wait_payload.get("options") or [])
                ),
                allow_free_text=bool(wait_payload.get("allow_free_text", True)),
                free_text_label=str(wait_payload.get("free_text_label") or "以上都不合适，自己说"),
            )
        result = dict(turn.result or {})
        artifacts = tuple(RuntimeArtifact.model_validate(item) for item in result.get("artifacts", []))
        return RuntimeTurnSnapshot(
            conversation_id=turn.conversation_id,
            turn_id=turn.id,
            course_id=self._course_id(turn),
            status=TurnStatus(turn.status),
            revision=int(turn.revision or 0),
            generation=int(turn.generation or 0),
            execution_id=turn.execution_id,
            wait=wait,
            artifacts=artifacts,
            last_event_seq=int(turn.last_event_seq or 0),
            event_floor=event_floor,
            error=result.get("error") or None,
            result=result or None,
            capability=str((turn.input or {}).get("capability") or "tutor"),
            capability_state={},
            cancel_requested=bool(turn.cancel_requested),
            created_at=iso(turn.created_at),
            updated_at=iso(turn.updated_at),
            task_context=dict((turn.input or {}).get("task_context") or {}),
        )

    async def teaching_state(self, student: int, course_id: int, *, conversation_id: str | None = None) -> dict:
        """默认 P3 未启用教学状态时返回空摘要；旧 P4/P5 回合按存储状态读回。"""
        if conversation_id:
            context = await self._resolve_context(student, course_id, conversation_id, lock=False)
        else:
            context = await self._course(student, course_id)
        if await self._conversation_uses_legacy_state(context):
            teaching = load_state(context.teaching_state)
            return {**public_state(teaching), "version": int(context.teaching_version or 0)}
        return {"schema_version": "teaching-state/1.0.0", "version": 0, "goal": {}, "constraints": [],
                "evidence": [], "hypotheses": [], "strategy": {}, "artifacts": [], "budget": {}}

    async def _conversation_uses_legacy_state(self, context) -> bool:
        """会话最近一个回合若由已退场的 P4/P5 受理，则按存储教学状态读回。"""
        conversation_id = getattr(context, "id", None)
        if not conversation_id:
            return False
        latest = (await self.db.execute(
            select(LearningTurn.input).where(
                LearningTurn.conversation_id == conversation_id,
                LearningTurn.deleted_at.is_(None),
            ).order_by(LearningTurn.revision.desc()).limit(1)
        )).scalars().first()
        if not isinstance(latest, dict):
            return False
        return latest.get("_runtime_version") in _LEGACY_P4_VERSIONS

    async def list_turns(
        self, student: int, course_id: int, *, conversation_id: str | None = None,
        before_revision: int | None = None, limit: int = 20,
    ) -> list[RuntimeTurnSummary]:
        await self._course(student, course_id)
        context = await self._resolve_context(student, course_id, conversation_id, lock=False) if conversation_id else None
        query = select(LearningTurn).where(
            LearningTurn.stu_id == student,
            LearningTurn.conversation_id == (conversation_id or self.conversation_id(student, course_id)),
            LearningTurn.deleted_at.is_(None),
        )
        if before_revision is not None:
            query = query.where(LearningTurn.revision < before_revision)
        rows = (await self.db.execute(
            query.order_by(LearningTurn.revision.desc()).limit(max(1, min(limit, 50)))
        )).scalars().all()
        return [
            RuntimeTurnSummary(
                conversation_id=row.conversation_id, turn_id=row.id, status=TurnStatus(row.status),
                kind=row.kind, message=str((row.input or {}).get("display_message") or
                                           (row.input or {}).get("message", ""))[:4000 if conversation_id else 200],
                capability=str((row.input or {}).get("capability") or "tutor"),
                revision=int(row.revision or 0), created_at=iso(row.created_at),
                updated_at=iso(row.updated_at), last_event_seq=int(row.last_event_seq or 0),
                wait_id=row.wait_id,
                snapshot=self._snapshot(row, event_floor=int(context.event_floor or 0)) if context else None,
            )
            for row in rows
        ]

    async def event_page(
        self, student: int, turn_id: str, after_seq: int = 0, *, limit: int = 500
    ) -> RuntimeEventPage:
        turn = await self._turn(student, turn_id)
        await self.db.refresh(turn, attribute_names=["status", "last_event_seq"])
        context = await self._turn_context(turn, lock=False)
        floor = int(context.event_floor or 0)
        if after_seq < floor:
            raise problem(409, ErrorCode.CURSOR_EXPIRED, "事件游标已早于保留窗口，请读取快照后重同步")
        rows = (await self.db.execute(
            select(LearningEvent).where(
                LearningEvent.turn_id == turn_id,
                LearningEvent.seq > max(0, after_seq),
            ).order_by(LearningEvent.seq).limit(max(1, min(limit, 1000)))
        )).scalars().all()
        events = [
            {
                "protocol_version": CONTRACT_VERSION,
                "conversation_id": row.conversation_id,
                "turn_id": row.turn_id,
                "execution_id": row.execution_id,
                "seq": int(row.seq),
                "type": row.type,
                "created_at": iso(row.created_at),
                "data": dict(row.payload or {}),
                "id": row.id,
            }
            for row in rows
        ]
        return RuntimeEventPage(
            conversation_id=turn.conversation_id,
            turn_id=turn.id,
            events=events,
            last_seq=int(turn.last_event_seq or 0),
            event_floor=floor,
            terminal=(turn.status in TERMINAL_TURN_STATUSES or turn.status == "waiting")
            and (events[-1]["seq"] if events else after_seq) >= int(turn.last_event_seq or 0),
        )

    async def resume_wait(self, student: int, wait_id: str, body: ResumeRuntimeWait) -> RuntimeWaitResumed:
        query = select(LearningTurn).where(
            LearningTurn.wait_id == wait_id, LearningTurn.stu_id == student
        ).execution_options(populate_existing=True)
        # 路由层可能已按等待项读取过运行版本。取得行锁后刷新 ORM 对象，
        # 避免第二个实例沿用先前读到的 open 状态再次消费等待。
        if self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        turn = (await self.db.execute(query)).scalars().first()
        if turn is None or turn.deleted_at is not None:
            raise problem(404, ErrorCode.NOT_FOUND, "等待不存在或已删除")
        # 先查同 request_id 的恢复回合，保证重试不重复消费等待。
        conversation_id = turn.conversation_id
        resume_input = {"wait_id": wait_id, **body.model_dump(mode="json")}
        resume_digest = canonical_hash(resume_input)
        existing = (await self.db.execute(
            select(LearningTurn).where(
                LearningTurn.stu_id == student,
                LearningTurn.conversation_id == conversation_id,
                LearningTurn.request_id == body.request_id,
            )
        )).scalars().first()
        if existing is not None:
            valid_revisions = (None, int(turn.revision or 0))
            same_payload = body.expected_revision in valid_revisions and existing.payload_hash in {
                canonical_hash({**resume_input, "expected_revision": revision})
                for revision in valid_revisions
            }
            if (existing.wait_payload and existing.wait_payload.get("resume_from") == wait_id
                    and same_payload):
                return RuntimeWaitResumed(
                    conversation_id=existing.conversation_id, turn_id=existing.id,
                    previous_turn_id=turn.id, wait_id=wait_id, status=TurnStatus(existing.status),
                    capability=str((existing.input or {}).get("capability") or "tutor"),
                    revision=int(existing.revision or 0), idempotent=True,
                )
            raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "同一请求标识对应了不同输入")
        if body.expected_revision is not None and int(turn.revision or 0) != body.expected_revision:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "等待绑定的版本已变化，请刷新后重试")
        if turn.wait_status == WaitStatus.CONSUMED.value:
            raise problem(409, ErrorCode.WAIT_CONSUMED, "该等待已被消费")
        if turn.wait_status == WaitStatus.EXPIRED.value:
            raise problem(409, ErrorCode.WAIT_EXPIRED, "该等待已过期")
        if turn.wait_status != WaitStatus.OPEN.value:
            raise problem(409, ErrorCode.WAIT_CONSUMED, "该等待不可继续")
        if turn.wait_expires_at and turn.wait_expires_at < utcnow():
            turn.wait_status = WaitStatus.EXPIRED.value
            await checkpoint_or_commit(self.db)
            raise problem(409, ErrorCode.WAIT_EXPIRED, "该等待已过期")

        context = await self._turn_context(turn)
        self._require_open_conversation(context)
        wait_payload = dict(turn.wait_payload or {})
        options = [WaitOption.model_validate(item) for item in (wait_payload.get("options") or [])]
        selected_option = (body.selected_option or "").strip() or None
        conflict = bool(selected_option and body.answer.strip()
                        and selected_option != FREE_TEXT_OPTION)
        if options:
            allowed = {item.id for item in options} | ({FREE_TEXT_OPTION} if wait_payload.get("allow_free_text", True) else set())
            if selected_option and selected_option not in allowed:
                raise problem(422, ErrorCode.WAIT_OPTION_INVALID, "选择的选项不属于本次等待")
            if selected_option == FREE_TEXT_OPTION and not body.answer.strip():
                raise problem(422, ErrorCode.WAIT_OPTION_INVALID, "选择自由输入后需要提交文本")
        elif selected_option:
            raise problem(422, ErrorCode.WAIT_OPTION_INVALID, "本次等待没有可选项")
        # 选项优先：选项与自由文本同时提交时以选项为准，但保留冲突审计；
        # 旧客户端的裸 answer 继续按自由文本处理。
        resume_message = body.answer if (selected_option in (None, FREE_TEXT_OPTION)) else selected_option
        if not resume_message.strip() and body.approval is None:
            raise problem(422, ErrorCode.INPUT_INVALID, "恢复内容不能为空")
        # 恢复回合必须继承原回合的运行版本；否则后台会按历史回合默认路由到 P3，
        # 把补充答案当成 note 回显，P4/P5 的教学状态与协调者都不会执行。
        runtime_version = (turn.input or {}).get("_runtime_version")
        capability = str((turn.input or {}).get("capability") or "tutor")
        new_turn = LearningTurn(
            id=f"turn-{uuid4().hex[:24]}",
            stu_id=student,
            conversation_id=conversation_id,
            request_id=body.request_id,
            payload_hash=resume_digest,
            kind="resume",
            status=TurnStatus.ACCEPTED.value,
            revision=int(context.revision or 0) + 1,
            generation=0,
            input={
                "message": resume_message or (
                    "已批准" if body.approval is True else "已拒绝" if body.approval is False else ""
                ),
                "display_message": next((item.label for item in options if item.id == selected_option), ""),
                "course_id": self._course_id(turn),
                "resume_from": wait_id,
                "wait_kind": turn.wait_kind,
                "wait_payload": wait_payload,
                "answer_kind": body.answer_kind,
                "structured_answer": body.structured_answer,
                "selected_option": selected_option,
                "selection_conflict": conflict,
                "approval": body.approval,
                "capability": capability,
                "capability_source": "inherited",
                "task_context": dict((turn.input or {}).get("task_context") or {}),
                "task_context_provided": bool((turn.input or {}).get("task_context_provided")),
                **({"_runtime_version": runtime_version} if runtime_version else {}),
            },
            wait_payload={"resume_from": wait_id},
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        context.revision = new_turn.revision
        turn.wait_status = WaitStatus.CONSUMED.value
        turn.consumed_by_turn = new_turn.id
        turn.status = TurnStatus.FINISHED.value
        turn.finished_at = utcnow()
        turn.updated_at = utcnow()
        if turn.execution_id:
            execution = await self.db.get(LearningExecution, turn.execution_id)
            if execution and execution.status in ("running", "suspended"):
                execution.status = "completed"
                execution.finished_at = utcnow()
        self.db.add(new_turn)
        await self.db.flush()
        await self._event(
            turn, "wait_consumed",
            {"wait_id": wait_id, "turn_id": new_turn.id, "answer": body.answer[:400],
             "selected_option": selected_option, "selection_conflict": conflict,
             "approval": body.approval},
            context=context, commit=False,
        )
        await self._event(turn, "turn_finished", {"status": "finished"}, context=context, commit=False)
        await self._event(
            new_turn, "turn_accepted",
            {"kind": "resume", "resume_from": wait_id, "answer": body.answer[:400]},
            context=context, commit=False,
        )
        await checkpoint_or_commit(self.db)
        return RuntimeWaitResumed(
            conversation_id=conversation_id, turn_id=new_turn.id, previous_turn_id=turn.id,
            wait_id=wait_id, status=TurnStatus.ACCEPTED, capability=capability,
            revision=new_turn.revision,
        )

    async def cancel_execution(self, student: int, execution_id: str, body: CancelRuntimeExecution) -> RuntimeCancelResult:
        execution, turn = await self._execution(student, execution_id, lock=True)
        if body.expected_generation is not None and int(turn.generation or 0) != body.expected_generation:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "执行代际已变化，请刷新后重试")
        if turn.status in TERMINAL_TURN_STATUSES:
            return RuntimeCancelResult(
                turn_id=turn.id, execution_id=execution.id, status=TurnStatus(turn.status),
                generation=int(turn.generation or 0), cancel_requested=bool(turn.cancel_requested),
            )
        # 取消不递增执行代际：代际只回答“谁拥有执行权”。取消是独立标记，
        # 运行中的执行器看到它后自行收尾；接管后的新执行器仍会读到同一取消请求。
        turn.cancel_requested = True
        turn.updated_at = utcnow()
        await self._event(
            turn, "cancel_requested",
            {"execution_id": execution.id, "generation": int(turn.generation or 0),
             "request_id": body.request_id},
            execution_id=execution.id, commit=False,
        )
        if turn.status in ("accepted", "waiting"):
            await self._finalize_cancelled(turn, execution, commit=False)
        await checkpoint_or_commit(self.db)
        return RuntimeCancelResult(
            turn_id=turn.id, execution_id=execution.id, status=TurnStatus(turn.status),
            generation=int(turn.generation or 0), cancel_requested=True,
        )

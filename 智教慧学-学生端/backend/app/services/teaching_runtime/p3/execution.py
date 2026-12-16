"""P3 单回合执行、快照保存、终态与失败收尾。"""
from __future__ import annotations

import json
import logging
from typing import Any
from uuid import uuid4

from sqlalchemy import func, inspect, select, update

from app.core.execution_site import site, trace_dispatch
from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit, reset_session_after_error
from app.models.teaching_runtime import LearningExecution, LearningTurn
from app.schemas.teaching_runtime import (
    RuntimeTurnSnapshot,
)
from app.services.teaching_runtime.contracts import (
    CONTRACT_VERSION,
    ErrorCode,
    TurnStatus,
    WaitStatus,
)
from app.services.subject_adapters import subject_for_course_name
from app.services.learning_reading_guide import quick_reading_answer
from app.services.teaching_runtime.p3.common import (
    ExecutionLost,
    RuntimeGraphState,
    TERMINAL_TURN_STATUSES,
    TurnCancelled,
    TurnDeadlineExceeded,
    utcnow,
)


logger = logging.getLogger(__name__)


class ExecutionMixin:
    async def run_turn(self, turn_id: str, *, owner: str | None = None) -> RuntimeTurnSnapshot | None:
        with trace_dispatch(turn_id):
            return await self._run_claimed_turn(turn_id, owner=owner)

    async def _run_claimed_turn(self, turn_id: str, *, owner: str | None = None):
        owner = owner or self.owner
        if not await self.claim_turn(turn_id, owner=owner):
            return None
        turn = None
        final: RuntimeGraphState = {}
        generation = 0
        execution: LearningExecution | None = None
        try:
            turn = (await self.db.execute(
                select(LearningTurn).where(LearningTurn.id == turn_id, LearningTurn.deleted_at.is_(None))
            )).scalars().first()
            if turn is None:
                return None
            generation = int(turn.generation or 0)
            # 新执行尝试尚未创建，先不绑定 execution_id，避免把上一次尝试的 ID
            # 带进 turn_started 事件检查。
            self._run_guard = (turn.id, generation, owner, "")
            if turn.cancel_requested:
                execution = await self.db.get(LearningExecution, turn.execution_id) if turn.execution_id else None
                await self._finalize_cancelled(
                    turn, execution, expected_generation=generation, owner=owner,
                )
                await self.db.refresh(turn)
                return self._snapshot(turn)
            execution = await self._begin_execution(turn)
            self._run_guard = (turn.id, generation, owner, execution.id)
            state = await self._initial_state(turn)
            if self._remaining_seconds(state) <= 0:
                raise TurnDeadlineExceeded("本次回合已到统一截止时间")
            graph = self._build_graph()
            final = state
            async for value in graph.astream(state, stream_mode="values"):
                final = value  # type: ignore[assignment]
                # 图内正式命令失败会回滚写入口事务，SQLAlchemy 随之 expire 已加载对象；
                # 继续访问 turn/execution 前先刷新，避免同步懒加载触发 MissingGreenlet。
                if inspect(turn).expired or inspect(execution).expired:
                    await self.db.refresh(turn)
                    await self.db.refresh(execution)
                await self._ensure_execution_right(
                    turn, generation, owner=owner, execution_id=execution.id,
                )
                if str(turn.status or "") in TERMINAL_TURN_STATUSES:
                    # 终态已由 node_finish/node_fail 在事务内写入；此时不再覆盖快照，
                    # 但必须让图继续完成路由，不能在 decide 的 failed 中间态提前 break。
                    if execution.status in ("running", "suspended"):
                        await self._save_snapshot(turn, execution, final)
                    break
                await self._save_snapshot(turn, execution, final)
                await self._ensure_not_cancelled(turn, generation)
                if self._remaining_seconds(final) <= 0:
                    raise TurnDeadlineExceeded("本次回合已到统一截止时间")
            await self._close_after_graph(turn, execution, final)
            await self.db.refresh(turn)
            return self._snapshot(turn)
        except ExecutionLost as exc:
            # 新执行器已经接管；旧进程不得覆盖快照、事件或终态。
            logger.warning("teaching_runtime_execution_lost turn=%s generation=%s: %s",
                           turn_id, generation, exc)
            await reset_session_after_error(self.db)
            return None
        except TurnDeadlineExceeded as exc:
            await reset_session_after_error(self.db)
            if turn is None:
                return None
            turn = await self.db.get(LearningTurn, turn_id)
            if turn is not None and turn.execution_id:
                execution = await self.db.get(LearningExecution, turn.execution_id)
            if turn is not None:
                await self._finalize_failed(
                    turn, execution, "TURN_DEADLINE_EXCEEDED", str(exc), state=final,
                    expected_generation=generation, owner=owner,
                )
                await self.db.refresh(turn)
                return self._snapshot(turn)
            return None
        except TurnCancelled:
            if turn is None:
                return None
            execution = await self.db.get(LearningExecution, turn.execution_id) if turn.execution_id else None
            finalized = await self._finalize_cancelled(
                turn, execution, expected_generation=generation, owner=owner,
            )
            await self.db.refresh(turn)
            return self._snapshot(turn) if finalized else None
        except Exception as exc:
            logger.exception("teaching_runtime_turn_failed turn=%s", turn_id)
            await reset_session_after_error(self.db)
            execution = None
            if turn is not None:
                turn = await self.db.get(LearningTurn, turn_id)
                if turn is not None and turn.execution_id:
                    execution = await self.db.get(LearningExecution, turn.execution_id)
            if turn is not None:
                finalized = await self._finalize_failed(
                    turn, execution, ErrorCode.INTERNAL, str(exc)[:500], state=final,
                    expected_generation=generation, owner=owner,
                )
                if not finalized:
                    return None
                await self.db.refresh(turn)
                return self._snapshot(turn)
            raise
        finally:
            self._run_guard = None
            if turn is not None:
                try:
                    # 回滚后 ORM 属性可能已过期；按主键重新取一次再释放租约。
                    fresh = await self.db.get(LearningTurn, turn_id)
                    if fresh is not None:
                        await self._release_lease(fresh, owner, generation=generation)
                except Exception:
                    await reset_session_after_error(self.db)

    async def _begin_execution(self, turn: LearningTurn) -> LearningExecution:
        count = await self.db.scalar(
            select(func.count()).select_from(LearningExecution).where(LearningExecution.turn_id == turn.id)
        )
        execution = LearningExecution(
            id=f"exec-{uuid4().hex[:24]}",
            turn_id=turn.id,
            attempt_no=int(count or 0) + 1,
            status="running",
            generation=int(turn.generation or 0),
            schema_version=CONTRACT_VERSION,
            checkpoint_ref=f"snapshot:{turn.id}:{int(count or 0) + 1}",
            lease_owner=turn.lease_owner,
            lease_expires_at=turn.lease_expires_at,
            started_at=utcnow(),
        )
        self.db.add(execution)
        turn.execution_id = execution.id
        turn.status = TurnStatus.RUNNING.value
        turn.updated_at = utcnow()
        await self.db.flush()
        await self._event(
            turn, "turn_started",
            {"execution_id": execution.id, "attempt_no": execution.attempt_no,
             "generation": turn.generation, "executed_at_site": site(),
             "recovered": bool(turn.lease_owner and turn.lease_owner.startswith("recovery:"))},
            execution_id=execution.id, commit=False,
        )
        await checkpoint_or_commit(self.db)
        return execution

    async def _initial_state(self, turn: LearningTurn) -> RuntimeGraphState:
        # 接管后的新执行器要能继续上一个执行器已保存的步骤；代际只决定写权，
        # 不把已完成的工具结果和预算丢掉。最新快照若属于更早回合仍按 turn_id 隔离。
        prior = (await self.db.execute(
            select(LearningExecution).where(
                LearningExecution.turn_id == turn.id,
                LearningExecution.id != turn.execution_id,
                LearningExecution.snapshot.is_not(None),
            ).order_by(LearningExecution.attempt_no.desc()).limit(1)
        )).scalars().first()
        snapshot = dict(prior.snapshot or {}) if prior and prior.snapshot else {}
        course = await self._course(turn.stu_id, self._course_id(turn))
        subject_id = subject_for_course_name(course.course_name)
        payload = dict(turn.input or {})
        prior_task_context = dict(snapshot.get("task_context") or {})
        task_context = dict(payload.get("task_context") or prior_task_context)
        task_context_provided = payload.get("task_context_provided")
        if task_context_provided is None:
            task_context_provided = bool(snapshot.get("task_context_provided"))
        command = payload.get("command") or snapshot.get("command")
        wait_payload = dict(payload.get("wait_payload") or {})
        state: RuntimeGraphState = {
            **snapshot,
            "turn_id": turn.id,
            "conversation_id": turn.conversation_id,
            "student_id": turn.stu_id,
            "course_id": self._course_id(turn),
            "subject_id": subject_id,
            "message": str(payload.get("message", "")),
            "command": command,
            "capability": str(payload.get("capability") or snapshot.get("capability") or "tutor"),
            "capability_source": str(payload.get("capability_source") or snapshot.get("capability_source") or "default"),
            "capability_needs_clarification": False,
            "task_context": task_context,
            "task_context_provided": bool(task_context_provided),
            "visual_spec": payload.get("visual_spec"),
            "visual_focus": payload.get("visual_focus"),
            "example_id": payload.get("example_id"),
            "explicit_command": bool(
                (command or {}).get("kind") not in (None, "auto", "note")
            ) or bool(wait_payload.get("tool")),
            "resume": (
                {"wait_id": payload.get("resume_from"), "answer": str(payload.get("message", "")),
                 "answer_kind": payload.get("answer_kind", "text"),
                 "structured_answer": payload.get("structured_answer"),
                 "selected_option": payload.get("selected_option"),
                 "selection_conflict": bool(payload.get("selection_conflict")),
                 "wait_payload": wait_payload}
                if payload.get("resume_from") else None
            ),
            "revision": int(turn.revision or 0),
            "generation": int(turn.generation or 0),
            "lease_owner": str(turn.lease_owner or ""),
            "deadline_at": float(snapshot.get("deadline_at") or self._deadline_from_snapshot()),
            "status": turn.status,
        }
        if (snapshot.get("phase") == "decided" and (snapshot.get("decision") or {}).get("kind") == "next_action"
                and (action := snapshot.get("current_action"))):
            # 已保存的后续动作拥有自己的指令，恢复时不能退回本轮原始输入或再次消费答题。
            state.update(message=action["instruction"], capability=action["capability"],
                         capability_source="plan", explicit_command=False, resume=None,
                         visual_spec=None, example_id=None)
        if not state.get("phase"):
            state["phase"] = "start"
        if state.get("phase") in ("finished", "failed", "cancelled", "waiting"):
            state["phase"] = "start"
        return state

    def _build_graph(self):
        from app.services.teaching_runtime.p3.graph import build_runtime_graph

        return build_runtime_graph(self)

    @staticmethod
    def _compact_snapshot(state: RuntimeGraphState) -> dict[str, Any]:
        """按上限裁剪快照，但保留恢复所需的动作、预算与引用。

        旧实现超限时只剩 phase/status，接管后只能从头猜。这里先保留可恢复字段，
        再逐步缩短正文、观测与教学状态；`text`/`tool_result` 等可从事件或账本重读。
        """
        limit = int(settings.TEACHING_RUNTIME_SNAPSHOT_MAX_BYTES)
        important = (
            "turn_id", "conversation_id", "phase", "status", "capability", "capability_source",
            "steps", "generation", "lease_owner", "deadline_at", "revision",
            "budget", "pending_actions", "current_action", "plan_hints_only", "hints_only",
            "artifacts", "partial_replies", "tool_history", "task_context", "task_context_provided",
            "teaching_version", "wait_id", "scaffold_processed_turn", "decision", "error",
            "demo_expectation", "demo_repair_attempted", "tool_error", "tool_activity",
        )
        data = {key: state[key] for key in important if key in state}
        data["truncated"] = True
        data["reason"] = "snapshot_too_large"
        if "last_observation" in state and isinstance(state["last_observation"], dict):
            observation = dict(state["last_observation"])
            if "summary" in observation:
                observation["summary"] = str(observation["summary"])[:600]
            data["last_observation"] = observation
        # 教学状态可由上下文重建；正文/工具原始结果已写入事件，按需重读。
        for candidate in ("teaching", "tool_result", "message", "text", "resume", "command"):
            value = state.get(candidate)
            if value not in (None, "", {}, []):
                data.setdefault(candidate, value)
        for key in ("teaching", "tool_result", "message", "text", "resume", "command"):
            encoded = json.dumps(data, ensure_ascii=False, default=str)
            if len(encoded.encode("utf-8")) <= limit:
                break
            if key in data:
                if key == "teaching" or key == "tool_result":
                    del data[key]
                else:
                    data[key] = str(data[key])[:800] if isinstance(data[key], str) else data[key]
        # 最后仍超限时只裁可重建的观测/教学字段，不丢动作和预算。
        for key in ("last_observation", "teaching", "tool_result", "text", "message"):
            encoded = json.dumps(data, ensure_ascii=False, default=str)
            if len(encoded.encode("utf-8")) <= limit:
                break
            data.pop(key, None)
        return data

    async def _save_snapshot(self, turn: LearningTurn, execution: LearningExecution, state: RuntimeGraphState) -> None:
        if turn.deleted_at is not None:
            raise TurnCancelled("回合已删除")
        generation = state.get("generation")
        if generation is None:
            generation = int(turn.generation or execution.generation or 0)
        owner = state.get("lease_owner") or turn.lease_owner or execution.lease_owner
        await self._ensure_execution_right(
            turn, int(generation), owner=str(owner) if owner else None,
            execution_id=execution.id,
        )
        data = dict(state)
        encoded = json.dumps(data, ensure_ascii=False, default=str)
        if len(encoded.encode("utf-8")) > settings.TEACHING_RUNTIME_SNAPSHOT_MAX_BYTES:
            data = self._compact_snapshot(state)  # type: ignore[assignment]
        lease_filter = (
            LearningExecution.lease_owner == str(owner)
            if owner else LearningExecution.lease_owner.is_(None)
        )
        result = await self.db.execute(
            update(LearningExecution).where(
                LearningExecution.id == execution.id,
                LearningExecution.turn_id == turn.id,
                LearningExecution.generation == int(generation),
                lease_filter,
                LearningExecution.status.in_(("running", "suspended")),
            ).values(
                snapshot=data,
                schema_version=CONTRACT_VERSION,
                checkpoint_ref=f"snapshot:{turn.id}:{execution.attempt_no}",
            )
        )
        if result.rowcount != 1:
            await reset_session_after_error(self.db)
            raise ExecutionLost("执行尝试已被新代际接管")
        execution.snapshot = data
        execution.schema_version = CONTRACT_VERSION
        execution.checkpoint_ref = f"snapshot:{turn.id}:{execution.attempt_no}"
        await checkpoint_or_commit(self.db)

    async def _close_after_graph(
        self, turn: LearningTurn, execution: LearningExecution, state: RuntimeGraphState
    ) -> None:
        await self._ensure_execution_right(
            turn, int(state.get("generation", 0)),
            owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            execution_id=execution.id,
        )
        phase = state.get("phase")
        if turn.status in TERMINAL_TURN_STATUSES:
            if execution.status == "running":
                execution.status = "completed" if turn.status == "finished" else (
                    "cancelled" if turn.status == "cancelled" else "failed"
                )
                execution.finished_at = utcnow()
                await checkpoint_or_commit(self.db)
            return
        if phase == "waiting" or turn.status == "waiting":
            execution.status = "suspended"
            execution.finished_at = utcnow()
            turn.status = TurnStatus.WAITING.value
            turn.updated_at = utcnow()
            await self._event(turn, "execution_suspended", {"execution_id": execution.id}, execution_id=execution.id, commit=False)
            await checkpoint_or_commit(self.db)
            return
        # 图没有给出终态：保守失败，避免回合永久 running。
        await self._finalize_failed(turn, execution, ErrorCode.INTERNAL, "运行时未产生终态", state=state)

    async def _ensure_execution_right(
        self, turn: LearningTurn, generation: int, *, owner: str | None = None,
        execution_id: str | None = None, allow_cancelled: bool = False,
    ) -> None:
        """在写事务内重新读取并检查执行权。

        PostgreSQL 上 `with_for_update` 会锁住宿主行直到本次提交，后续快照、
        教学状态、等待与终态写入都在同一把锁内完成；代际变化即视为失去执行权。
        """
        query = select(LearningTurn).where(
            LearningTurn.id == turn.id, LearningTurn.deleted_at.is_(None)
        )
        if self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        fresh = (await self.db.execute(query)).scalars().first()
        if fresh is None or fresh.deleted_at is not None:
            raise TurnCancelled("回合已删除")
        if fresh.cancel_requested and not allow_cancelled:
            raise TurnCancelled("回合已取消")
        if int(fresh.generation or 0) != int(generation):
            raise ExecutionLost("执行代际已被接管")
        if owner and str(fresh.lease_owner or "") != owner:
            raise ExecutionLost("租约已转移给新执行器")
        if execution_id and str(fresh.execution_id or "") != execution_id:
            raise ExecutionLost("执行尝试已被新执行器替换")
        # 把最新代际/租约写回 ORM 对象，避免后续快照使用旧值。
        turn.generation = fresh.generation
        turn.lease_owner = fresh.lease_owner
        turn.lease_expires_at = fresh.lease_expires_at
        turn.execution_id = fresh.execution_id
        turn.cancel_requested = fresh.cancel_requested
        turn.deleted_at = fresh.deleted_at
        turn.status = fresh.status

    async def _ensure_not_cancelled(self, turn: LearningTurn, generation: int) -> None:
        await self.db.refresh(turn)
        if turn.deleted_at is not None:
            raise TurnCancelled("回合已删除")
        if turn.cancel_requested:
            raise TurnCancelled("执行已取消")
        # `generation` 是执行代际；新执行器接管后旧进程必须立即停止。
        owner = None
        execution_id = None
        if self._run_guard and self._run_guard[0] == turn.id:
            _, guard_generation, owner, execution_id = self._run_guard
            if guard_generation != int(generation):
                raise ExecutionLost("本地执行代际与状态不一致")
        await self._ensure_execution_right(
            turn, generation, owner=owner, execution_id=execution_id or None,
        )

    async def _finalize_cancelled(
        self, turn: LearningTurn, execution: LearningExecution | None, *, commit: bool = True,
        expected_generation: int | None = None, owner: str | None = None,
    ) -> bool:
        if turn.status == TurnStatus.CANCELLED.value:
            return True
        if expected_generation is not None:
            try:
                await self._ensure_execution_right(
                    turn, expected_generation, owner=owner,
                    execution_id=execution.id if execution else None,
                    allow_cancelled=True,
                )
            except (ExecutionLost, TurnCancelled):
                await reset_session_after_error(self.db)
                return False
        turn.status = TurnStatus.CANCELLED.value
        turn.finished_at = utcnow()
        turn.updated_at = utcnow()
        turn.cancel_requested = True
        if turn.wait_id and turn.wait_status == WaitStatus.OPEN.value:
            turn.wait_status = WaitStatus.EXPIRED.value
        if execution is not None and execution.status in ("running", "suspended"):
            execution.status = "cancelled"
            execution.finished_at = utcnow()
        try:
            await self._event(
                turn, "late_result_ignored",
                {"generation": turn.generation, "cancelled": True},
                execution_id=execution.id if execution else None, commit=False,
            )
            await self._event(
                turn, "turn_finished", {"status": "cancelled"},
                execution_id=execution.id if execution else None, commit=False,
            )
        except (TurnCancelled, ExecutionLost):
            pass
        if commit:
            await checkpoint_or_commit(self.db)
        return True

    async def _finalize_failed(
        self, turn: LearningTurn, execution: LearningExecution | None, code: ErrorCode | str, message: str,
        *, state: RuntimeGraphState | None = None, expected_generation: int | None = None,
        owner: str | None = None,
    ) -> bool:
        if turn.status in TERMINAL_TURN_STATUSES:
            return True
        if expected_generation is not None:
            try:
                await self._ensure_execution_right(
                    turn, expected_generation, owner=owner,
                    execution_id=execution.id if execution else None,
                )
            except (ExecutionLost, TurnCancelled) as exc:
                logger.warning("teaching_runtime_finalize_blocked turn=%s generation=%s: %s",
                               turn.id, expected_generation, exc)
                await reset_session_after_error(self.db)
                return False
        code_value = code.value if isinstance(code, ErrorCode) else str(code)
        error = {"code": code_value, "message": message[:500]}
        turn.status = TurnStatus.FAILED.value
        turn.finished_at = utcnow()
        turn.updated_at = utcnow()
        from app.services.teaching_runtime.result import build_result, merge_result

        prior_result = dict(turn.result or {})
        checkpoint = state or (execution.snapshot if execution else None) or {}
        capability = str(checkpoint.get("capability") or (turn.input or {}).get("capability") or "tutor")
        completed = "\n\n".join(checkpoint.get("partial_replies") or [])
        artifacts = list(checkpoint.get("artifacts") or prior_result.get("artifacts") or [])
        envelope = build_result(
            capability=capability, status="failed",
            text=completed or str(prior_result.get("response_text") or prior_result.get("text") or ""),
            artifacts=artifacts, budget=dict(checkpoint.get("budget") or {}),
            error=error, trace_ref=f"turn:{turn.id}:trace",
        )
        turn.result = merge_result({**prior_result, "artifacts": artifacts}, envelope)
        if execution is not None:
            execution.status = "failed"
            execution.finished_at = utcnow()
            execution.error_code = code_value
            execution.error_message = message[:500]
        await self._event(
            turn, "error", error, execution_id=execution.id if execution else None, commit=False
        )
        await self._event(
            turn, "turn_finished", {"status": "failed"},
            execution_id=execution.id if execution else None, commit=False,
        )
        await checkpoint_or_commit(self.db)
        return True

    async def _reading_fallback(self, state: RuntimeGraphState, focus: dict) -> RuntimeGraphState:
        if await self._independent_check(state["student_id"], state["course_id"], state=state):
            text = "当前有未提交的独立验证。可以提交后再继续追问这份资料。"
        else:
            text = quick_reading_answer(focus, state["message"]) or (
                f"可以先对照「{focus['label']}」。\n\n{focus['excerpt']}\n\n详细问答暂时不可用。"
            )
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text, "artifact_type": "tutoring", "artifact_status": "validated",
        }}

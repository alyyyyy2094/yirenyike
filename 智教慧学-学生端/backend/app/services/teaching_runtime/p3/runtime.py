"""教学运行时 P3 持久只读骨架。

设计边界：
- `learning_turns` / `learning_executions` / `learning_events` 是运行时状态权威；
- LangGraph 负责单回合节点编排，应用快照是跨进程恢复的等价持久化；
- 所有动作经 P1 统一执行器授权，只读，不写掌握度、正式作答或任务账本；
- 等待是一等运行状态：保存快照后结束尝试，恢复时创建关联的新回合与新执行尝试。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol, TypedDict
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import and_, delete, func, inspect, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit, reset_session_after_error
from app.models.learning_run import LearnerCourseState, LearningRun, LearningWorkspaceContext
from app.models.teaching_runtime import LearningConversation, LearningEvent, LearningExecution, LearningTurn
from app.schemas.teaching_runtime import (
    AcceptRuntimeTurn,
    CancelRuntimeExecution,
    CreateRuntimeConversation,
    ResumeRuntimeWait,
    RuntimeArtifact,
    RuntimeCancelResult,
    RuntimeConversation,
    RuntimeEventPage,
    RuntimeTurnAccepted,
    RuntimeTurnSnapshot,
    RuntimeTurnSummary,
    RuntimeWait,
    RuntimeWaitResumed,
    UpdateRuntimeConversation,
)
from app.services.teaching_runtime.catalog import (
    ExistingFactCardPort,
    ExistingLearningEvidencePort,
    ExistingLearningHistoryPort,
    ExistingLearningMemoryPort,
    ExistingResumableRunsPort,
    ExistingReviewDuePort,
    ExistingStudyPlanPort,
    ExistingVisibleSourcePort,
    MaterialQuoteAdapter,
    OpenReviewAdapter,
    build_readonly_executor,
)
from app.services.teaching_runtime.capabilities import (
    CapabilityError,
    FREE_TEXT_OPTION,
    normalize_capability,
)
from app.services.teaching_runtime.contracts import (
    CONTRACT_VERSION,
    ErrorCode,
    ToolCall,
    ToolContext,
    ToolResult,
    TurnStatus,
    WaitKind,
    WaitStatus,
    WaitOption,
)
from app.services.teaching_runtime.model_step import ModelStepClient, ModelStepDecision
from app.services.learning_run_service import LearningRunService
from app.services.subject_adapters import subject_for_course_name
from app.services.learning_reading_guide import quick_reading_answer, reading_focus, reading_guide

TERMINAL_TURN_STATUSES = {"finished", "failed", "cancelled"}
RUNNABLE_TURN_STATUSES = {"accepted", "running"}
ConversationContext = LearningConversation | LearningWorkspaceContext
logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).isoformat()


def canonical_hash(payload: dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def problem(status_code: int, code: ErrorCode | str, message: str) -> HTTPException:
    code_value = code.value if isinstance(code, ErrorCode) else str(code)
    return HTTPException(status_code=status_code, detail={"code": code_value, "message": message})


class TurnCancelled(Exception):
    """当前回合已取消、删除或超时；由运行器统一收尾。"""


class ExecutionLost(Exception):
    """租约已被新执行器接管；旧执行器不得再写快照、事件或终态。"""


class TurnDeadlineExceeded(Exception):
    """统一回合截止时间已到；保留已完成结果并说明需重试的步骤。"""


class RuntimeGraphState(TypedDict, total=False):
    practice_hint_rung: int
    turn_id: str
    conversation_id: str
    student_id: int
    course_id: int
    message: str
    command: dict[str, Any] | None
    resume: dict[str, Any] | None
    capability: str
    capability_source: str
    capability_needs_clarification: bool
    clarification: str
    phase: str
    decision: dict[str, Any] | None
    tool_result: dict[str, Any] | None
    tool_error: dict[str, Any] | None
    tool_call_id: str | None
    artifact: dict[str, Any] | None
    artifacts: list[dict[str, Any]]
    text: str
    wait_id: str | None
    error: dict[str, Any] | None
    steps: int
    revision: int
    generation: int
    # 执行权：generation/lease_owner 必须与数据库当前值一致；取消与删除不使用该代际。
    lease_owner: str
    deadline_at: float
    status: str
    cancelled: bool
    # P4：教学状态、按回合预算与最近观测；LangGraph 只传递 TypedDict 已声明字段。
    teaching: dict[str, Any]
    teaching_version: int
    budget: dict[str, Any]
    last_observation: dict[str, Any] | None
    expert_result: dict[str, Any] | None
    # P5：显式正式命令与效果摘要；不混入只读动作结果。
    formal_effect: dict[str, Any] | None
    formal_result: dict[str, Any] | None
    # 任务上下文：run/section 是当前学习任务的权威范围；旧回合没有该字段。
    task_context: dict[str, Any]
    task_context_provided: bool
    visual_spec: dict[str, Any] | None
    example_id: str | None
    explicit_command: bool
    pending_actions: list[dict[str, Any]]
    current_action: dict[str, Any] | None
    plan_hints_only: bool
    tool_history: list[str]
    partial_replies: list[str]
    hints_only: bool
    # P4：当前回合只读学生卡摘要；按回合缓存，不每步重查。
    personalization_context: dict[str, Any] | None


class RuntimeRunnerProtocol(Protocol):
    async def run_turn(self, turn_id: str, *, owner: str | None = None) -> RuntimeTurnSnapshot | None:
        ...


class TeachingRuntime:
    runtime_version = "p3"

    def __init__(self, db: AsyncSession, *, model_step: ModelStepClient | None = None):
        self.db = db
        self.model_step = model_step or ModelStepClient()
        self.owner = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
        # 当前进程正在执行的回合；只用于给事件写入加执行权检查。
        self._run_guard: tuple[str, int, str, str] | None = None

    # ------------------------------------------------------------------ 回合时钟

    @staticmethod
    def _remaining_seconds(state: RuntimeGraphState) -> float:
        deadline = state.get("deadline_at")
        if not deadline:
            return float(settings.TEACHING_RUNTIME_TURN_TIMEOUT_SECONDS)
        try:
            return max(0.0, float(deadline) - time.time())
        except (TypeError, ValueError):
            return float(settings.TEACHING_RUNTIME_TURN_TIMEOUT_SECONDS)

    def _call_timeout(self, state: RuntimeGraphState, configured: float) -> float:
        """单次模型/工具超时不得超过统一回合截止时间。"""
        remaining = self._remaining_seconds(state)
        if remaining <= 0:
            raise TurnDeadlineExceeded("本次回合已到统一截止时间")
        return max(0.1, min(float(configured), remaining))

    @staticmethod
    def _deadline_from_snapshot() -> float:
        return time.time() + float(settings.TEACHING_RUNTIME_TURN_TIMEOUT_SECONDS)

    # ------------------------------------------------------------------ 会话与输入

    @staticmethod
    def conversation_id(student: int, course_id: int) -> str:
        return f"course:{student}:{course_id}"

    @staticmethod
    def parse_conversation(value: str, student: int) -> int:
        parts = value.split(":")
        if len(parts) != 3 or parts[0] != "course":
            raise problem(422, ErrorCode.INPUT_INVALID, "conversation_id 格式应为 course:<stu>:<course>")
        try:
            owner, course_id = int(parts[1]), int(parts[2])
        except ValueError:
            raise problem(422, ErrorCode.INPUT_INVALID, "conversation_id 格式应为 course:<stu>:<course>") from None
        if owner != student:
            raise problem(403, ErrorCode.FORBIDDEN_SCOPE, "会话不属于当前学生")
        if course_id <= 0:
            raise problem(422, ErrorCode.INPUT_INVALID, "课程标识不合法")
        return course_id

    async def _course(self, student: int, course_id: int):
        return await LearningRunService()._course(self.db, student, course_id)

    async def _conversation(self, student: int, conversation_id: str, *, lock: bool = False) -> LearningConversation:
        query = select(LearningConversation).where(
            LearningConversation.id == conversation_id,
            LearningConversation.stu_id == student,
        )
        if lock:
            query = query.with_for_update()
        row = (await self.db.execute(query)).scalar_one_or_none()
        if row is None:
            raise problem(404, ErrorCode.NOT_FOUND, "对话不存在")
        return row

    async def _resolve_context(
        self, student: int, course_id: int | None, conversation_id: str | None, *, lock: bool
    ) -> ConversationContext:
        if conversation_id and conversation_id.startswith("chat-"):
            context = await self._conversation(student, conversation_id, lock=lock)
            if course_id is not None and int(context.course_id) != course_id:
                raise problem(422, ErrorCode.INPUT_INVALID, "conversation_id 与 course_id 不一致")
            await self._course(student, int(context.course_id))
            return context
        if conversation_id:
            parsed = self.parse_conversation(conversation_id, student)
            if course_id is not None and parsed != course_id:
                raise problem(422, ErrorCode.INPUT_INVALID, "conversation_id 与 course_id 不一致")
            course_id = parsed
        if course_id is None:
            raise problem(422, ErrorCode.INPUT_INVALID, "请提供课程或对话标识")
        await self._course(student, course_id)
        return await self._context(student, course_id, lock=lock)

    async def _turn_context(self, turn: LearningTurn, *, lock: bool = True) -> ConversationContext:
        if turn.conversation_id.startswith("chat-"):
            return await self._conversation(int(turn.stu_id), turn.conversation_id, lock=lock)
        return await self._context(int(turn.stu_id), self._course_id(turn), lock=lock)

    async def create_conversation(self, student: int, body: CreateRuntimeConversation) -> RuntimeConversation:
        await self._course(student, body.course_id)
        row = LearningConversation(
            id=f"chat-{uuid4().hex}", stu_id=student, course_id=body.course_id, title=body.title,
        )
        self.db.add(row)
        await self.db.flush()
        result = RuntimeConversation.model_validate(row)
        await checkpoint_or_commit(self.db)
        return result

    async def list_conversations(
        self, student: int, course_id: int, *, query: str = "", include_archived: bool = False,
        limit: int = 30, offset: int = 0,
    ) -> list[RuntimeConversation]:
        await self._course(student, course_id)
        statement = select(LearningConversation).where(
            LearningConversation.stu_id == student, LearningConversation.course_id == course_id,
        )
        if not include_archived:
            statement = statement.where(LearningConversation.archived_at.is_(None))
        if term := query.strip():
            message_match = select(LearningTurn.id).where(
                LearningTurn.conversation_id == LearningConversation.id,
                LearningTurn.stu_id == student, LearningTurn.deleted_at.is_(None),
                LearningTurn.input["message"].as_string().icontains(term, autoescape=True),
            ).exists()
            statement = statement.where(or_(
                LearningConversation.title.icontains(term, autoescape=True), message_match,
            ))
        rows = await self.db.scalars(statement.order_by(
            LearningConversation.updated_at.desc(), LearningConversation.id,
        ).limit(limit).offset(offset))
        return [RuntimeConversation.model_validate(row) for row in rows]

    async def read_conversation(self, student: int, conversation_id: str) -> RuntimeConversation:
        row = await self._conversation(student, conversation_id)
        await self._course(student, int(row.course_id))
        return RuntimeConversation.model_validate(row)

    async def update_conversation(
        self, student: int, conversation_id: str, body: UpdateRuntimeConversation,
    ) -> RuntimeConversation:
        row = await self._conversation(student, conversation_id, lock=True)
        await self._course(student, int(row.course_id))
        if body.title is not None:
            row.title = body.title
        if body.archived is not None:
            row.archived_at = (row.archived_at or utcnow()) if body.archived else None
        await self.db.flush()
        await self.db.refresh(row)
        result = RuntimeConversation.model_validate(row)
        await checkpoint_or_commit(self.db)
        return result

    @staticmethod
    def _require_open_conversation(context: ConversationContext) -> None:
        if isinstance(context, LearningConversation) and context.archived_at is not None:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "请先恢复已归档的对话")

    async def _context(self, student: int, course_id: int, *, lock: bool = True) -> LearningWorkspaceContext:
        query = select(LearningWorkspaceContext).where(
            LearningWorkspaceContext.stu_id == student,
            LearningWorkspaceContext.course_id == course_id,
        )
        if lock and self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        row = (await self.db.execute(query)).scalars().first()
        if row is not None:
            return row
        row = LearningWorkspaceContext(stu_id=student, course_id=course_id, artifacts=[])
        self.db.add(row)
        try:
            await self.db.flush()
        except IntegrityError:
            await reset_session_after_error(self.db)
            query = select(LearningWorkspaceContext).where(
                LearningWorkspaceContext.stu_id == student,
                LearningWorkspaceContext.course_id == course_id,
            )
            # 并发首次创建同一会话时，败者必须重新加锁，不能拿着无锁行继续分配事件序号。
            if lock and self.db.get_bind().dialect.name != "sqlite":
                query = query.with_for_update()
            row = (await self.db.execute(query)).scalars().first()
            if row is None:
                raise
        return row

    async def _turn(self, student: int, turn_id: str, *, lock: bool = False) -> LearningTurn:
        query = select(LearningTurn).where(
            LearningTurn.id == turn_id,
            LearningTurn.stu_id == student,
            LearningTurn.deleted_at.is_(None),
        )
        if lock and self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        turn = (await self.db.execute(query)).scalars().first()
        if turn is None:
            raise problem(404, ErrorCode.NOT_FOUND, "运行回合不存在或已删除")
        return turn

    async def _execution(self, student: int, execution_id: str, *, lock: bool = False) -> tuple[LearningExecution, LearningTurn]:
        query = select(LearningExecution).where(LearningExecution.id == execution_id)
        if lock and self.db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        execution = (await self.db.execute(query)).scalars().first()
        if execution is None:
            raise problem(404, ErrorCode.NOT_FOUND, "执行尝试不存在")
        turn = await self._turn(student, execution.turn_id, lock=lock)
        return execution, turn

    async def _next_seq(self, context: ConversationContext) -> int:
        """原子分配会话事件序号。

        PostgreSQL 用单条 UPDATE ... RETURNING 串行化并发行；SQLite 单元测试
        仍走进程内递增。不能只读 ORM 字段再加一，否则并发首次受理会撞
        `uq_learning_event_seq`。
        """
        if self.db.get_bind().dialect.name == "sqlite":
            context.last_event_seq = int(context.last_event_seq or 0) + 1
            return context.last_event_seq
        if isinstance(context, LearningConversation):
            statement = update(LearningConversation).where(LearningConversation.id == context.id)
            sequence = LearningConversation.last_event_seq
        else:
            statement = update(LearningWorkspaceContext).where(
                LearningWorkspaceContext.stu_id == context.stu_id,
                LearningWorkspaceContext.course_id == context.course_id,
            )
            sequence = LearningWorkspaceContext.last_event_seq
        result = await self.db.execute(statement.values(
            last_event_seq=sequence + 1, updated_at=utcnow(),
        ).returning(sequence))
        value = int(result.scalar_one())
        context.last_event_seq = value
        return value

    async def _event(
        self,
        turn: LearningTurn,
        event_type: str,
        data: dict[str, Any] | None = None,
        *,
        execution_id: str | None = None,
        context: ConversationContext | None = None,
        commit: bool = True,
    ) -> int:
        if turn.deleted_at is not None:
            raise TurnCancelled("回合已删除")
        # 运行期事件也纳入执行权检查；取消收尾本身允许写“late_result_ignored”。
        if self._run_guard and self._run_guard[0] == turn.id and not turn.cancel_requested:
            _, generation, owner, execution_id = self._run_guard
            await self._ensure_execution_right(
                turn, generation, owner=owner, execution_id=execution_id or None,
            )
        context = context or await self._turn_context(turn)
        seq = await self._next_seq(context)
        event = LearningEvent(
            id=f"evt-{uuid4().hex[:20]}",
            stu_id=turn.stu_id,
            conversation_id=turn.conversation_id,
            turn_id=turn.id,
            execution_id=execution_id or turn.execution_id,
            seq=seq,
            type=event_type,
            payload=data or {},
            created_at=utcnow(),
            published_at=utcnow(),
        )
        self.db.add(event)
        turn.last_event_seq = max(int(turn.last_event_seq or 0), seq)
        if commit:
            await checkpoint_or_commit(self.db)
        return seq

    @staticmethod
    def _course_id(turn: LearningTurn) -> int:
        if turn.conversation_id.startswith("chat-"):
            return int(turn.input["course_id"])
        try:
            return int(turn.conversation_id.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            raise problem(409, ErrorCode.INTERNAL, "会话课程标识损坏") from None

    async def _validated_task_context(
        self, student: int, course_id: int, body: AcceptRuntimeTurn,
    ) -> tuple[dict[str, Any], bool]:
        """校验前端带入的 run/section，返回权威任务上下文。

        兼容旧客户端：完全没有传 run_id/section_uid 时不改变旧行为；显式传 null
        表示“当前没有任务”，由 P4 在切换时清理旧教学状态。
        """
        provided = bool({"run_id", "section_uid"} & set(body.model_fields_set))
        if not provided:
            return {}, False
        run_id = (body.run_id or "").strip()
        section_uid = (body.section_uid or "").strip()
        if not run_id:
            if section_uid:
                raise problem(422, ErrorCode.INPUT_INVALID, "section_uid 需要同时提供 run_id")
            return {}, True
        run = await self.db.get(LearningRun, run_id)
        if run is None or int(run.stu_id) != int(student) or int(run.course_id) != int(course_id):
            raise problem(404, ErrorCode.NOT_FOUND, "学习任务不存在或不属于当前学生")
        actual_section = ""
        if str(run.scope or "").startswith("node:"):
            actual_section = str(run.scope)[5:]
        if not actual_section:
            actual_section = str(run.node_uid or "")
        if section_uid and actual_section and section_uid != actual_section:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "section_uid 与当前学习任务不一致")
        context = {
            "run_id": str(run.id),
            "section_uid": section_uid or actual_section,
            "goal": str(run.goal or ""),
            "status": str(run.status or ""),
        }
        if method := (run.planning_input or {}).get("general_method"):
            context["method"] = str(method)
        if focus := body.reading_focus:
            control = LearningRunService()
            activity = await control._current(self.db, run)
            if (run.status != "active" or activity is None or activity.id != focus.activity_id
                    or activity.stu_id != student or activity.mode != "learn" or activity.status != "in_progress"):
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "当前阅读位置已变化，请重新选择")
            resource = await control._resource(self.db, run, activity)
            selected = reading_focus(reading_guide(run, resource), focus.focus_id) if resource.kind == "material" else None
            if selected is None:
                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "阅读段落或演示已更新，请重新选择")
            context["reading_focus"] = {**focus.model_dump(), "label": selected[0], "excerpt": selected[1]}
        return context, True

    async def accept_turn(self, student: int, body: AcceptRuntimeTurn) -> RuntimeTurnAccepted:
        if body.command is not None and body.command.kind == "formal" \
                and not settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED:
            raise problem(403, ErrorCode.WRITE_NOT_ENABLED,
                          "正式命令适配未启用；当前只允许只读教学动作")
        context = await self._resolve_context(student, body.course_id, body.conversation_id, lock=True)
        course_id = int(context.course_id)
        conversation_id = context.id if isinstance(context, LearningConversation) else self.conversation_id(student, course_id)

        # 能力在受理时收口：显式值必须命中注册表；auto 留给 P4 轻量路由；
        # 旧客户端省略字段时按 tutor 兼容，不能拿关键词猜练习/演示。
        requested_capability = body.capability
        if not settings.TEACHING_RUNTIME_CAPABILITIES_ENABLED:
            capability, capability_source = "tutor", "disabled"
        elif requested_capability is None or not requested_capability.strip():
            # 正式命令归 task；普通消息默认 tutor，保持旧客户端兼容。
            capability = "task" if (body.command is not None and body.command.kind == "formal") else "tutor"
            capability_source = "default"
        else:
            try:
                capability = normalize_capability(requested_capability)
            except CapabilityError as exc:
                raise problem(422, ErrorCode.CAPABILITY_UNKNOWN, str(exc)) from None
            capability_source = "auto" if capability == "auto" else "explicit"

        payload = body.model_dump(mode="json")
        if body.material is None:
            payload.pop("material", None)
        if body.reading_focus is None:
            payload.pop("reading_focus", None)
        payload["course_id"] = course_id
        payload["capability"] = capability
        payload["capability_source"] = capability_source
        digest = canonical_hash(payload)
        # P8：只记录实际运行版本，不进入幂等哈希；历史回合缺省按 P3 兼容。
        payload["_runtime_version"] = self.runtime_version
        existing = (await self.db.execute(
            select(LearningTurn).where(
                LearningTurn.stu_id == student,
                LearningTurn.conversation_id == conversation_id,
                LearningTurn.request_id == body.request_id,
            )
        )).scalars().first()
        if existing is not None:
            if existing.deleted_at is not None:
                raise problem(404, ErrorCode.NOT_FOUND, "请求对应的回合已删除")
            if existing.payload_hash != digest:
                raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "同一请求标识对应了不同输入")
            return RuntimeTurnAccepted(
                conversation_id=existing.conversation_id,
                turn_id=existing.id,
                status=TurnStatus(existing.status),
                capability=str((existing.input or {}).get("capability") or "tutor"),
                revision=int(existing.revision or 0),
                last_event_seq=int(existing.last_event_seq or 0),
                idempotent=True,
            )

        self._require_open_conversation(context)
        if body.expected_revision is not None and int(context.revision or 0) != body.expected_revision:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "会话版本已变化，请刷新后重试")
        if body.expected_teaching_version is not None and int(context.teaching_version or 0) != body.expected_teaching_version:
            raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "教学状态版本已变化，请刷新后重试")
        task_context, task_context_provided = await self._validated_task_context(student, course_id, body)
        payload["task_context"] = task_context
        payload["task_context_provided"] = task_context_provided
        if body.material is not None:
            payload["display_message"] = f"{body.message}\n\n附件：{body.material.name}"
        if focus := task_context.get("reading_focus"):
            payload["display_message"] = f"{body.message}\n\n引用：{focus['label']}"
        if isinstance(context, LearningConversation) and not context.revision and context.title == "新对话":
            context.title = " ".join(body.message.split())[:60] or context.title

        turn = LearningTurn(
            id=f"turn-{uuid4().hex[:24]}",
            stu_id=student,
            conversation_id=conversation_id,
            request_id=body.request_id,
            payload_hash=digest,
            kind=(body.command.kind if body.command else "message"),
            status=TurnStatus.ACCEPTED.value,
            revision=int(context.revision or 0) + 1,
            generation=0,
            input=payload,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        context.revision = turn.revision
        self.db.add(turn)
        try:
            await self.db.flush()
        except IntegrityError:
            await reset_session_after_error(self.db)
            existing = (await self.db.execute(
                select(LearningTurn).where(
                    LearningTurn.stu_id == student,
                    LearningTurn.conversation_id == conversation_id,
                    LearningTurn.request_id == body.request_id,
                )
            )).scalars().first()
            if existing is None:
                raise
            if existing.payload_hash != digest:
                raise problem(409, ErrorCode.CONFLICT_REQUEST_REPLAY, "同一请求标识对应了不同输入") from None
            return RuntimeTurnAccepted(
                conversation_id=existing.conversation_id, turn_id=existing.id,
                status=TurnStatus(existing.status),
                capability=str((existing.input or {}).get("capability") or "tutor"),
                revision=int(existing.revision or 0),
                last_event_seq=int(existing.last_event_seq or 0), idempotent=True,
            )
        await self._event(
            turn, "turn_accepted",
            {"kind": turn.kind, "message": body.message[:400], "command": turn.kind,
             "capability": capability, "capability_source": capability_source,
             "run_id": task_context.get("run_id"), "section_uid": task_context.get("section_uid")},
            context=context, commit=False,
        )
        await self._event(
            turn, "capability_selected",
            {"capability": capability, "source": capability_source,
             "label": capability if capability != "auto" else "自动"},
            context=context, commit=False,
        )
        await checkpoint_or_commit(self.db)
        return RuntimeTurnAccepted(
            conversation_id=conversation_id,
            turn_id=turn.id,
            status=TurnStatus.ACCEPTED,
            capability=capability,
            revision=turn.revision,
            last_event_seq=turn.last_event_seq,
        )

    # ------------------------------------------------------------------ 读取

    async def snapshot(self, student: int, turn_id: str) -> RuntimeTurnSnapshot:
        turn = await self._turn(student, turn_id)
        context = await self._turn_context(turn, lock=False)
        return self._snapshot(turn, event_floor=int(context.event_floor or 0))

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
        """P3 未启用教学状态时返回空摘要，保持 API 形状稳定。"""
        if conversation_id:
            await self._resolve_context(student, course_id, conversation_id, lock=False)
        else:
            await self._course(student, course_id)
        return {"schema_version": "teaching-state/1.0.0", "version": 0, "goal": {}, "constraints": [],
                "evidence": [], "hypotheses": [], "strategy": {}, "artifacts": [], "budget": {}}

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

    # ------------------------------------------------------------------ 等待、取消、删除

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

    # ------------------------------------------------------------------ 租约与恢复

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
            LearningTurn.id == turn_id, LearningTurn.deleted_at.is_(None)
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

    # ------------------------------------------------------------------ 执行

    async def run_turn(self, turn_id: str, *, owner: str | None = None) -> RuntimeTurnSnapshot | None:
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
             "generation": turn.generation},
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

    # ------------------------------------------------------------------ 图节点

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

    async def node_decide(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        if focus := (state.get("task_context") or {}).get("reading_focus"):
            return await self._reading_fallback(state, focus)
        if state.get("tool_result") is not None:
            return await self._decide_after_tool(state)
        command = state.get("command") or {"kind": "auto", "arguments": {}}
        resume = state.get("resume")
        if resume:
            merged = self._merge_resume(command, resume)
            if merged.get("kind") == "wait_more":
                return await self._wait_state(turn, state, merged)
            command = merged
        kind = command.get("kind") or "auto"
        if kind == "note":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": str(command.get("arguments", {}).get("text") or state.get("message") or "已记录。"),
                "artifact_type": "note", "artifact_status": "validated",
            }}
        if kind == "auto":
            if not settings.TEACHING_RUNTIME_MODEL_STEP_ENABLED:
                return {**state, "phase": "decided", "decision": {
                    "kind": "finish",
                    "text": "教学运行时 P3 只读骨架已接收这条消息。开放教学策略将在 P4 接入；"
                            "当前可用只读动作验证事件、等待和恢复，不会创建任务或写学习账本。",
                    "artifact_type": "runtime_note", "artifact_status": "draft",
                }}
            await self.renew_lease(
                turn.id, owner=str(state.get("lease_owner") or turn.lease_owner or ""),
                generation=int(state.get("generation", 0)),
            )
            try:
                decision = await asyncio.wait_for(
                    self.model_step.decide(
                        student=state["student_id"], course_id=state["course_id"],
                        message=state.get("message", ""), command=command,
                    ),
                    timeout=self._call_timeout(state, settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS),
                )
            except TimeoutError:
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_UNAVAILABLE.value,
                    "message": "模型步超过本次回合剩余时间，已保留已完成结果，请稍后重试。",
                }}
            except Exception as exc:  # 模型不可用不伪装成教学结论
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_UNAVAILABLE.value,
                    "message": f"模型步暂不可用：{str(exc)[:200]}",
                }}
            return await self._decision_state(turn, state, decision)
        if kind == "finish":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": str(command.get("arguments", {}).get("text") or "已结束本轮。"),
                "artifact_type": "note", "artifact_status": "validated",
            }}
        decision = self._tool_decision(kind, dict(command.get("arguments") or {}), state)
        return await self._decision_state(turn, state, decision)

    async def _decision_state(
        self, turn: LearningTurn, state: RuntimeGraphState, decision: ModelStepDecision
    ) -> RuntimeGraphState:
        if decision.kind == "wait":
            return await self._wait_state(turn, state, {
                "wait_kind": decision.wait_kind or WaitKind.CLARIFICATION.value,
                "prompt": decision.prompt or "请补充继续所需的信息。",
                "binding": decision.binding or {},
                "wait_payload": decision.wait_payload or {},
            })
        if decision.kind == "fail":
            return {**state, "phase": "failed", "error": {
                "code": decision.error_code or ErrorCode.INTERNAL.value,
                "message": decision.message or "模型步失败",
            }}
        if decision.kind == "finish":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": decision.text or "本轮已结束。",
                "artifact_type": "model_note", "artifact_status": "draft",
            }}
        return {**state, "phase": "decided", "decision": {
            "kind": "tool", "name": decision.tool, "arguments": decision.arguments or {},
            "tool_call_id": f"call-{uuid4().hex[:16]}",
        }}

    def _tool_decision(self, kind: str, arguments: dict[str, Any], state: RuntimeGraphState) -> ModelStepDecision:
        missing = self._missing_fields(kind, arguments)
        if missing:
            return ModelStepDecision(
                kind="wait", wait_kind=WaitKind.CLARIFICATION.value,
                prompt=self._missing_prompt(missing),
                binding={"tool": kind, "arguments": arguments, "missing": missing},
                wait_payload={"tool": kind, "arguments": arguments, "missing": missing},
            )
        return ModelStepDecision(kind="tool", tool=kind, arguments=arguments)

    @staticmethod
    def _missing_fields(kind: str, arguments: dict[str, Any]) -> list[str]:
        required = {
            "read_learning_evidence": ["section_uid"],
            "read_visible_source": ["section_uid"],
            "find_reference": ["query"],
            "find_exercise": ["section_code"],
            "list_resumable_runs": [],
            "simulate_example": ["algorithm"],
            "compare_trace": ["algorithm"],
        }.get(kind, [])
        missing = [key for key in required if not arguments.get(key)]
        if kind in {"simulate_example", "compare_trace"} and not missing:
            algorithm = arguments.get("algorithm")
            if algorithm == "huffman" and not arguments.get("weights"):
                missing.append("weights")
            elif algorithm == "bfs" and (not arguments.get("edges") or not arguments.get("start")):
                missing.append("edges" if not arguments.get("edges") else "start")
            elif algorithm == "circular_queue" and (
                arguments.get("capacity") is None or arguments.get("operations") is None
            ):
                missing.append("capacity" if arguments.get("capacity") is None else "operations")
            elif algorithm == "stack" and not arguments.get("stack_operations"):
                missing.append("stack_operations")
            elif algorithm == "quick_partition" and not arguments.get("values"):
                missing.append("values")
            elif algorithm in {"tree_inorder", "tree_traversal"} and (
                not arguments.get("root") or not arguments.get("children")
            ):
                missing.append("root" if not arguments.get("root") else "children")
            elif algorithm == "binary_search" and (
                not arguments.get("values") or arguments.get("target") is None
            ):
                missing.append("values" if not arguments.get("values") else "target")
            elif algorithm == "shortest_path" and (
                not arguments.get("weighted_edges") or not arguments.get("start")
            ):
                missing.append("weighted_edges" if not arguments.get("weighted_edges") else "start")
            if kind == "compare_trace" and not arguments.get("checkpoints"):
                missing.append("checkpoints")
        return missing

    @staticmethod
    def _missing_prompt(missing: list[str]) -> str:
        names = {
            "section_uid": "小节稳定 UID（例如 6.3 节点）",
            "query": "检索关键词",
            "section_code": "小节编号（例如 6.3）",
            "algorithm": "演算类型（huffman、bfs、circular_queue、tree_inorder、tree_traversal、stack、quick_partition、binary_search、shortest_path）",
            "weights": "3～6 个正整数权值，例如 [5,7,10]",
            "edges": "无向边表，例如 [[\"A\",\"B\"],[\"B\",\"C\"]]",
            "weighted_edges": "带权边表，例如 [[\"A\",\"B\",2],[\"B\",\"D\",4]]",
            "start": "起点字母",
            "target": "折半查找目标值",
            "target_vertex": "最短路径终点字母（可选）",
            "capacity": "循环队列容量",
            "operations": "操作序列，正整数入队、null 出队",
            "stack_operations": '栈操作序列，如 ["push:A","push:B","pop"]',
            "values": "有序/待划分数组，如 [5,3,8,4,2]",
            "root": "二叉树根节点",
            "children": "每个节点的左右孩子，如 {\"A\":{\"left\":\"B\",\"right\":\"C\"}}",
            "checkpoints": "学生已记录的检查点，如 [{\"step\":3,\"queue\":[\"D\"]}]",
        }
        return "请补充" + "、".join(names.get(key, key) for key in missing) + "。"

    async def _result_trace(self, turn: LearningTurn) -> list[dict[str, Any]]:
        from app.services.teaching_runtime.trace import trace_entries

        rows = (await self.db.execute(
            select(LearningEvent).where(LearningEvent.turn_id == turn.id)
            .order_by(LearningEvent.seq.desc()).limit(200)
        )).scalars().all()
        return trace_entries([{"type": row.type, "data": row.payload} for row in reversed(rows)])

    async def _wait_state(
        self, turn: LearningTurn, state: RuntimeGraphState, wait_decision: dict[str, Any]
    ) -> RuntimeGraphState:
        await self._ensure_execution_right(
            turn, int(state.get("generation", 0)),
            owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            execution_id=turn.execution_id,
        )
        wait_id = f"wait-{uuid4().hex[:20]}"
        binding = dict(wait_decision.get("binding") or {})
        payload = dict(wait_decision.get("wait_payload") or {})
        if state.get("pending_actions"):
            payload["pending_actions"] = state["pending_actions"]
        if state.get("current_action"):
            payload["current_action"] = state["current_action"]
        if state.get("plan_hints_only"):
            payload["plan_hints_only"] = True
        if state.get("hints_only"):
            payload["hints_only"] = True
        prompt = str(wait_decision.get("prompt") or "请补充继续所需的信息。")
        options = [dict(item) for item in (wait_decision.get("options") or []) if isinstance(item, dict)]
        allow_free_text = bool(wait_decision.get("allow_free_text", True))
        free_text_label = str(wait_decision.get("free_text_label") or "以上都不合适，自己说")[:80]
        turn.wait_id = wait_id
        turn.wait_kind = str(wait_decision.get("wait_kind") or WaitKind.CLARIFICATION.value)
        turn.wait_status = WaitStatus.OPEN.value
        turn.wait_payload = {
            "prompt": prompt, "binding": binding, **payload,
            "options": options[:4], "allow_free_text": allow_free_text,
            "free_text_label": free_text_label,
        }
        turn.wait_expires_at = utcnow() + timedelta(hours=1)
        turn.status = TurnStatus.WAITING.value
        from app.services.teaching_runtime.result import build_result, merge_result

        turn.updated_at = utcnow()
        await self._event(
            turn, "wait",
            {"wait_id": wait_id, "kind": turn.wait_kind, "prompt": prompt,
             "binding": binding, "options": options[:4],
             "allow_free_text": allow_free_text, "free_text_label": free_text_label},
            commit=False,
        )
        artifacts = list(state.get("artifacts") or [])
        envelope = build_result(
            capability=str(state.get("capability") or "tutor"), status="waiting",
            text="\n\n".join(state.get("partial_replies") or []), artifacts=artifacts,
            budget=state.get("budget"), trace=await self._result_trace(turn), trace_ref=f"turn:{turn.id}:trace",
        )
        turn.result = merge_result({"artifacts": artifacts}, envelope)
        await checkpoint_or_commit(self.db)
        return {**state, "phase": "waiting", "wait_id": wait_id, "status": TurnStatus.WAITING.value}

    def _merge_resume(self, command: dict[str, Any], resume: dict[str, Any]) -> dict[str, Any]:
        wait_payload = dict(resume.get("wait_payload") or {})
        tool = wait_payload.get("tool")
        arguments = dict(wait_payload.get("arguments") or {})
        missing = list(wait_payload.get("missing") or [])
        if not tool or not missing:
            return {"kind": "note", "arguments": {"text": str(resume.get("answer") or "已补充。")}}
        answer = str(resume.get("answer") or "").strip()
        if not answer:
            return {"kind": "wait_more", "prompt": self._missing_prompt(missing), "binding": wait_payload,
                    "wait_payload": wait_payload}
        field = missing[0]
        if field in ("weights", "edges", "operations"):
            try:
                arguments[field] = json.loads(answer)
            except json.JSONDecodeError:
                return {"kind": "wait_more", "prompt": "请用 JSON 数组补充该字段。", "binding": wait_payload,
                        "wait_payload": wait_payload}
        elif field in ("capacity", "limit"):
            try:
                arguments[field] = int(answer)
            except ValueError:
                return {"kind": "wait_more", "prompt": "请补充一个整数。", "binding": wait_payload,
                        "wait_payload": wait_payload}
        else:
            arguments[field] = answer
        remaining = [key for key in missing[1:] if not arguments.get(key)]
        if remaining:
            payload = {**wait_payload, "arguments": arguments, "missing": remaining}
            return {"kind": "wait_more", "prompt": self._missing_prompt(remaining), "binding": payload,
                    "wait_payload": payload}
        return {"kind": tool, "arguments": arguments}

    async def _decide_after_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        error = state.get("tool_error")
        if error:
            return {**state, "phase": "failed", "error": error}
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": state.get("text") or "只读动作已完成。",
            "artifact_type": state.get("artifact", {}).get("type") if state.get("artifact") else "tool_result",
            "artifact_status": "validated", "artifact": state.get("artifact"),
        }}

    async def node_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        decision = state.get("decision") or {}
        name = decision.get("name")
        arguments = dict(decision.get("arguments") or {})
        if not name:
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.INTERNAL.value, "message": "运行时缺少动作名"}}
        if name in {"read_learning_evidence", "read_visible_source", "read_fact_card",
                    "list_resumable_runs", "read_learning_history", "read_learning_memory",
                    "read_review_due", "read_study_plan"}:
            arguments.setdefault("course_id", state["course_id"])
        if name == "read_learning_memory":
            task_section = str((state.get("task_context") or {}).get("section_uid") or "")
            if task_section:
                arguments.setdefault("section_uid", task_section)
        section_uid = arguments.get("section_uid")
        personalization = await self._personalization(state["student_id"], state["course_id"])
        independent_check = await self._independent_check(state["student_id"], state["course_id"], state=state)
        ctx = ToolContext(
            student_id=state["student_id"], course_id=state["course_id"],
            subject_id=str(state.get("subject_id") or "data_structures"),
            section_uid=str(section_uid) if section_uid else None,
            personalization_enabled=personalization,
            independent_check_active=independent_check,
            turn_id=turn.id, execution_id=turn.execution_id,
            trace_id=turn.id, revision=int(turn.revision or 0),
            generation=int(state.get("generation", 0)), schema_version=CONTRACT_VERSION,
        )
        executor = build_readonly_executor(
            ExistingLearningEvidencePort(self.db, state["student_id"]),
            ExistingVisibleSourcePort(self.db, state["student_id"]),
            ExistingResumableRunsPort(self.db, state["student_id"]),
            history_port=ExistingLearningHistoryPort(self.db, state["student_id"]),
            memory_port=ExistingLearningMemoryPort(self.db, state["student_id"]),
            review_port=ExistingReviewDuePort(self.db, state["student_id"]),
            study_plan_port=ExistingStudyPlanPort(self.db, state["student_id"]),
            material_quote_adapter=MaterialQuoteAdapter(self.db, turn),
            open_review_adapter=OpenReviewAdapter(self.db, turn),
            fact_card_port=ExistingFactCardPort(self.db, state["student_id"]),
        )
        call = ToolCall(
            tool_call_id=str(decision.get("tool_call_id") or f"call-{uuid4().hex[:16]}"),
            name=name, version="1.0.0", arguments=arguments,
        )
        await self._event(turn, "tool_started", {"name": name, "arguments": arguments}, commit=True)
        if not await self.renew_lease(
            turn.id, owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            generation=int(state.get("generation", 0)),
        ):
            raise ExecutionLost("租约续期失败，执行权已转移")
        try:
            result: ToolResult = await asyncio.wait_for(
                executor.execute(call, ctx),
                timeout=self._call_timeout(state, settings.TEACHING_RUNTIME_TOOL_TIMEOUT_SECONDS),
            )
        except TimeoutError:
            await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
            error = {"code": ErrorCode.TOOL_TIMEOUT.value, "message": "工具调用超过本次回合剩余时间"}
            await self._event(turn, "tool_error", {"name": name, **error}, commit=False)
            return {**state, "phase": "tool_done", "tool_error": error,
                    "steps": int(state.get("steps", 0)) + 1}
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        if not result.ok:
            error = result.error.model_dump(mode="json") if result.error else {
                "code": ErrorCode.INTERNAL.value, "message": "工具失败"}
            await self._event(turn, "tool_error", {"name": name, **error}, commit=False)
            return {**state, "phase": "tool_done", "tool_error": error, "steps": int(state.get("steps", 0)) + 1}
        data = result.data or {}
        text, artifact = self._artifact(name, data, state, decision)
        await self._event(turn, "tool_finished", {
            "name": name, "duration_ms": result.duration_ms,
            "source_count": 1 if name == "read_visible_source" else len(data.get("sources") or []),
        }, commit=False)
        await self._event(turn, "artifact_validated", {
            "artifact_id": artifact["artifact_id"], "type": artifact["type"],
            "status": artifact["status"], "data": artifact.get("data", {}),
        }, commit=False)
        await checkpoint_or_commit(self.db)
        return {
            **state, "phase": "tool_done", "tool_result": data, "tool_error": None,
            "text": text, "artifact": artifact, "steps": int(state.get("steps", 0)) + 1,
        }

    async def _personalization(self, student: int, course_id: int) -> bool:
        row = await self.db.get(LearnerCourseState, (student, course_id))
        return bool(row.personalization) if row is not None else True

    async def _independent_check(self, student: int, course_id: int, *, state: RuntimeGraphState | None = None) -> bool:
        """当前是否有未受助独立验证；与工作台共用同一守卫。"""
        from app.services.learning_tool_registry import guard_independent

        ordinary = bool(state and str(state.get("conversation_id") or "").startswith("chat-")
                        and state.get("task_context_provided") and not (state.get("task_context") or {}).get("run_id"))
        try:
            await guard_independent(self.db, student, course_id, exposed_only=ordinary)
        except HTTPException as exc:
            if exc.status_code == 409:
                return True
            raise
        return False

    def _artifact(
        self, name: str, data: dict[str, Any], state: RuntimeGraphState, decision: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        artifact_id = f"artifact-{uuid4().hex[:20]}"
        source_refs = [f"tool:{name}:1.0.0"]
        if name == "read_learning_evidence":
            text = (
                f"本人小节证据：{data.get('section_name', '')}（{data.get('status', '')}）。"
                f"最近错题 {len(data.get('recent_errors') or [])} 条，"
                f"卡点 {len(data.get('stuck_points') or [])} 条。"
            )
        elif name == "find_reference":
            sources = data.get("sources") or []
            titles = "、".join(item["title"] for item in sources[:5] if item.get("title"))
            text = f"公开资料索引\n\n{titles}" if titles else (
                data.get("clarification") or "没有找到匹配的公开资料。"
            )
            if data.get("online_status") == "unavailable":
                text += "\n\n在线检索暂时连不上。" + ("可先打开已登记的资料。" if sources else "可以稍后重试。")
            elif data.get("online_status") == "empty":
                text += "\n\n在线暂未找到匹配的原站入口。"
            elif data.get("online_status") == "disabled":
                text += "\n\n当前环境未开启在线检索。"
            elif data.get("online_status") == "no_topic" and not sources:
                text = "请补充想查的算法、具体问题或教材小节，例如“快速排序的双指针交换”。"
        elif name == "find_exercise":
            exercises = data.get("exercises") or []
            collections = data.get("collections") or []
            text = f"找到 {len(exercises)} 条题库记录和 {len(collections)} 个外部练习入口。"
        elif name == "demonstrate_method":
            text = f"用一道固定例子演示{data.get('label', '')}。\n\n{data.get('summary', '')}"
        elif name == "demonstrate_process":
            text = "可以逐步查看下方的算法过程。"
        elif name == "analyze_quantitative":
            text = str(data.get("summary") or "")
        elif name == "verify_material_quotes":
            source_refs.append(f"attachment:{data['source_turn']}")
            found = sum(item["found"] for item in data["findings"])
            text = f"在附件摘录中逐字核对了 {len(data['findings'])} 条引文，其中 {found} 条能定位。"
        elif name == "review_open_answer":
            source_refs.append(f"learner-answer:{data['source_turn']}")
            text = "根据你的作答给出了逐项修改建议，供你修改和复核。"
        elif name == "simulate_example":
            feedback = data.get("feedback")
            feedback_text = ""
            if isinstance(feedback, dict):
                feedback_text = (
                    "回答正确。" if feedback.get("correct")
                    else f"回答不正确，应为 {feedback.get('expected')}。"
                )
            if data.get("algorithm") == "tree_inorder":
                lines = []
                for index, step in enumerate((data.get("steps") or [])[:8], 1):
                    lines.append(
                        f"{index}. {step.get('action', '')} {step.get('node', '')}；"
                        f"栈={step.get('stack', [])}；已访问={step.get('visited', [])}"
                    )
                text = f"{data.get('description', '')}\n\n" + "\n".join(lines)
            elif data.get("algorithm") == "circular_queue":
                lines = []
                for index, step in enumerate((data.get("steps") or [])[:8], 1):
                    lines.append(
                        f"{index}. {step.get('text', '')}；front={step.get('front')}、"
                        f"rear={step.get('rear')}、count={step.get('count')}"
                    )
                text = f"{data.get('description', '')}\n\n" + "\n".join(lines)
            elif data.get("algorithm") == "tree_traversal":
                text = (
                    f"{data.get('description', '')}\n\n"
                    f"先序：{'、'.join(data.get('preorder') or [])}\n"
                    f"中序：{'、'.join(data.get('inorder') or [])}\n"
                    f"后序：{'、'.join(data.get('postorder') or [])}"
                )
                first = data.get("first_difference")
                if first:
                    text += f"\n首个差异：第 {first.get('index') + 1} 位，先序 {first.get('preorder')}，中序 {first.get('inorder')}。"
            elif data.get("algorithm") == "binary_search":
                lines = []
                for index, step in enumerate((data.get("steps") or [])[:8], 1):
                    lines.append(f"{index}. {step.get('text', '')}")
                text = f"{data.get('description', '')}\n\n" + "\n".join(lines)
            elif data.get("algorithm") == "shortest_path":
                lines = [
                    f"第 {index} 步：{step.get('label', '')}；" +
                    "、".join(f"{vertex}={step.get('distances', {}).get(vertex)}" for vertex in (data.get("nodes") or []))
                    for index, step in enumerate((data.get("steps") or [])[:8])
                ]
                route = data.get("routes", {}).get(data.get("target") or "", [])
                text = (
                    f"{data.get('description', '')}\n\n" + "\n".join(lines) +
                    f"\n目标 {data.get('target')}：{' → '.join(route) if route else '不可达'}；距离 {data.get('distance')}。"
                )
            elif data.get("algorithm") == "critical_path":
                times = "、".join(f"{node}（{data['earliest'][node]} / {data['latest'][node]}）"
                                 for node in data["order"])
                activities = "、".join(f"{start}→{end}（{duration}）"
                                     for start, end, duration in data["critical_edges"])
                text = (
                    f"{data['description']}\n\n按拓扑序正推最早时间，逆拓扑序倒推最迟时间。"
                    f"各事件的最早 / 最迟时间为 {times}。\n\n"
                    f"零时差的关键活动为 {activities}。关键活动的工期延误会推迟整个工程。"
                )
            elif data.get("algorithm") == "huffman":
                text = (
                    f"{data.get('description', '')}\n\nWPL={data.get('wpl')}；编码："
                    + "、".join(f"{key}={value}" for key, value in (data.get("codes") or {}).items())
                )
            else:
                text = f"{data.get('description', '')}\n\n" + "\n".join(
                    f"{index}. {step.get('text', '')}" for index, step in enumerate((data.get("steps") or [])[:8], 1)
                )
            if feedback_text:
                text = feedback_text + "\n\n" + text
        elif name == "compare_trace":
            status = data.get("status")
            if status == "difference":
                text = (
                    f"检查点核对：第 {data.get('step')} 步的 {data.get('field')} 不一致；"
                    f"你记录 {data.get('chosen')}，应为 {data.get('expected')}。"
                )
            elif status == "observed_match":
                text = "检查点核对：已记录步骤均一致。"
            else:
                text = "检查点核对：还没有可核对的步骤，请补充步号、队列或栈内容。"
        elif name == "read_visible_source":
            text = str(data.get("content") or "")
        elif name == "read_fact_card":
            concept = str(data.get("concept") or "")
            cards = data.get("cards") or []
            for item in data.get("evidence") or []:
                if item.get("chunk_id") is not None:
                    source_refs.append(f"chunk:{item['chunk_id']}")
            if not data.get("found"):
                text = str(data.get("message") or "图谱中没有该概念的事实卡。")
                suggestions = data.get("suggestions") or []
                if suggestions:
                    text += "候选：" + "、".join(suggestions[:6])
            elif not cards:
                text = f"{concept} 暂无事实卡；请改用教材切片，不要补造。"
            else:
                card = cards[0]
                complexity = card.get("complexity") or {}
                evidence = data.get("evidence") or []
                evidence_text = "\n".join(
                    f"[课程讲义 chunk {item.get('chunk_id')}] {str(item.get('quote') or '')[:300]}"
                    for item in evidence[:3]
                ) or "无逐字证据"
                def _clip(items, limit: int) -> str:
                    values = [str(item)[:80] for item in (items or [])[:limit]]
                    return "；".join(values) or "无"
                text = (
                    f"{concept} 事实卡（{data.get('review_status') or 'unreviewed'}）："
                    f"{card.get('summary', '')}\n"
                    f"【课程讲义原文，仅以下 quote 可逐字引用；不是出版教材】\n{evidence_text}\n"
                    f"【事实卡字段，不是教材原文】\n"
                    f"条件：{_clip(card.get('conditions'), 3)}\n"
                    f"步骤：{_clip(card.get('steps'), 4)}\n"
                    f"不变量：{_clip(card.get('invariants'), 3)}\n"
                    f"常见错误：{_clip(card.get('common_errors'), 3)}\n"
                    f"时间：{complexity.get('time', '')}；空间：{complexity.get('space', '')}\n"
                    "引用时须同时给出 chunk_id 和原文；只能引用 quote 中实际出现的文字，不得把事实卡字段标成课程讲义原文。"
                )
        elif name == "list_resumable_runs":
            text = f"本人可续接任务 {len(data.get('runs') or [])} 条。"
        elif name == "read_learning_history":
            session = data.get("session") or {}
            profile = data.get("profile") or {}
            text = (
                f"本人最近 {session.get('turn_count', 0)} 个回合；"
                f"薄弱概念 {len(profile.get('weak_concepts') or [])} 个；"
                f"教学备注 {len(profile.get('teaching_notes') or [])} 条。"
            )
        elif name == "read_learning_memory":
            items = data.get("items") or []
            anchor = data.get("anchor") or {}
            if items:
                text = (f"本人该检查点记忆 {len(items)} 条（匹配层级 {anchor.get('matched_level', 'none')}）；"
                        "这些是学生个人教学记忆，不是教材证据或掌握度结论。")
            else:
                text = "本人该检查点暂无记录；无记录不代表学生不会，不据此推断掌握或缺口。"
        elif name == "read_review_due":
            text = f"本人到期复习项 {int(data.get('due') or len(data.get('items') or []))} 条。"
        elif name == "read_study_plan":
            text = f"本人当前学习路线 {len(data.get('plans') or [])} 条；只读，不创建任务。"
        else:
            text = str(data)
        artifact = {
            "artifact_id": artifact_id, "type": name, "version": "1.0.0",
            "status": "draft" if name in {"review_open_answer", "demonstrate_process"} else "validated",
            "source_refs": source_refs, "dependency_refs": [],
            "data": data,
        }
        return text, artifact

    async def node_finish(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        decision = state.get("decision") or {}
        text = str(decision.get("text") or state.get("text") or "本轮已结束。")
        if state.get("partial_replies"):
            text = "\n\n".join([*state["partial_replies"], text])
        artifact = decision.get("artifact") or state.get("artifact")
        artifacts = list(state.get("artifacts") or [])
        if artifact and artifact.get("artifact_id") not in {item.get("artifact_id") for item in artifacts}:
            artifacts.append(artifact)
        elif not artifact and decision.get("artifact_type"):
            artifacts.append({
                "artifact_id": f"artifact-{uuid4().hex[:20]}",
                "type": decision.get("artifact_type"), "version": "1.0.0",
                "status": decision.get("artifact_status", "draft"),
                "source_refs": [], "dependency_refs": [], "data": {},
            })
        turn.result = {"text": text, "artifacts": artifacts, "submitted": False}
        from app.services.teaching_runtime.result import build_result, merge_result

        envelope = build_result(
            capability=str(state.get("capability") or "tutor"),
            status="finished", text=text, artifacts=artifacts,
            budget=dict(state.get("budget") or {}),
            trace_ref=f"turn:{turn.id}:trace",
        )
        turn.result = merge_result(turn.result, envelope)
        turn.status = TurnStatus.FINISHED.value
        turn.finished_at = utcnow()
        turn.updated_at = utcnow()
        await self._event(turn, "text_delta", {"text": text}, commit=False)
        if decision.get("artifact_type") == "model_note":
            await self._event(turn, "artifact_draft", {"type": decision.get("artifact_type"), "text": text}, commit=False)
        await self._event(turn, "capability_finished", {
            "capability": str(state.get("capability") or "tutor"),
            "status": "finished",
        }, commit=False)
        await self._event(turn, "turn_finished", {"status": "finished"}, commit=False)
        await self._finish_result(turn, state)
        await checkpoint_or_commit(self.db)
        return {**state, "phase": "finished", "status": TurnStatus.FINISHED.value, "text": text, "artifacts": artifacts}

    async def _finish_result(self, turn: LearningTurn, state: RuntimeGraphState) -> None:
        """子运行时在同一事务内补齐终态字段，供事件订阅方立即读取。"""

    async def node_fail(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        error = state.get("error") or {"code": ErrorCode.INTERNAL.value, "message": "运行时失败"}
        execution = await self.db.get(LearningExecution, turn.execution_id) if turn.execution_id else None
        await self._finalize_failed(
            turn, execution, error.get("code", ErrorCode.INTERNAL.value), error.get("message", "运行时失败"), state=state,
            expected_generation=int(state.get("generation", 0)),
            owner=str(state.get("lease_owner") or turn.lease_owner or ""),
        )
        return {**state, "phase": "failed", "status": TurnStatus.FAILED.value, "error": error}

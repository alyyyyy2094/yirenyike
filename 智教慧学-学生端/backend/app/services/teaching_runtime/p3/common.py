"""P3 运行时公共类型、常量与纯函数。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Protocol, TypedDict

from fastapi import HTTPException

from app.models.learning_run import LearningWorkspaceContext
from app.models.teaching_runtime import LearningConversation
from app.schemas.teaching_runtime import RuntimeTurnSnapshot
from app.services.teaching_runtime.contracts import ErrorCode

TERMINAL_TURN_STATUSES = {"finished", "failed", "cancelled"}
RUNNABLE_TURN_STATUSES = {"accepted", "running"}
ConversationContext = LearningConversation | LearningWorkspaceContext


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
    tool_activity: list[dict[str, str]]
    demo_expectation: dict[str, Any] | None
    demo_repair_attempted: bool
    partial_replies: list[str]
    hints_only: bool
    # 已发但尚未定稿的流式教学视图；遇到 learner_answer 等待时撤回。
    provisional_views: list[str]
    # P4：当前回合只读学生卡摘要；按回合缓存，不每步重查。
    personalization_context: dict[str, Any] | None


class RuntimeRunnerProtocol(Protocol):
    async def run_turn(self, turn_id: str, *, owner: str | None = None) -> RuntimeTurnSnapshot | None:
        ...

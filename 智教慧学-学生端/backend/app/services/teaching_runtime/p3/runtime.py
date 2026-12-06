"""教学运行时 P3 持久只读骨架（facade）。

会话、租约、执行、读取、清理与图节点分别位于 `session.py`、`lease.py`、
`execution.py`、`teaching.py`、`cleanup.py`、`nodes.py`；本文件只保留公共入口、
构造和时钟/会话标识工具，保持既有导入路径与 `TeachingRuntime` 类型不变。

设计边界：
- `learning_turns` / `learning_executions` / `learning_events` 是运行时状态权威；
- LangGraph 负责单回合节点编排，应用快照是跨进程恢复的等价持久化；
- 所有动作经 P1 统一执行器授权，只读，不写掌握度、正式作答或任务账本；
- 等待是一等运行状态：保存快照后结束尝试，恢复时创建关联的新回合与新执行尝试。
"""
from __future__ import annotations

import os
import socket
import time
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.teaching_runtime.contracts import ErrorCode
from app.services.teaching_runtime.model_step import ModelStepClient
from app.services.teaching_runtime.p3.common import (
    ConversationContext,
    ExecutionLost,
    RUNNABLE_TURN_STATUSES,
    RuntimeGraphState,
    RuntimeRunnerProtocol,
    TERMINAL_TURN_STATUSES,
    TurnCancelled,
    TurnDeadlineExceeded,
    canonical_hash,
    iso,
    problem,
    utcnow,
)
from app.services.teaching_runtime.p3.cleanup import CleanupMixin
from app.services.teaching_runtime.p3.execution import ExecutionMixin
from app.services.teaching_runtime.p3.lease import LeaseMixin
from app.services.teaching_runtime.p3.nodes import NodesMixin
from app.services.teaching_runtime.p3.session import SessionMixin
from app.services.teaching_runtime.p3.teaching import TeachingReadMixin


class TeachingRuntime(
    SessionMixin, TeachingReadMixin, CleanupMixin, LeaseMixin, ExecutionMixin, NodesMixin,
):
    runtime_version = "p3"

    def __init__(self, db: AsyncSession, *, model_step: ModelStepClient | None = None):
        self.db = db
        self.model_step = model_step or ModelStepClient()
        self.owner = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:8]}"
        # 当前进程正在执行的回合；只用于给事件写入加执行权检查。
        self._run_guard: tuple[str, int, str, str] | None = None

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


__all__ = [
    "ConversationContext",
    "ExecutionLost",
    "RUNNABLE_TURN_STATUSES",
    "RuntimeGraphState",
    "RuntimeRunnerProtocol",
    "TERMINAL_TURN_STATUSES",
    "TeachingRuntime",
    "TurnCancelled",
    "TurnDeadlineExceeded",
    "canonical_hash",
    "iso",
    "problem",
    "utcnow",
]

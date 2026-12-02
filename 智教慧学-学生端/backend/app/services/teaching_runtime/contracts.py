"""教学运行时 P1 合同：标识、动作、错误与状态枚举。

本模块只冻结跨框架字段，不实现调度、持久化或根循环；P2 选型后由唯一
生产运行时实现。字段含义见 docs/interfaces/教学Agent运行时合同-2026-11-19.md。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .policy import ActionPolicy

CONTRACT_VERSION = "teaching-runtime/1.0.0"
ACTION_PROTOCOL_VERSION = "action/1.0.0"


class TurnStatus(str, Enum):
    ACCEPTED = "accepted"
    RUNNING = "running"
    WAITING = "waiting"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExecutionStatus(str, Enum):
    RUNNING = "running"
    SUSPENDED = "suspended"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WaitKind(str, Enum):
    LEARNER_ANSWER = "learner_answer"
    CLARIFICATION = "clarification"
    APPROVAL = "approval"


class WaitStatus(str, Enum):
    OPEN = "open"
    CONSUMED = "consumed"
    EXPIRED = "expired"


class ArtifactStatus(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    SUBMITTED = "submitted"
    STALE = "stale"


class ToolScope(str, Enum):
    PUBLIC_CATALOG = "public_catalog"
    CURRENT_STUDENT_COURSE = "current_student_course"


class GuardPolicy(str, Enum):
    ALLOW = "allow"
    DENY_DURING_INDEPENDENT_CHECK = "deny_during_independent_check"
    ALLOW_DURING_INDEPENDENT_CHECK = "allow_during_independent_check"


class ErrorCategory(str, Enum):
    INPUT = "input"
    AUTH = "auth"
    PERMISSION = "permission"
    CONFLICT = "conflict"
    NOT_FOUND = "not_found"
    BUDGET = "budget"
    DEPENDENCY = "dependency"
    INTERNAL = "internal"


class ErrorCode(str, Enum):
    INPUT_INVALID = "INPUT_INVALID"
    SCHEMA_VERSION_UNSUPPORTED = "SCHEMA_VERSION_UNSUPPORTED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    FORBIDDEN_SCOPE = "FORBIDDEN_SCOPE"
    PERSONALIZATION_DISABLED = "PERSONALIZATION_DISABLED"
    INDEPENDENT_CHECK_PROTECTED = "INDEPENDENT_CHECK_PROTECTED"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT_REQUEST_REPLAY = "CONFLICT_REQUEST_REPLAY"
    CONFLICT_STALE_REVISION = "CONFLICT_STALE_REVISION"
    CURSOR_EXPIRED = "CURSOR_EXPIRED"
    WAIT_CONSUMED = "WAIT_CONSUMED"
    WAIT_EXPIRED = "WAIT_EXPIRED"
    WAIT_OPTION_INVALID = "WAIT_OPTION_INVALID"
    CAPABILITY_UNKNOWN = "CAPABILITY_UNKNOWN"
    CAPABILITY_CONTEXT_MISSING = "CAPABILITY_CONTEXT_MISSING"
    CAPABILITY_NOT_ALLOWED = "CAPABILITY_NOT_ALLOWED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    MODEL_OUTPUT_INVALID = "MODEL_OUTPUT_INVALID"
    TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
    SUBJECT_NOT_REGISTERED = "SUBJECT_NOT_REGISTERED"
    SUBJECT_TOOL_NOT_ALLOWED = "SUBJECT_TOOL_NOT_ALLOWED"
    TOOL_INPUT_INVALID = "TOOL_INPUT_INVALID"
    TOOL_OUTPUT_INVALID = "TOOL_OUTPUT_INVALID"
    TOOL_TIMEOUT = "TOOL_TIMEOUT"
    DOMAIN_RULE_VIOLATION = "DOMAIN_RULE_VIOLATION"
    WRITE_NOT_ENABLED = "WRITE_NOT_ENABLED"
    EFFECT_UNKNOWN = "EFFECT_UNKNOWN"
    CANCELLED = "CANCELLED"
    INTERNAL = "INTERNAL"


class ToolContext(BaseModel):
    """一次动作授权的完整上下文；不存数据库连接或 ORM 实体。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    student_id: int | None = Field(default=None, ge=1)
    course_id: int | None = Field(default=None, ge=1)
    # 由服务端课程配置注入；未知课程用空串，执行器会拒绝而不是默认放行。
    subject_id: str = Field(default="data_structures", max_length=64)
    section_uid: str | None = Field(default=None, min_length=1, max_length=160)
    node_uids: tuple[str, ...] = ()
    personalization_enabled: bool = True
    independent_check_active: bool = False
    turn_id: str | None = None
    execution_id: str | None = None
    trace_id: str | None = None
    revision: int = Field(default=0, ge=0)
    generation: int = Field(default=0, ge=0)
    schema_version: str = CONTRACT_VERSION


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_call_id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=40)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolError(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: ErrorCode
    category: ErrorCategory
    message: str = Field(min_length=1, max_length=500)
    scope: str = Field(default="request", max_length=40)
    retryable: bool = False
    model_correctable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_call_id: str
    name: str
    version: str
    ok: bool
    read_only: bool
    data: dict[str, Any] | None = None
    error: ToolError | None = None
    duration_ms: int = Field(default=0, ge=0)


@dataclass(frozen=True)
class ToolDefinition:
    """一个注册动作的声明；handler 通过统一适配器注入。"""

    name: str
    version: str
    description: str
    scope: ToolScope
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    read_only: bool = True
    requires_student: bool = False
    requires_course: bool = False
    requires_personalization: bool = False
    guard_policy: GuardPolicy = GuardPolicy.ALLOW
    timeout_seconds: float = 10.0
    output_exclude_none: bool = False
    policy: ActionPolicy | None = None


class ArtifactRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact_id: str
    type: str
    version: str
    status: ArtifactStatus
    source_refs: tuple[str, ...] = ()
    dependency_refs: tuple[str, ...] = ()


class WaitOption(BaseModel):
    """等待卡的显式选项；最后一项“以上都不合适”用保留 ID。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    recommended: bool = False


class WaitSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    wait_id: str
    kind: WaitKind
    status: WaitStatus = WaitStatus.OPEN
    prompt: str = ""
    binding: dict[str, Any] = Field(default_factory=dict)
    expires_at: str | None = None
    consumed_by_turn: str | None = None
    options: tuple[WaitOption, ...] = ()
    allow_free_text: bool = True
    free_text_label: str = "以上都不合适，自己说"


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol_version: str = CONTRACT_VERSION
    conversation_id: str
    turn_id: str
    execution_id: str | None = None
    seq: int = Field(ge=1)
    type: str
    created_at: str
    data: dict[str, Any] = Field(default_factory=dict)


class TurnSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation_id: str
    turn_id: str
    status: TurnStatus
    revision: int = Field(default=0, ge=0)
    generation: int = Field(default=0, ge=0)
    execution_id: str | None = None
    wait: WaitSpec | None = None
    artifacts: tuple[ArtifactRef, ...] = ()
    last_event_seq: int = Field(default=0, ge=0)
    error: ToolError | None = None

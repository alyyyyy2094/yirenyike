"""三个角色共用的上下文、资源边界和调用记录；不保存业务状态。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


Identifier = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^\S+$")]


Version = Annotated[int, Field(ge=0)]


Mode = Literal["learn", "practice", "independent_check"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Goal(Contract):
    text: Annotated[str, Field(min_length=1, max_length=2000)]
    scope: Identifier | None = None
    scope_confirmed: bool = False
    time_budget_minutes: Annotated[int, Field(ge=1, le=1440)] | None = None

    @model_validator(mode="after")
    def check_text(self) -> Goal:
        if not self.text.strip():
            raise ValueError("目标文本不能为空白")
        return self


class TaskReference(Contract):
    learning_run_id: Identifier | None = None
    task_version: Version
    goal_version: Annotated[int, Field(ge=1)]


class LearnerSnapshot(Contract):
    student_id: Identifier
    course_id: Identifier
    snapshot_version: Version
    evidence_version: Version
    history_available: bool
    personalization_enabled: bool
    seen_resource_ids: list[Identifier] = Field(default_factory=list, max_length=1000)
    assisted_resource_ids: list[Identifier] = Field(default_factory=list, max_length=1000)


class ResourceCandidate(Contract):
    candidate_id: Identifier
    resource_id: Identifier
    resource_version: Identifier
    course_id: Identifier
    scope: Identifier
    kind: Literal["material", "worked_example", "question"]
    visibility: Literal["shared", "private"]
    owner_id: Identifier | None = None
    reviewed: bool
    allowed_modes: list[Mode] = Field(min_length=1, max_length=3)
    novelty: Literal["unseen", "seen", "unknown"]
    tree_shape_id: Identifier | None = None
    estimated_minutes: Annotated[int, Field(ge=1, le=120)]

    @model_validator(mode="after")
    def check_visibility_and_modes(self) -> ResourceCandidate:
        if (self.visibility == "private") != (self.owner_id is not None):
            raise ValueError("私人资源必须给出所有者；共享资源不声明私人所有者")
        if len(set(self.allowed_modes)) != len(self.allowed_modes):
            raise ValueError("活动权限不得重复")
        if self.kind != "question" and any(mode != "learn" for mode in self.allowed_modes):
            raise ValueError("资料和例题仅用于学习，不能冒充独立验证题")
        return self


class CompletionPolicy(Contract):
    required_distinct_new_trees: Annotated[int, Field(ge=1, le=6)] = 2
    require_unassisted: Literal[True] = True


class CallBudget(Contract):
    model_requests: Annotated[int, Field(ge=0, le=4)] = 4
    tool_calls: Annotated[int, Field(ge=0, le=6)] = 6


@dataclass(frozen=True)
class TrustedContext:
    """来自登录态及当前服务端状态，不能从客户端 JSON 自行取得。"""

    student_id: str
    course_id: str
    command_request_id: str
    learning_run_id: str | None
    task_version: int
    goal_version: int
    snapshot_version: int
    evidence_version: int
    catalog_version: int
    trace_id: str
    completion_policy: CompletionPolicy = field(default_factory=CompletionPolicy)
    budget: CallBudget = field(default_factory=CallBudget)
    activity_id: str | None = None
    answer_permission: Literal["hints_only", "reference_allowed"] = "hints_only"


class ProposalBasis(Contract):
    student_id: Identifier
    course_id: Identifier
    command_request_id: Identifier
    learning_run_id: Identifier | None
    task_version: Version
    goal_version: Annotated[int, Field(ge=1)]
    snapshot_version: Version
    evidence_version: Version
    catalog_version: Version


RoleName = Literal["planning", "diagnosis", "tutoring"]


class ContextInput(Protocol):
    command_request_id: str
    task: TaskReference
    learner_snapshot: LearnerSnapshot
    catalog_version: int


class RoleRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def basis_from_input(request: ContextInput) -> ProposalBasis:
    snapshot = request.learner_snapshot
    return ProposalBasis(
        student_id=snapshot.student_id, course_id=snapshot.course_id,
        command_request_id=request.command_request_id, learning_run_id=request.task.learning_run_id,
        task_version=request.task.task_version, goal_version=request.task.goal_version,
        snapshot_version=snapshot.snapshot_version, evidence_version=snapshot.evidence_version,
        catalog_version=request.catalog_version,
    )


def validate_basis(basis: ProposalBasis, context: TrustedContext) -> None:
    if basis.student_id != context.student_id or basis.course_id != context.course_id:
        raise RoleRejected("SCOPE_DENIED", "学习上下文不属于当前账号或课程")
    if basis.command_request_id != context.command_request_id:
        raise RoleRejected("COMMAND_MISMATCH", "命令身份与当前可信委托不一致")
    if basis.learning_run_id != context.learning_run_id:
        raise RoleRejected("TASK_MISMATCH", "任务身份与当前可信委托不一致")
    for name in ("task_version", "goal_version", "snapshot_version", "evidence_version", "catalog_version"):
        if getattr(basis, name) != getattr(context, name):
            raise RoleRejected("STALE_CONTEXT", "上下文版本已变化，需要重新读取")


def validate_resource_scope(candidates: list[ResourceCandidate], context: TrustedContext) -> None:
    for candidate in candidates:
        if candidate.course_id != context.course_id:
            raise RoleRejected("RESOURCE_DENIED", "候选包含其他课程资源")
        if candidate.visibility == "private" and candidate.owner_id != context.student_id:
            raise RoleRejected("RESOURCE_DENIED", "候选包含无权访问的私人资源")


class CallUsage(Contract):
    model_requests: Annotated[int, Field(ge=0)] = 0
    tool_calls: Annotated[int, Field(ge=0)] = 0


class CallRecord(Contract):
    """一次角色输出的可序列化记录；当前仅生成记录，不落库。"""

    role: RoleName
    decision_id: Identifier
    trace_id: Identifier
    based_on: ProposalBasis
    engine: Literal["local_fixture_rules", "contract_example"]
    outcome: Identifier
    usage: CallUsage


class RecordedDecision(Protocol):
    decision_id: str
    trace_id: str
    based_on: ProposalBasis
    engine: str
    usage: CallUsage


def make_call_record(role: RoleName, decision: RecordedDecision, outcome: str, context: TrustedContext) -> CallRecord:
    validate_basis(decision.based_on, context)
    if decision.trace_id != context.trace_id:
        raise RoleRejected("TRACE_MISMATCH", "调用记录的追踪身份不一致")
    if decision.decision_id == context.learning_run_id:
        raise RoleRejected("DECISION_ID_CONFLICT", "决策身份不能复用任务身份")
    usage = CallUsage.model_validate(decision.usage.model_dump())
    if usage.model_requests > context.budget.model_requests or usage.tool_calls > context.budget.tool_calls:
        raise RoleRejected("BUDGET_EXCEEDED", "调用记录超过本次可信委托的预算")
    if usage.model_requests or usage.tool_calls:
        raise RoleRejected("FIXTURE_USAGE_INVALID", "本地替身和契约样例不能声明真实模型或业务工具调用")
    return CallRecord(
        role=role, decision_id=decision.decision_id, trace_id=decision.trace_id,
        based_on=decision.based_on, engine=decision.engine, outcome=outcome, usage=usage,
    )

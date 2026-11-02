"""B 线规划契约；可信上下文只能由后端适配器或本地夹具构造。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identifier = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^\S+$")]
Version = Annotated[int, Field(ge=0)]
Mode = Literal["learn", "practice", "independent_check"]
SCHEMA_VERSION = "learning-planning.v0.1"
INORDER_SCOPE = "binary_tree.inorder"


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


class PlanningInput(Contract):
    schema_version: Literal["learning-planning.v0.1"] = SCHEMA_VERSION
    command_request_id: Identifier
    goal: Goal
    task: TaskReference
    learner_snapshot: LearnerSnapshot
    catalog_version: Version
    candidates: list[ResourceCandidate] = Field(max_length=100)

    @model_validator(mode="after")
    def check_candidate_ids(self) -> PlanningInput:
        ids = [candidate.candidate_id for candidate in self.candidates]
        if len(set(ids)) != len(ids):
            raise ValueError("候选引用必须唯一")
        resources = [candidate.resource_id for candidate in self.candidates]
        if len(set(resources)) != len(resources):
            raise ValueError("同一资源应合并活动权限，不得用多个候选别名重复提供")
        return self


class CompletionPolicy(Contract):
    required_distinct_new_trees: Annotated[int, Field(ge=1, le=6)] = 2
    require_unassisted: Literal[True] = True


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


class ActivitySuggestion(Contract):
    """仅是活动草案，suggestion_id 不是后端 activity_id。"""

    suggestion_id: Identifier
    candidate_id: Identifier
    resource_version: Identifier
    mode: Mode


class PlanDraft(Contract):
    status: Literal["proposed", "needs_clarification", "needs_resources"]
    goal_summary: Annotated[str, Field(min_length=1, max_length=2000)]
    scope: Identifier | None
    activities: list[ActivitySuggestion] = Field(default_factory=list, max_length=30)
    reasons: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(
        default_factory=list, max_length=10
    )

    @model_validator(mode="after")
    def check_status(self) -> PlanDraft:
        if self.status == "proposed" and (not self.activities or self.reasons):
            raise ValueError("有效建议必须有活动且无未解决缺口")
        if self.status != "proposed" and (self.activities or not self.reasons):
            raise ValueError("待澄清或缺资源时不返回可执行活动，且必须说明原因")
        return self


class Usage(Contract):
    model_requests: Literal[0] = 0
    tool_calls: Literal[0] = 0


class PlanningProposal(PlanDraft):
    schema_version: Literal["learning-planning.v0.1"] = SCHEMA_VERSION
    engine: Literal["local_fixture_rules"] = "local_fixture_rules"
    decision_id: Identifier
    trace_id: Identifier
    based_on: ProposalBasis
    completion_policy: CompletionPolicy
    usage: Usage = Field(default_factory=Usage)
    notices: list[str] = Field(default_factory=list, max_length=10)

"""规划 v0.1 契约；共用类型仍在此重导出以兼容第一轮调用。"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from .shared import (
    CallUsage, CompletionPolicy, Contract, Goal, Identifier, LearnerSnapshot, Mode,
    ProposalBasis, ResourceCandidate, TaskReference, TrustedContext, Version,
)


SCHEMA_VERSION = "learning-planning.v0.1"


INORDER_SCOPE = "binary_tree.inorder"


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


class Usage(CallUsage):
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

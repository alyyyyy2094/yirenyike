"""辅导角色边界和接口预留；当前没有生成提示或讲解的实现。"""
from __future__ import annotations

from typing import Annotated, Literal, Protocol

from pydantic import Field

from ..shared import (
    CallUsage, Contract, Goal, Identifier, LearnerSnapshot, ProposalBasis, ResourceCandidate,
    RoleRejected, TaskReference, TrustedContext, Version, basis_from_input,
    make_call_record, validate_basis, validate_resource_scope,
)


class TutoringInput(Contract):
    schema_version: Literal["learning-tutoring.v0.1"] = "learning-tutoring.v0.1"
    command_request_id: Identifier
    goal: Goal
    task: TaskReference
    learner_snapshot: LearnerSnapshot
    catalog_version: Version
    activity_id: Identifier
    candidate_id: Identifier
    candidates: list[ResourceCandidate] = Field(min_length=1, max_length=30)
    request_kind: Literal["hint", "explanation"]
    student_question: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]


class TutoringResult(Contract):
    schema_version: Literal["learning-tutoring.v0.1"] = "learning-tutoring.v0.1"
    engine: Literal["contract_example"] = "contract_example"
    decision_id: Identifier
    trace_id: Identifier
    based_on: ProposalBasis
    usage: CallUsage = Field(default_factory=CallUsage)
    activity_id: Identifier
    candidate_id: Identifier
    help_mode: Literal["hint", "explanation"]
    text: Annotated[str, Field(min_length=1, max_length=4000, pattern=r"\S")]
    reference_answer_included: bool = False
    citation_candidate_ids: list[Identifier] = Field(default_factory=list, max_length=10)


def validate_tutoring_input(request: TutoringInput, context: TrustedContext) -> None:
    validate_basis(basis_from_input(request), context)
    validate_resource_scope(request.candidates, context)
    if context.activity_id is None or request.activity_id != context.activity_id:
        raise RoleRejected("ACTIVITY_MISMATCH", "辅导必须关联当前可信活动")
    catalog = {item.candidate_id: item for item in request.candidates}
    if len(catalog) != len(request.candidates):
        raise RoleRejected("DUPLICATE_CANDIDATE", "辅导候选身份不得重复")
    candidate = catalog.get(request.candidate_id)
    if candidate is None or not candidate.reviewed or candidate.scope != request.goal.scope:
        raise RoleRejected("ACTIVITY_DENIED", "当前辅导资源不可用或不在约定范围")
    if request.request_kind == "explanation" and context.answer_permission != "reference_allowed":
        raise RoleRejected("ANSWER_ACCESS_DENIED", "后端尚未允许参考答案或讲解模式")


def validate_tutoring_result(request: TutoringInput, context: TrustedContext, result: TutoringResult) -> None:
    validate_tutoring_input(request, context)
    if result.based_on != basis_from_input(request) or result.activity_id != request.activity_id or result.candidate_id != request.candidate_id:
        raise RoleRejected("TUTORING_TARGET_MISMATCH", "辅导不能切换任务、活动或资源")
    if result.help_mode != request.request_kind:
        raise RoleRejected("HELP_MODE_MISMATCH", "辅导不能自行从提示升级为讲解")
    if result.reference_answer_included and (result.help_mode != "explanation" or context.answer_permission != "reference_allowed"):
        raise RoleRejected("ANSWER_ACCESS_DENIED", "提示模式不得声明包含参考答案")
    catalog = {item.candidate_id: item for item in request.candidates}
    for citation in result.citation_candidate_ids:
        item = catalog.get(citation)
        if item is None or not item.reviewed or item.scope != request.goal.scope or (citation != request.candidate_id and "learn" not in item.allowed_modes):
            raise RoleRejected("CITATION_DENIED", "辅导不得编造或引用未授权资料")
    make_call_record("tutoring", result, "assistance", context)


class TutoringAgent(Protocol):
    """后续复用原提示/讲解能力；返回当前活动，不提交答案或推进目标。"""

    def assist(self, request: TutoringInput, context: TrustedContext) -> TutoringResult: ...

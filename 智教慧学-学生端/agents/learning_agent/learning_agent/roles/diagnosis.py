"""诊断角色的契约和纯校验；当前没有诊断推理或自动调度实现。"""
from __future__ import annotations

from typing import Annotated, Literal, Protocol

from pydantic import Field, model_validator

from ..shared import (
    CallUsage, Contract, Goal, Identifier, LearnerSnapshot, ProposalBasis,
    RoleRejected, TaskReference, TrustedContext, Version, basis_from_input,
    make_call_record, validate_basis,
)


class AttemptEvidence(Contract):
    evidence_id: Identifier
    attempt_id: Identifier
    resource_id: Identifier
    resource_version: Identifier
    student_id: Identifier
    course_id: Identifier
    capability_id: Identifier
    sequence: Annotated[int, Field(ge=0)]
    outcome: Literal["pass", "fail", "ungraded"]
    validity: Literal["valid", "question_issue", "grading_issue", "writeback_issue", "pending_receipt"]
    help_used: bool


class DiagnosisInput(Contract):
    schema_version: Literal["learning-diagnosis.v0.1"] = "learning-diagnosis.v0.1"
    command_request_id: Identifier
    goal: Goal
    task: TaskReference
    learner_snapshot: LearnerSnapshot
    catalog_version: Version
    focus_capability_id: Identifier
    allowed_capability_ids: list[Identifier] = Field(min_length=1, max_length=30)
    trigger: Literal["automatic_stuck", "student_request"]
    standard_help_unresolved: bool
    already_diagnosed_for_evidence: bool = False
    evidence: list[AttemptEvidence] = Field(max_length=50)

    @model_validator(mode="after")
    def check_evidence_identity(self) -> DiagnosisInput:
        for name in ("evidence_id", "attempt_id", "sequence"):
            values = [getattr(item, name) for item in self.evidence]
            if len(set(values)) != len(values):
                raise ValueError("证据、当次尝试和顺序身份必须分别唯一")
        if len(set(self.allowed_capability_ids)) != len(self.allowed_capability_ids):
            raise ValueError("允许核验的能力不能重复")
        return self


class TriggerAssessment(Contract):
    eligible: bool
    reason_code: Literal[
        "eligible_automatic", "eligible_requested", "business_issue", "already_diagnosed",
        "not_enough_failures", "help_not_exhausted",
    ]
    evidence_ids: list[Identifier] = Field(default_factory=list)


def assess_trigger(request: DiagnosisInput, context: TrustedContext) -> TriggerAssessment:
    """只验证触发条件，不调用 Agent、不改变任务或去重状态。"""
    validate_basis(basis_from_input(request), context)
    allowed = set(request.allowed_capability_ids)
    if request.focus_capability_id not in allowed:
        raise RoleRejected("CAPABILITY_DENIED", "诊断焦点不在可信能力范围内")
    for item in request.evidence:
        if item.student_id != context.student_id or item.course_id != context.course_id:
            raise RoleRejected("EVIDENCE_SCOPE_DENIED", "诊断证据不属于当前账号或课程")
        if item.capability_id not in allowed:
            raise RoleRejected("CAPABILITY_DENIED", "诊断证据超出允许核验的能力范围")
    evidence = sorted(
        (item for item in request.evidence if item.capability_id == request.focus_capability_id),
        key=lambda item: item.sequence,
    )
    issues = [item.evidence_id for item in evidence if item.validity != "valid"]
    if issues:
        return TriggerAssessment(eligible=False, reason_code="business_issue", evidence_ids=issues)
    if request.trigger == "student_request":
        return TriggerAssessment(eligible=True, reason_code="eligible_requested", evidence_ids=[item.evidence_id for item in evidence])
    if request.already_diagnosed_for_evidence:
        return TriggerAssessment(eligible=False, reason_code="already_diagnosed")
    if not request.standard_help_unresolved:
        return TriggerAssessment(eligible=False, reason_code="help_not_exhausted")
    latest = evidence[-2:]
    if len(latest) != 2 or any(item.outcome != "fail" for item in latest) or latest[0].resource_id == latest[1].resource_id:
        return TriggerAssessment(eligible=False, reason_code="not_enough_failures")
    return TriggerAssessment(eligible=True, reason_code="eligible_automatic", evidence_ids=[item.evidence_id for item in latest])


class DifficultyHypothesis(Contract):
    hypothesis_id: Identifier
    capability_id: Identifier
    assessment: Literal["tentative"] = "tentative"
    statement: Annotated[str, Field(min_length=1, max_length=600, pattern=r"\S")]
    supporting_evidence_ids: list[Identifier] = Field(min_length=1, max_length=20)
    uncertainty: Annotated[str, Field(min_length=1, max_length=600, pattern=r"\S")]


class VerificationNeed(Contract):
    capability_id: Identifier
    reason: Annotated[str, Field(min_length=1, max_length=600, pattern=r"\S")]
    related_hypothesis_ids: list[Identifier] = Field(default_factory=list, max_length=5)


class DiagnosisResult(Contract):
    schema_version: Literal["learning-diagnosis.v0.1"] = "learning-diagnosis.v0.1"
    engine: Literal["contract_example"] = "contract_example"
    decision_id: Identifier
    trace_id: Identifier
    based_on: ProposalBasis
    usage: CallUsage = Field(default_factory=CallUsage)
    status: Literal["hypotheses", "insufficient_evidence", "deferred_business_issue", "not_triggered"]
    summary: Annotated[str, Field(min_length=1, max_length=600, pattern=r"\S")]
    hypotheses: list[DifficultyHypothesis] = Field(default_factory=list, max_length=5)
    verification_needs: list[VerificationNeed] = Field(default_factory=list, max_length=5)
    planning_review_requested: bool = False

    @model_validator(mode="after")
    def check_result_kind(self) -> DiagnosisResult:
        if (self.status == "hypotheses") != bool(self.hypotheses):
            raise ValueError("只有假设结果可包含困难假设，且必须给出假设")
        ids = [item.hypothesis_id for item in self.hypotheses]
        if len(set(ids)) != len(ids):
            raise ValueError("假设身份必须唯一")
        if self.status in ("not_triggered", "deferred_business_issue") and (self.verification_needs or self.planning_review_requested):
            raise ValueError("未触发或业务故障时不能给出学习补救或请求重新规划")
        if self.planning_review_requested and not self.verification_needs:
            raise ValueError("请求规划评估时必须明确待核验能力及原因")
        return self


def validate_diagnosis_result(request: DiagnosisInput, context: TrustedContext, result: DiagnosisResult) -> None:
    gate = assess_trigger(request, context)
    if result.based_on != basis_from_input(request):
        raise RoleRejected("STALE_PROPOSAL", "诊断依据与当前输入不一致")
    make_call_record("diagnosis", result, result.status, context)
    if not gate.eligible:
        expected = "deferred_business_issue" if gate.reason_code == "business_issue" else "not_triggered"
        if result.status != expected:
            raise RoleRejected("DIAGNOSIS_NOT_ELIGIBLE", "触发条件不满足，不能给出困难假设")
    elif result.status not in ("hypotheses", "insufficient_evidence"):
        raise RoleRejected("DIAGNOSIS_STATUS_INVALID", "已满足触发条件，应如实表达假设或证据不足")
    allowed = set(request.allowed_capability_ids)
    evidence = {item.evidence_id: item for item in request.evidence}
    hypothesis_ids = {item.hypothesis_id for item in result.hypotheses}
    for hypothesis in result.hypotheses:
        if hypothesis.capability_id not in allowed:
            raise RoleRejected("CAPABILITY_DENIED", "困难假设不得编造能力引用")
        for evidence_id in hypothesis.supporting_evidence_ids:
            item = evidence.get(evidence_id)
            if item is None:
                raise RoleRejected("UNKNOWN_EVIDENCE", "困难假设引用了未知证据")
            if item.validity != "valid" or item.outcome != "fail":
                raise RoleRejected("INVALID_SUPPORT", "故障、未判分或通过的记录不能作为失败依据")
    for need in result.verification_needs:
        if need.capability_id not in allowed:
            raise RoleRejected("CAPABILITY_DENIED", "待核验能力不得超出允许范围")
        if not set(need.related_hypothesis_ids).issubset(hypothesis_ids):
            raise RoleRejected("UNKNOWN_HYPOTHESIS", "核验需要引用了未知假设")


class DiagnosisAgent(Protocol):
    """后续实现的诊断接口；当前只有契约，不能当成可调用推理器。"""

    def diagnose(self, request: DiagnosisInput, context: TrustedContext) -> DiagnosisResult: ...

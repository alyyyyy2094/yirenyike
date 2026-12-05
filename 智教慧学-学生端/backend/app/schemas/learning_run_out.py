"""学习任务的稳定只读响应模型；只描述已公开字段，不参与评分或写权限。

`/runs` 同时承载完整读取和轻量分页投影，因此除两种投影都有的字段外，其余字段
均为可选；`/attempts/{id}/result` 的嵌套任务复用同一模型。动态教学载荷（来源、
完成策略、诊断回执）保留为受控字典，避免把仍在演进的规则冻结成错误契约。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal[
    "planning", "awaiting_confirmation", "active", "paused", "completed", "ended", "blocked",
]
ActivityMode = Literal["learn", "practice", "independent_check"]
ActivityStatus = Literal["pending", "in_progress", "completed", "replaced"]
ReceiptStatus = Literal["open", "graded", "synced", "replaced"]


class LearningRunReceipt(BaseModel):
    """一次作答回执；与活动列表、作答结果端点共用。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    activity_id: str
    status: ReceiptStatus
    answer_saved: bool
    correct: bool | None
    assisted: bool
    effects: dict[str, Literal["success", "pending"]]


class LearningRunSource(BaseModel):
    """任务来源公开状态；不同来源共享身份与状态，特有字段按需出现。"""

    model_config = ConfigDict(extra="allow")

    kind: Literal["stuck_point", "skill_tree", "review_item", "operation_record"]
    version: str
    course_id: int
    kg_id: int
    node_uid: str
    node_name: str
    scope: str
    state: Literal["available", "changed", "resolved", "unavailable"]
    message: str
    can_resolve: bool
    id: int | None = None
    graph_id: int | None = None
    target_uid: str | None = None
    target_name: str | None = None
    target_id: str | None = None
    node_id: str | None = None
    path_version: str | None = None
    target_type: str | None = None
    question_id: int | None = None


class LearningRunActivity(BaseModel):
    """任务活动投影；不包含答案、题面和完整资源。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    position: int
    mode: ActivityMode
    status: ActivityStatus
    title: str
    resource_version: str
    answer_format: Literal["fields", "tree_order"] | None = None
    verification_form: str | None = None
    verification_slot: int | None = None
    quick_verification_form: Literal["partition", "bounds"] | None = None
    diagnostic_check: Literal["bfs", "tree"] | None = None
    checkpoint_method: str | None = None
    attempt: LearningRunReceipt | None = None


class LearningRunProposalActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str
    title: str


class LearningRunProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: str
    goal_summary: str
    activities: list[LearningRunProposalActivity] = Field(default_factory=list)


class LearningRunExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis: list[str] = Field(default_factory=list)
    cited_evidence: list[str] = Field(default_factory=list)
    arrangement: str
    completion: str
    basis_status: str


class LearningRunOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    last_difficulty: dict[str, Any] | None = None
    verified_action: str | None = None
    unverified: str
    next_action: str
    passed: int
    required: int


class LearningRunCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    form: str
    label: str
    slot: int | None = None
    passed: bool
    first_pass: bool | None = None


class LearningRunRetest(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: Literal["scheduled", "due", "passed", "needs_practice"]
    due_at: str | None = None
    checked_at: str | None = None
    focus: str | None = None
    preferred_label: str | None = None


class LearningRunVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checks: list[LearningRunCheck] = Field(default_factory=list)
    retest: LearningRunRetest | None = None
    fallback_reason: str | None = None


class LearningRunCompletionPolicy(BaseModel):
    """完成策略由专题或已冻结上下文提供，保留扩展字段。"""

    model_config = ConfigDict(extra="allow")

    revision: str | None = None
    prefix_modes: list[str] | None = None
    required_distinct_new_variants: int | None = None
    required_distinct_new_trees: int | None = None
    variant_label: str | None = None
    require_unassisted: bool | None = None
    completion_mode: Literal["learned", "verified"] | None = None
    verification_available: bool | None = None
    completion_description: str | None = None
    capability_id: str | None = None


class LearningRunBudget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unlimited: bool
    limit: int | None = None
    reserved: int
    remaining: int | None = None
    roles: dict[str, int | None] = Field(default_factory=dict)
    role_limits: dict[str, int | None] = Field(default_factory=dict)


class LearningRunTutoringBudget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unlimited: bool
    limit: int | None = None
    activity_limit: int | None = None
    reserved: int
    completed: int
    failed: int
    pending: int
    known_model_requests: int
    unknown_reservations: int
    remaining: int | None = None
    remaining_by_activity: dict[str, int | None] = Field(default_factory=dict)


class LearningRunDiagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    attempt_id: str
    status: str
    result: dict[str, Any] | None = None
    error_code: str | None = None
    created_at: str
    finished_at: str | None = None


class LearningRunTutoring(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    activity_id: str
    attempt_id: str | None = None
    target_kind: str
    request_kind: str
    student_question: str
    reply_to_id: str | None = None
    model_reserved: bool
    error_code: str | None = None
    status: str
    result: dict[str, Any] | None = None
    created_at: str
    finished_at: str | None = None


class LearningRunDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    status: str
    evidence_ids: list[str] = Field(default_factory=list)
    diagnosis_id: str | None = None
    proposal: dict[str, Any] | None = None
    return_activity_id: str | None = None
    error_code: str | None = None


class LearningRunRead(BaseModel):
    """`GET /learning/runs` 列表项与 `GET /learning/runs/{id}` 的统一响应。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    course_id: int
    goal: str
    scope: str
    minutes: int
    version: int
    status: RunStatus
    phase: str
    gaps: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str
    planning_requests: int
    completion_policy: LearningRunCompletionPolicy = Field(default_factory=LearningRunCompletionPolicy)
    current_activity_id: str | None = None
    independent_passed: int = 0
    source: LearningRunSource | None = None
    confirmed_goal: dict[str, Any] | None = None
    section_uid: str | None = None
    planning_mode: Literal["agent", "rules"] | None = None
    agent_budget: LearningRunBudget | None = None
    can_resume_verification: bool | None = None
    proposal: LearningRunProposal | None = None
    learning_outcome: LearningRunOutcome | None = None
    verification_checks: LearningRunVerification | None = None
    quick_partition_checks: LearningRunVerification | None = None
    explanation: LearningRunExplanation | None = None
    activities: list[LearningRunActivity] = Field(default_factory=list)
    diagnoses: list[LearningRunDiagnosis] = Field(default_factory=list)
    tutorings: list[LearningRunTutoring] = Field(default_factory=list)
    decisions: list[LearningRunDecision] = Field(default_factory=list)
    tutoring_budget: LearningRunTutoringBudget | None = None
    next_activity_mode: ActivityMode | None = None


class LearningAttemptDiagnosis(BaseModel):
    """提交后的确定性规则诊断；完整题面和答案不随读端点返回。"""

    model_config = ConfigDict(extra="forbid")

    kind: str
    focus: Literal["correct", "wrong", "assisted"]
    study_point: dict[str, Any] | None = None
    student_answer: str | None = None
    correct_answer: str | None = None
    student_answer_text: str | None = None
    correct_answer_text: str | None = None
    question: str | None = None
    diagram: dict[str, Any] | None = None
    path_feedback: list[dict[str, Any]] = Field(default_factory=list)
    checkpoint_deviation: dict[str, Any] | None = None
    verification_review: dict[str, Any] | None = None
    quick_verification_review: dict[str, Any] | None = None
    reading_review: dict[str, Any] | None = None
    assisted: bool
    method: str
    explanation: str
    source: dict[str, Any] = Field(default_factory=dict)
    next_action: Literal["continue", "review_rule"]


class LearningAttemptResult(BaseModel):
    """`GET /learning/attempts/{id}/result` 的只读回执。"""

    model_config = ConfigDict(extra="forbid")

    run: LearningRunRead
    receipt: LearningRunReceipt
    explanation: str | None = None
    diagnosis: LearningAttemptDiagnosis | None = None
    can_retry_practice: bool | None = None

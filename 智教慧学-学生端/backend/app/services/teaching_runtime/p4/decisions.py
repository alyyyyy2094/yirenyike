"""P4 协调者决策与专家委托合同。

模型只返回结构化决策；证据、权限、预算和副作用由 backend 校验。
字段版本独立于 P3 事件合同，便于后续兼容。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DECISION_VERSION = "teaching-step/1.0.0"

DecisionKind = Literal["tool", "expert", "wait", "respond", "propose", "finish", "refuse"]
ExpertRole = Literal["planning", "diagnosis", "tutoring"]
StrategyIntent = Literal[
    "clarify", "explain", "predict", "contrast", "recalculate",
    "prerequisite", "practice", "reflect", "verify", "finish",
]
HypothesisStatus = Literal["proposed", "testing", "supported", "refuted", "stale"]
AnswerBasisMode = Literal[
    "graph_verified",
    "unregistered_relation_general_knowledge",
    "no_basis",
]


class AnswerBasis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: AnswerBasisMode
    note: str = Field(default="", max_length=240)


class HypothesisUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hypothesis_id: str = Field(min_length=1, max_length=64)
    claim: str | None = Field(default=None, max_length=300)
    status: HypothesisStatus
    evidence_refs: list[str] = Field(default_factory=list, max_length=12)
    note: str = Field(default="", max_length=240)


class ConditionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    constraint_id: str | None = Field(default=None, max_length=64)
    old_value: str | None = Field(default=None, max_length=240)
    new_value: str = Field(min_length=1, max_length=240)
    source_quote: str = Field(min_length=1, max_length=400)
    scope: str = Field(default="", max_length=160)


class ToolAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ExpertSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: ExpertRole
    purpose: str = Field(min_length=1, max_length=80)
    input_refs: list[str] = Field(default_factory=list, max_length=12)
    question: str = Field(default="", max_length=1000)


class WaitOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    recommended: bool = False


class WaitDirective(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["learner_answer", "clarification", "approval"] = "clarification"
    prompt: str = Field(min_length=1, max_length=500)
    expected_fields: list[str] = Field(default_factory=list, max_length=8)
    binding: dict[str, Any] = Field(default_factory=dict)
    options: list[WaitOption] = Field(default_factory=list, max_length=4)
    allow_free_text: bool = True
    free_text_label: str = Field(default="以上都不合适，自己说", max_length=80)


class ArtifactDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1, max_length=80)
    data: dict[str, Any] = Field(default_factory=dict)
    source_refs: list[str] = Field(default_factory=list, max_length=16)
    dependency_refs: list[str] = Field(default_factory=list, max_length=16)


class TeachingDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[DECISION_VERSION] = DECISION_VERSION
    kind: DecisionKind
    strategy: StrategyIntent
    rationale: str = Field(default="", max_length=300)
    evidence_refs: list[str] = Field(default_factory=list, max_length=8)
    hypothesis_updates: list[HypothesisUpdate] = Field(default_factory=list, max_length=3)
    condition_update: ConditionUpdate | None = None
    action: ToolAction | None = None
    expert: ExpertSelection | None = None
    wait: WaitDirective | None = None
    reply: str = Field(default="", max_length=3000)
    artifact: ArtifactDraft | None = None
    expected_observation: str = Field(default="", max_length=300)
    answer_basis: AnswerBasis | None = None

    @field_validator("wait", mode="before")
    @classmethod
    def normalize_wait_kind(cls, value):
        if isinstance(value, dict) and value.get("kind") == "clarify":
            return {**value, "kind": "clarification"}
        return value

    @model_validator(mode="after")
    def required_fields(self):
        if self.kind == "tool" and self.action is None:
            raise ValueError("tool 决策缺少 action")
        if self.kind == "expert" and self.expert is None:
            raise ValueError("expert 决策缺少 expert")
        if self.kind == "wait" and self.wait is None:
            raise ValueError("wait 决策缺少 wait")
        if self.kind in ("respond", "refuse") and not self.reply.strip():
            raise ValueError(f"{self.kind} 决策缺少回复文本")
        if self.kind == "propose" and self.artifact is None:
            raise ValueError("propose 决策缺少 artifact")
        if self.kind == "finish" and not (self.reply.strip() or self.artifact):
            raise ValueError("finish 决策缺少收尾文本")
        return self


class ExpertUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_requests: int = Field(default=0, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)


class ExpertResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expert_call_id: str = Field(min_length=1, max_length=64)
    role: ExpertRole
    purpose: str = Field(min_length=1, max_length=80)
    status: Literal["completed", "failed", "unavailable"] = "completed"
    proposal: dict[str, Any] = Field(default_factory=dict)
    citations: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    usage: ExpertUsage = Field(default_factory=ExpertUsage)
    latency_ms: int = Field(default=0, ge=0)
    error_code: str | None = Field(default=None, max_length=80)
    error_message: str = Field(default="", max_length=500)

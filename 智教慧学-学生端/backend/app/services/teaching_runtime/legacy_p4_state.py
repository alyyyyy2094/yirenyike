"""历史 P4 教学状态的只读模型。

P4/P5 执行栈退场后，旧的 `learning_workspace_contexts.teaching_state` 与
`learning_conversations.teaching_state` 仍可能保存 P4 形态的教学状态。为了让
旧回合的 turn 详情与教学状态接口继续可读，这里只保留**读取**所需的模型与函数：

- `TeachingState` 及其子模型（用于 `model_validate` 旧快照）；
- `TeachingBudget`；
- `load_state` / `public_state` / `dump_state` / `empty_state`。

执行期才用的 `model_state`、`add_evidence`、`upsert_hypothesis`、`set_strategy`、
`set_capability`、`mark_stale`、`apply_condition_update`、`add_artifact` 已随
执行栈删除。新回合一律由 P3 只读骨架产生，不再写这份状态。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

TEACHING_STATE_VERSION = "teaching-state/1.0.0"

HypothesisStatus = Literal["proposed", "testing", "supported", "refuted", "stale"]
StrategyIntent = Literal[
    "clarify", "explain", "predict", "contrast", "recalculate",
    "prerequisite", "practice", "reflect", "verify", "finish",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:20]}"


class TeachingGoal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(default="", max_length=400)
    scope: str = Field(default="", max_length=160)
    node_uid: str | None = Field(default=None, max_length=160)
    version: int = Field(default=0, ge=0)
    status: Literal["none", "draft", "confirmed"] = "none"
    confirmed_at: str | None = None
    source_turn_id: str | None = None


class TeachingConstraint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=240)
    source: Literal["student", "goal", "system"] = "student"
    active: bool = True
    created_turn_id: str | None = None


class TeachingEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    kind: str = Field(min_length=1, max_length=40)
    ref: str = Field(min_length=1, max_length=240)
    summary: str = Field(default="", max_length=600)
    captured_at: str = Field(default_factory=now_iso)
    version: str = Field(default="1", max_length=80)
    visible_to_model: bool = True
    run_id: str | None = Field(default=None, max_length=64)
    section_uid: str | None = Field(default=None, max_length=160)
    data: dict[str, Any] = Field(default_factory=dict)


class TeachingHypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    claim: str = Field(min_length=1, max_length=300)
    status: HypothesisStatus = "proposed"
    supporting_evidence_ids: list[str] = Field(default_factory=list, max_length=12)
    contradicting_evidence_ids: list[str] = Field(default_factory=list, max_length=12)
    scope: str = Field(default="", max_length=160)
    confidence: Literal["low", "medium", "high"] = "low"
    last_tested_turn_id: str | None = None
    dependency_refs: list[str] = Field(default_factory=list, max_length=12)


class TeachingStrategy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default="", max_length=64)
    intent: StrategyIntent = "clarify"
    rationale: str = Field(default="", max_length=300)
    expected_observation: str = Field(default="", max_length=300)
    started_turn_id: str | None = None
    status: Literal["active", "done", "stale"] = "active"


class TeachingStrategyAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: StrategyIntent = "clarify"
    scaffold_level: int = Field(default=0, ge=0, le=5)
    hint_rung: int = Field(default=0, ge=0, le=5)
    outcome: str = Field(default="", max_length=40)
    evidence_ref: str = Field(default="", max_length=160)
    started_turn_id: str | None = None
    action: str = Field(default="", max_length=40)


class TeachingBudget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_calls: int = Field(default=0, ge=0)
    expert_calls: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    tokens: int = Field(default=0, ge=0)
    wall_ms: int = Field(default=0, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)


class TeachingArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_id: str = Field(min_length=1, max_length=64)
    type: str = Field(min_length=1, max_length=80)
    version: str = Field(default="1.0.0", max_length=40)
    status: Literal["draft", "validated", "submitted", "stale"] = "draft"
    source_refs: list[str] = Field(default_factory=list, max_length=16)
    dependency_refs: list[str] = Field(default_factory=list, max_length=16)
    data: dict[str, Any] = Field(default_factory=dict)


class TeachingPending(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wait_id: str = Field(default="", max_length=64)
    kind: Literal["learner_answer", "clarification", "approval"] = "clarification"
    prompt: str = Field(default="", max_length=500)
    binding: dict[str, Any] = Field(default_factory=dict)


class TeachingState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[TEACHING_STATE_VERSION] = TEACHING_STATE_VERSION
    version: int = Field(default=0, ge=0)
    capability: str = Field(default="tutor", max_length=32)
    capability_state: dict[str, Any] = Field(default_factory=dict)
    example_arguments: dict[str, Any] = Field(default_factory=dict)
    topic: dict[str, str] = Field(default_factory=dict)
    run_id: str | None = Field(default=None, max_length=64)
    section_uid: str | None = Field(default=None, max_length=160)
    goal: TeachingGoal = Field(default_factory=TeachingGoal)
    focus_attempt_id: str | None = Field(default=None, max_length=64)
    constraints: list[TeachingConstraint] = Field(default_factory=list, max_length=12)
    evidence: list[TeachingEvidence] = Field(default_factory=list, max_length=24)
    hypotheses: list[TeachingHypothesis] = Field(default_factory=list, max_length=8)
    strategy: TeachingStrategy = Field(default_factory=TeachingStrategy)
    scaffold_level: int = Field(default=0, ge=0, le=5)
    hint_rung: int = Field(default=0, ge=0, le=5)
    last_take_up: bool = False
    strategy_attempts: list[TeachingStrategyAttempt] = Field(default_factory=list, max_length=12)
    artifacts: list[TeachingArtifact] = Field(default_factory=list, max_length=12)
    pending: TeachingPending | None = None
    budget: TeachingBudget = Field(default_factory=TeachingBudget)

    @field_validator("constraints")
    @classmethod
    def unique_constraints(cls, value: list[TeachingConstraint]):
        ids = [item.id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("教学约束 ID 必须唯一")
        return value

    @field_validator("evidence")
    @classmethod
    def unique_evidence(cls, value: list[TeachingEvidence]):
        ids = [item.id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("教学证据 ID 必须唯一")
        return value

    @field_validator("hypotheses")
    @classmethod
    def unique_hypotheses(cls, value: list[TeachingHypothesis]):
        ids = [item.id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("教学假设 ID 必须唯一")
        return value


def empty_state() -> TeachingState:
    return TeachingState()


def load_state(raw: Any) -> TeachingState:
    """宽松读取：旧快照或损坏状态回退到空状态，不把坏数据当教学事实。"""
    if not raw:
        return empty_state()
    try:
        return TeachingState.model_validate(raw)
    except Exception:
        return empty_state()


def dump_state(state: TeachingState) -> dict[str, Any]:
    return state.model_dump(mode="json")


def public_state(state: TeachingState) -> dict[str, Any]:
    """给前端/快照的摘要；不展开证据 data。"""
    return {
        "schema_version": state.schema_version,
        "version": state.version,
        "capability": state.capability,
        "capability_state": dict(state.capability_state),
        "run_id": state.run_id,
        "section_uid": state.section_uid,
        "goal": state.goal.model_dump(mode="json"),
        "constraints": [item.model_dump(mode="json") for item in state.constraints if item.active],
        "hypotheses": [item.model_dump(mode="json") for item in state.hypotheses],
        "strategy": state.strategy.model_dump(mode="json"),
        "evidence": [
            {key: value for key, value in item.model_dump(mode="json").items() if key != "data"}
            for item in state.evidence
        ],
        "artifacts": [item.model_dump(mode="json") for item in state.artifacts],
        "budget": state.budget.model_dump(mode="json"),
    }

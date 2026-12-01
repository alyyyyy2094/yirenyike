"""P4 教学状态：跨回合的目标、约束、证据、假设、策略与预算。

教学状态是带引用和时效的工作状态，不是业务事实。它只保存摘要和 ID，
不保存题面、选项、标准答案、解析或第二份掌握度；正式回执仍由原账本产生。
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
    # 证据归属：跨任务/跨小节必须可过滤，旧快照允许为空。
    run_id: str | None = Field(default=None, max_length=64)
    section_uid: str | None = Field(default=None, max_length=160)
    # 只允许放已被工具投影过的摘要字段；不得放答案/解析/其他学生数据。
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
    # 由 actions.decide_action 产生的下一步教学动作；旧快照允许为空。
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
    # 当前能力与能力私有状态；旧快照缺省为 tutor/空，跨回合保留。
    capability: str = Field(default="tutor", max_length=32)
    capability_state: dict[str, Any] = Field(default_factory=dict)
    example_arguments: dict[str, Any] = Field(default_factory=dict)
    # 普通对话用的小节/方法标识，与正式任务目标分别保存。
    topic: dict[str, str] = Field(default_factory=dict)
    # 当前学习任务绑定；旧状态为空，首次带任务上下文时重置。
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


def add_evidence(state: TeachingState, *, kind: str, ref: str, summary: str = "",
                 version: str = "1", data: dict[str, Any] | None = None,
                 run_id: str | None = None, section_uid: str | None = None) -> TeachingEvidence:
    """按 ref 去重；同一引用更新摘要，不重复堆积同一份证据。"""
    for item in state.evidence:
        if item.ref == ref:
            item.summary = summary[:600]
            item.version = version[:80]
            item.data = dict(data or {})
            item.captured_at = now_iso()
            item.run_id = run_id or item.run_id
            item.section_uid = section_uid or item.section_uid
            return item
    item = TeachingEvidence(
        id=new_id("ev"), kind=kind[:40], ref=ref[:240], summary=summary[:600],
        version=version[:80], data=dict(data or {}),
        run_id=run_id, section_uid=section_uid,
    )
    state.evidence.append(item)
    if len(state.evidence) > 24:
        state.evidence = state.evidence[-24:]
    return item


def upsert_hypothesis(state: TeachingState, *, claim: str, status: HypothesisStatus = "proposed",
                      supporting_evidence_ids: list[str] | None = None,
                      contradicting_evidence_ids: list[str] | None = None,
                      scope: str = "", confidence: Literal["low", "medium", "high"] = "low",
                      dependency_refs: list[str] | None = None,
                      hypothesis_id: str | None = None) -> TeachingHypothesis:
    existing = next((item for item in state.hypotheses if item.id == hypothesis_id), None) if hypothesis_id else None
    if existing is None:
        existing = TeachingHypothesis(id=hypothesis_id or new_id("h"), claim=claim[:300])
        state.hypotheses.append(existing)
    existing.claim = claim[:300]
    existing.status = status
    existing.supporting_evidence_ids = list(dict.fromkeys(supporting_evidence_ids or []))[:12]
    existing.contradicting_evidence_ids = list(dict.fromkeys(contradicting_evidence_ids or []))[:12]
    existing.scope = scope[:160]
    existing.confidence = confidence
    existing.dependency_refs = list(dict.fromkeys(dependency_refs or []))[:12]
    if len(state.hypotheses) > 8:
        state.hypotheses = state.hypotheses[-8:]
    return existing


def set_strategy(state: TeachingState, *, intent: StrategyIntent, rationale: str = "",
                 expected_observation: str = "", turn_id: str | None = None) -> TeachingStrategy:
    state.strategy = TeachingStrategy(
        id=new_id("s"), intent=intent, rationale=rationale[:300],
        expected_observation=expected_observation[:300], started_turn_id=turn_id,
    )
    return state.strategy


def set_capability(state: TeachingState, capability: str, *,
                   capability_state: dict[str, Any] | None = None,
                   replace_state: bool = True) -> None:
    """只在回合边界切换能力；切换时清空能力私有状态，保留共享目标/证据。"""
    capability = (capability or "tutor").strip().lower()[:32]
    if capability != state.capability and replace_state:
        state.capability_state = {}
    state.capability = capability
    if capability_state is not None:
        state.capability_state = dict(capability_state)


def mark_stale(state: TeachingState, *, constraint_id: str | None = None,
               scope: str | None = None) -> dict[str, list[str]]:
    """条件变化后让依赖它的假设/产物失效，返回受影响 ID。"""
    stale_hypotheses: list[str] = []
    stale_artifacts: list[str] = []
    for hypothesis in state.hypotheses:
        if hypothesis.status == "stale":
            continue
        dependent = constraint_id and constraint_id in hypothesis.dependency_refs
        same_scope = scope and hypothesis.scope == scope
        if dependent or same_scope:
            hypothesis.status = "stale"
            stale_hypotheses.append(hypothesis.id)
    for artifact in state.artifacts:
        if artifact.status == "stale":
            continue
        if (constraint_id and constraint_id in artifact.dependency_refs) or (scope and scope in artifact.dependency_refs):
            artifact.status = "stale"
            stale_artifacts.append(artifact.artifact_id)
    if stale_hypotheses or stale_artifacts:
        state.strategy.status = "stale"
    return {"hypotheses": stale_hypotheses, "artifacts": stale_artifacts}


def apply_condition_update(state: TeachingState, update: dict[str, Any], *, turn_id: str | None = None) -> dict[str, Any]:
    """应用学生条件更正；只改相关约束，并让依赖项失效。"""
    new_value = str(update.get("new_value") or "").strip()
    if not new_value:
        raise ValueError("条件更正缺少 new_value")
    constraint_id = str(update.get("constraint_id") or "").strip()
    scope = str(update.get("scope") or state.goal.scope or "").strip()
    target = next((item for item in state.constraints if item.id == constraint_id), None) if constraint_id else None
    if target is None:
        old_value = str(update.get("old_value") or "").strip()
        target = next((item for item in state.constraints if old_value and item.text == old_value), None)
    if target is None:
        target = TeachingConstraint(
            id=new_id("c"), text=new_value[:240], source="student", created_turn_id=turn_id,
        )
        state.constraints.append(target)
    else:
        target.text = new_value[:240]
        target.active = True
    stale = mark_stale(state, constraint_id=target.id, scope=scope or None)
    return {"constraint_id": target.id, "text": target.text, **stale}


def add_artifact(state: TeachingState, *, artifact_type: str, data: dict[str, Any] | None = None,
                 source_refs: list[str] | None = None, dependency_refs: list[str] | None = None,
                 status: Literal["draft", "validated"] = "draft") -> TeachingArtifact:
    artifact = TeachingArtifact(
        artifact_id=new_id("artifact"), type=artifact_type[:80], status=status,
        source_refs=list(dict.fromkeys(source_refs or []))[:16],
        dependency_refs=list(dict.fromkeys(dependency_refs or []))[:16],
        data=dict(data or {}),
    )
    state.artifacts.append(artifact)
    if len(state.artifacts) > 12:
        state.artifacts = state.artifacts[-12:]
    return artifact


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


def _evidence_in_scope(item: TeachingEvidence, state: TeachingState) -> bool:
    """当前任务只允许当前 run/section 的证据进入模型；旧无归属证据不混入。"""
    if not item.visible_to_model:
        return False
    if state.run_id and item.run_id and item.run_id != state.run_id:
        return False
    if state.section_uid:
        if item.section_uid != state.section_uid:
            return False
    return True


def _hypothesis_in_scope(item: TeachingHypothesis, state: TeachingState) -> bool:
    if not state.section_uid:
        return True
    scope = (item.scope or "").strip()
    if not scope:
        return True
    return scope in (state.section_uid, f"node:{state.section_uid}")


def model_state(state: TeachingState) -> dict[str, Any]:
    """给协调者的最小状态：只含当前任务/小节可见摘要和 ID，不含答案/解析。"""
    evidence = [item for item in state.evidence if _evidence_in_scope(item, state)]
    hypotheses = [item for item in state.hypotheses if _hypothesis_in_scope(item, state)]
    return {
        "task": {
            "run_id": state.run_id,
            "section_uid": state.section_uid,
            "goal_text": state.goal.text,
        },
        "capability": state.capability,
        "capability_state": dict(state.capability_state),
        "goal": state.goal.model_dump(mode="json"),
        "constraints": [
            {"id": item.id, "text": item.text, "source": item.source}
            for item in state.constraints if item.active
        ],
        "evidence": [
            {"id": item.id, "kind": item.kind, "ref": item.ref, "summary": item.summary,
             "captured_at": item.captured_at, "version": item.version,
             "run_id": item.run_id, "section_uid": item.section_uid}
            for item in evidence
        ][-12:],
        "hypotheses": [
            item.model_dump(mode="json", include={
                "id", "claim", "status", "supporting_evidence_ids",
                "contradicting_evidence_ids", "scope", "confidence",
            })
            for item in hypotheses
        ],
        "strategy": state.strategy.model_dump(mode="json"),
        "scaffold": {
            "level": state.scaffold_level,
            "hint_rung": state.hint_rung,
            "last_take_up": state.last_take_up,
        },
        # 当前活动只投影公开等待字段；binding 和私有快照不进入模型上下文。
        "pending": None if state.pending is None else {
            "wait_id": state.pending.wait_id,
            "kind": state.pending.kind,
            "prompt": state.pending.prompt,
        },
        "budget": state.budget.model_dump(mode="json"),
        "version": state.version,
    }

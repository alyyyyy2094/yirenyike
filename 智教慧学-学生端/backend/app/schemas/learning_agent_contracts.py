"""教学 Agent 结构合同：目标、锚点、弱点和路线步骤。

只定义结构与校验，不读写业务账本；正式任务仍以 LearningRun、原命令和
独立验证账本为准。合同中的 `can_verify` 必须带验证规则，避免排出
“看起来能验证、实际没有题或规则”的空步骤。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CONTRACT_VERSION = "agent-contracts/1.0.0"

AnchorLevel = Literal["section", "method", "micro_topic", "misconception"]
GoalScopeKind = Literal["section", "method", "micro_topic", "misconception", "chapter", "course"]
GoalStatus = Literal["draft", "confirmed", "superseded"]
WeaknessStatus = Literal["active", "pending", "resolved", "insufficient"]
WeaknessSeverity = Literal["low", "medium", "high"]
WeaknessConfidence = Literal["low", "medium", "high"]
RouteStepStatus = Literal["planned", "blocked", "reading_only"]
CapabilityId = Literal["tutor", "practice", "demo", "diagnose", "plan", "review", "task"]


class GoalScopeRef(BaseModel):
    """目标包含或排除的一个范围引用；不在这里判断资源是否可用。"""

    model_config = {"extra": "forbid", "strict": True}

    kind: GoalScopeKind
    ref: str = Field(min_length=1, max_length=160)
    label: str = Field(default="", max_length=255)


class GoalContract(BaseModel):
    """学生真正想达到的结果，不强制等于一个知识点。

    `include` 是成功范围，`exclude` 是明确不做或已会的范围；
    `success_evidence` 写“怎样算完成”，由正式任务和验证规则兑现。
    """

    model_config = {"extra": "forbid", "strict": True}

    schema_version: Literal[CONTRACT_VERSION] = CONTRACT_VERSION
    goal_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9:_-]+$")
    version: int = Field(default=1, ge=1)
    status: GoalStatus = "draft"
    outcome: str = Field(min_length=1, max_length=400)
    include: list[GoalScopeRef] = Field(min_length=1, max_length=12)
    exclude: list[GoalScopeRef] = Field(default_factory=list, max_length=12)
    constraints: list[str] = Field(default_factory=list, max_length=12)
    success_evidence: list[str] = Field(min_length=1, max_length=8)
    time_budget_minutes: int | None = Field(default=None, ge=1, le=600)
    raw_quotes: list[str] = Field(default_factory=list, max_length=12)
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def no_duplicate_include(self):
        keys = [(item.kind, item.ref) for item in self.include]
        if len(keys) != len(set(keys)):
            raise ValueError("目标包含范围不能重复")
        excluded = {(item.kind, item.ref) for item in self.exclude}
        if excluded & set(keys):
            raise ValueError("同一范围不能同时包含和排除")
        return self


class Anchor(BaseModel):
    """一个可执行的知识锚点；可以比小节细，也可以就是一个方法。"""

    model_config = {"extra": "forbid", "strict": True}

    schema_version: Literal[CONTRACT_VERSION] = CONTRACT_VERSION
    anchor_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9:_-]+$")
    level: AnchorLevel
    label: str = Field(min_length=1, max_length=255)
    section_uid: str | None = Field(default=None, max_length=160)
    section_name: str | None = Field(default=None, max_length=255)
    method: str | None = Field(default=None, max_length=40)
    micro_topic_id: str | None = Field(default=None, max_length=160)
    can_teach: bool = False
    can_verify: bool = False
    resource_refs: list[str] = Field(default_factory=list, max_length=16)
    verification_rule: str | None = Field(default=None, max_length=160)
    question_tags: list[str] = Field(default_factory=list, max_length=16)
    confidence: WeaknessConfidence = "low"
    source: str = Field(default="manual", max_length=80)
    action_option_id: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def scope_matches_level(self):
        if self.level == "section" and not self.section_uid:
            raise ValueError("小节锚点缺少 section_uid")
        if self.level == "method" and not self.method:
            raise ValueError("方法锚点缺少 method")
        if self.level in {"micro_topic", "misconception"} and not self.micro_topic_id:
            raise ValueError("微知识点/误区锚点缺少 micro_topic_id")
        if self.can_teach and not self.resource_refs:
            raise ValueError("可教锚点必须至少有一个教材/资料引用")
        if self.can_verify and not self.verification_rule:
            raise ValueError("可验证锚点必须带验证规则")
        for key in ("section_uid", "method", "micro_topic_id"):
            value = getattr(self, key)
            if value is not None and not value.strip():
                raise ValueError(f"{key} 不能是空白")
        return self


class WeaknessEvidenceSummary(BaseModel):
    """弱点画像的证据摘要；只放计数和账本分档，不放答案或题面。"""

    model_config = {"extra": "forbid", "strict": True}

    answered: int = Field(default=0, ge=0)
    wrong_total: int = Field(default=0, ge=0)
    recent_answered: int = Field(default=0, ge=0)
    recent_accuracy: float | None = Field(default=None, ge=0, le=1)
    open_stuck: int = Field(default=0, ge=0)
    active_mistakes: int = Field(default=0, ge=0)
    review_due: int = Field(default=0, ge=0)
    mastery_degree: float = Field(default=0, ge=0, le=5)
    mastery_band: Literal["untracked", "weak", "developing", "solid", "proficient"] = "untracked"
    evidence_strength: Literal["strong", "medium", "weak", "insufficient"] = "insufficient"


class Weakness(BaseModel):
    """一条弱点或待验证项；`resolved` 必须说明由什么证据解决。"""

    model_config = {"extra": "forbid", "strict": True}

    schema_version: Literal[CONTRACT_VERSION] = CONTRACT_VERSION
    weakness_id: str = Field(min_length=1, max_length=80)
    scope: Literal["section", "method", "node"] = "section"
    status: WeaknessStatus
    severity: WeaknessSeverity = "low"
    confidence: WeaknessConfidence = "low"
    claim: str = Field(min_length=1, max_length=300)
    basis: str = Field(default="", max_length=300)
    section_uid: str = Field(min_length=1, max_length=160)
    section_name: str = Field(min_length=1, max_length=255)
    method: str | None = Field(default=None, max_length=40)
    method_label: str | None = Field(default=None, max_length=80)
    node_name: str | None = Field(default=None, max_length=160)
    evidence_refs: list[str] = Field(default_factory=list, max_length=16)
    evidence: WeaknessEvidenceSummary = Field(default_factory=WeaknessEvidenceSummary)
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    next_probe: str = Field(default="完成一次独立验证", max_length=160)
    resolved_by: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def resolved_needs_basis(self):
        if self.status == "resolved" and not self.resolved_by:
            raise ValueError("已解决弱点必须说明 resolved_by")
        if self.status == "active" and not (self.evidence_refs or self.evidence.answered):
            raise ValueError("活跃弱点至少要有证据引用或作答记录")
        return self


class RouteStep(BaseModel):
    """路线的一步；步骤必须能落到资源，能验证时必须带规则。"""

    model_config = {"extra": "forbid", "strict": True}

    schema_version: Literal[CONTRACT_VERSION] = CONTRACT_VERSION
    step_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9:_-]+$")
    position: int = Field(ge=0)
    anchor_id: str = Field(min_length=1, max_length=64)
    capability: CapabilityId
    action: str = Field(min_length=1, max_length=120)
    resource_refs: list[str] = Field(default_factory=list, max_length=16)
    verification_rule: str | None = Field(default=None, max_length=160)
    can_verify: bool = False
    estimated_minutes: int = Field(default=20, ge=1, le=120)
    # P4 课程规划 v2：先修、复习到期、成功率估计和可解释理由；只读，不改任务。
    prerequisite_refs: list[str] = Field(default_factory=list, max_length=8)
    review_due_refs: list[str] = Field(default_factory=list, max_length=8)
    estimated_success: float | None = Field(default=None, ge=0, le=1)
    # 课程规划 v2：目标成功率区间（最近发展区），不是模型自评置信度。
    target_success: float = Field(default=0.75, ge=0.5, le=0.9)
    why: str = Field(default="", max_length=500)
    depends_on: list[str] = Field(default_factory=list, max_length=8)
    status: RouteStepStatus = "planned"
    note: str = Field(default="", max_length=240)

    @model_validator(mode="after")
    def resources_and_verification(self):
        if self.can_verify and not self.verification_rule:
            raise ValueError("可验证步骤必须带 verification_rule")
        if self.status in {"planned", "reading_only"} and not self.resource_refs:
            raise ValueError("计划/阅读步骤必须有资源引用")
        if self.step_id in self.depends_on:
            raise ValueError("步骤不能依赖自己")
        return self


class GoalRoute(BaseModel):
    """目标到步骤的只读路线草案；不创建任务、不写账本。"""

    model_config = {"extra": "forbid", "strict": True}

    schema_version: Literal[CONTRACT_VERSION] = CONTRACT_VERSION
    goal_id: str = Field(min_length=1, max_length=64)
    steps: list[RouteStep] = Field(min_length=1, max_length=60)
    blocked: list[str] = Field(default_factory=list, max_length=8)
    notes: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def ordered_dependencies(self):
        step_ids = [step.step_id for step in self.steps]
        if len(step_ids) != len(set(step_ids)):
            raise ValueError("步骤 ID 不能重复")
        positions = [step.position for step in self.steps]
        if len(positions) != len(set(positions)):
            raise ValueError("步骤位置不能重复")
        seen: set[str] = set()
        for step in sorted(self.steps, key=lambda item: item.position):
            missing = [dep for dep in step.depends_on if dep not in seen]
            if missing:
                raise ValueError(f"步骤依赖不存在或不在前面：{missing}")
            seen.add(step.step_id)
        return self


def validate_contract_bundle(
    goal: GoalContract, anchors: list[Anchor], route: GoalRoute,
) -> bool:
    """校验目标、锚点、资源和验证规则能组合使用；只做结构检查，不查业务库。"""
    if route.goal_id != goal.goal_id:
        raise ValueError("路线与目标 ID 不一致")
    anchor_ids = [anchor.anchor_id for anchor in anchors]
    if len(anchor_ids) != len(set(anchor_ids)):
        raise ValueError("锚点 ID 不能重复")
    anchor_by_id = {anchor.anchor_id: anchor for anchor in anchors}
    missing = [step.anchor_id for step in route.steps if step.anchor_id not in anchor_by_id]
    if missing:
        raise ValueError(f"路线引用了不存在的锚点：{missing}")
    for step in route.steps:
        anchor = anchor_by_id[step.anchor_id]
        if step.can_verify:
            if not anchor.can_verify or not anchor.verification_rule:
                raise ValueError(f"步骤 {step.step_id} 声称可验证，但锚点没有验证规则")
            if step.verification_rule != anchor.verification_rule:
                raise ValueError(f"步骤 {step.step_id} 的验证规则与锚点不一致")
    included_refs = {item.ref for item in goal.include}
    covered = any(
        ref in included_refs
        for anchor in anchors
        for ref in (anchor.section_uid, anchor.method, anchor.micro_topic_id)
    )
    if not covered:
        raise ValueError("路线锚点没有覆盖目标包含范围")
    return True

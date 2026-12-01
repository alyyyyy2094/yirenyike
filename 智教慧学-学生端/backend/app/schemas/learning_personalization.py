"""个性化学习只读合同：学生卡与学习主线。

边界：
- 学生卡是现有账本/证据的只读投影，不是第二套掌握度；
- 学习主线只回答“现在在哪、为什么、做什么、做完之后呢”；
- 不创建任务、不写掌握度、不改变正式命令。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MasteryBand = Literal["untracked", "weak", "developing", "solid", "proficient"]
EvidenceStrength = Literal["strong", "medium", "weak", "insufficient"]
WeaknessScope = Literal["section", "method", "node"]
WeaknessStatus = Literal["active", "pending", "resolved"]
WeaknessSeverity = Literal["low", "medium", "high"]
WeaknessConfidence = Literal["low", "medium", "high"]
SpineActionKind = Literal["continue_task", "start_task", "review", "verify", "plan", "none"]
SpineNextKind = Literal["task", "review", "verify", "plan", "none"]
SpinePlanStatus = Literal["active", "draft", "none"]
GoalSource = Literal["contract", "plan", "course"]


class LearnerMasteryItem(BaseModel):
    """单个知识点的只读掌握度投影；belief 是 5 分制换算，不是校准概率。"""

    model_config = {"extra": "forbid", "strict": True}

    node_name: str = Field(min_length=1, max_length=160)
    section_uid: str = Field(min_length=1, max_length=160)
    section_name: str = Field(min_length=1, max_length=255)
    belief: float = Field(ge=0, le=1)
    uncertainty: float = Field(ge=0, le=1)
    mastery_degree: float = Field(ge=0, le=5)
    mastery_band: MasteryBand = "untracked"
    mastery_label: str = "暂无掌握度记录"
    answered: int = Field(default=0, ge=0)
    correct: int = Field(default=0, ge=0)
    accuracy: float | None = Field(default=None, ge=0, le=1)
    last_answered_at: datetime | None = None
    evidence_refs: list[str] = Field(default_factory=list, max_length=16)
    calibration: Literal["heuristic_projection"] = "heuristic_projection"


class LearnerWeakness(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    weakness_id: str = Field(min_length=1, max_length=80)
    scope: WeaknessScope = "section"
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
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    next_probe: str = Field(default="完成一次独立验证", max_length=160)
    resolved_by: str | None = Field(default=None, max_length=80)


class LearnerMisconception(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=300)
    suggestion: str = Field(default="", max_length=300)
    node_name: str | None = Field(default=None, max_length=160)
    question_type: str | None = Field(default=None, max_length=32)
    evidence: str = Field(default="", max_length=500)
    status: Literal["active", "resolved"] = "active"
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class LearnerStuckPoint(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str = Field(min_length=1, max_length=80)
    node_name: str | None = Field(default=None, max_length=160)
    description: str = Field(min_length=1, max_length=300)
    section_uid: str = Field(min_length=1, max_length=160)
    section_name: str = Field(min_length=1, max_length=255)
    source: str = Field(default="", max_length=32)
    created_at: datetime | None = None


class LearnerReviewItem(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: int = Field(ge=1)
    target_type: Literal["question", "node", "card"]
    node_name: str | None = Field(default=None, max_length=160)
    question_stem: str | None = Field(default=None, max_length=300)
    due_date: datetime
    overdue_days: int = Field(default=0, ge=0)
    reps: int = Field(default=0, ge=0)
    interval_days: int = Field(default=0, ge=0)
    ease_factor: float = Field(default=2.5, ge=1.3)
    course_scoped: bool = True


class LearnerHintDependence(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    window_days: int = Field(default=30, ge=1, le=365)
    total_attempts: int = Field(default=0, ge=0)
    assisted_attempts: int = Field(default=0, ge=0)
    assisted_rate: float | None = Field(default=None, ge=0, le=1)
    note: str = "只统计本人任务作答中的受助标记；不是掌握度结论。"


class LearnerEngagement(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    recent_answered: int = Field(default=0, ge=0)
    recent_accuracy: float | None = Field(default=None, ge=0, le=1)
    active_runs: int = Field(default=0, ge=0)
    paused_runs: int = Field(default=0, ge=0)
    completed_runs_7d: int = Field(default=0, ge=0)


class LearnerPreferences(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    explanation_style: str = Field(default="neutral", max_length=16)
    strictness: str = Field(default="direct", max_length=16)
    # 教学偏好：只影响建议，不改判分与账本。
    answer_policy: Literal["full", "hints_only"] = "full"
    examples_first: bool = False
    pace: Literal["slow", "normal", "fast"] = "normal"
    personalization: bool = True
    goal: str | None = Field(default=None, max_length=255)
    exam_date: datetime | None = None


class LearnerStrategyAttempt(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    strategy: str = Field(min_length=1, max_length=40)
    scaffold_level: int = Field(default=0, ge=0, le=5)
    hint_rung: int = Field(default=0, ge=0, le=5)
    outcome: str = Field(default="", max_length=40)
    evidence_ref: str = Field(default="", max_length=160)
    created_at: datetime | None = None


class WeaknessContestCreate(BaseModel):
    """学生对弱点画像提出异议；只记录争议，不直接改证据。"""

    model_config = {"extra": "forbid", "strict": True}

    course_id: int = Field(gt=0)
    weakness_id: str = Field(min_length=1, max_length=80)
    reason: str = Field(default="", max_length=1000)


class WeaknessContestOut(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: int
    course_id: int
    weakness_id: str
    section_uid: str | None = Field(default=None, max_length=160)
    claim: str = ""
    reason: str = ""
    status: Literal["open", "verified", "upheld", "rejected"] = "open"
    resolution: str = ""
    next_probe: str = "用一道同形式新题核验；通过后再更新画像。"
    created_at: datetime
    updated_at: datetime | None = None


class WeaknessContestList(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: int
    items: list[WeaknessContestOut] = Field(default_factory=list)
    total: int = 0


ReflectionPhase = Literal["before", "during", "after"]


class ReflectionCheck(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    item: str = Field(min_length=1, max_length=80)
    met: bool = False


class ReflectionFeedback(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    score: int = Field(default=0, ge=0, le=3)
    checklist: list[ReflectionCheck] = Field(default_factory=list, max_length=4)
    suggestion: str = Field(default="", max_length=300)
    next_prompt: str = Field(default="", max_length=200)


class ReflectionCreate(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: int = Field(gt=0)
    phase: ReflectionPhase
    response: str = Field(min_length=1, max_length=2000)
    run_id: str | None = Field(default=None, max_length=64)
    section_uid: str | None = Field(default=None, max_length=160)
    self_rating: int | None = Field(default=None, ge=1, le=5)


class ReflectionOut(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: int
    course_id: int
    phase: ReflectionPhase
    run_id: str | None = Field(default=None, max_length=64)
    section_uid: str | None = Field(default=None, max_length=160)
    prompt: str = ""
    response: str = ""
    feedback: ReflectionFeedback = Field(default_factory=ReflectionFeedback)
    self_rating: int | None = Field(default=None, ge=1, le=5)
    created_at: datetime


class ReflectionList(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: int
    items: list[ReflectionOut] = Field(default_factory=list)
    total: int = 0


class LearnerStateSnapshot(BaseModel):
    """跨会话学生卡；只读投影，模型不写。"""

    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "rejected"] = "resolved"
    message: str = ""
    course_id: int
    course_name: str = ""
    captured_at: datetime
    evidence_version: str = ""
    window_days: int = Field(default=30, ge=1, le=365)
    personalization_enabled: bool = True

    weak_nodes: list[LearnerMasteryItem] = Field(default_factory=list, max_length=12)
    strong_nodes: list[LearnerMasteryItem] = Field(default_factory=list, max_length=8)
    weaknesses: list[LearnerWeakness] = Field(default_factory=list, max_length=8)
    misconceptions: list[LearnerMisconception] = Field(default_factory=list, max_length=8)
    stuck_points: list[LearnerStuckPoint] = Field(default_factory=list, max_length=8)
    review_due_total: int = Field(default=0, ge=0)
    review_due_items: list[LearnerReviewItem] = Field(default_factory=list, max_length=5)
    next_section_uid: str | None = Field(default=None, max_length=160)
    next_section_name: str | None = Field(default=None, max_length=255)
    next_chapter_uid: str | None = Field(default=None, max_length=160)
    next_action: Literal["start", "continue", "review", "verify"] | None = None
    next_reason: str = Field(default="", max_length=300)
    next_minutes: int | None = Field(default=None, ge=1, le=120)
    next_run_id: str | None = Field(default=None, max_length=64)
    hint_dependence: LearnerHintDependence = Field(default_factory=LearnerHintDependence)
    engagement: LearnerEngagement = Field(default_factory=LearnerEngagement)
    preferences: LearnerPreferences = Field(default_factory=LearnerPreferences)
    strategy_history: list[LearnerStrategyAttempt] = Field(default_factory=list, max_length=12)
    strategy_history_available: bool = False
    reflections: list[ReflectionOut] = Field(default_factory=list, max_length=3)
    reflection_available: bool = False
    note: str = "只读学生卡；不是掌握度结论，不写账本，模型只能提出建议。"


class SpineGoal(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    goal_id: str | None = Field(default=None, max_length=80)
    outcome: str = ""
    source: GoalSource = "course"
    success_evidence: list[str] = Field(default_factory=list, max_length=8)
    constraints: list[str] = Field(default_factory=list, max_length=12)


class SpinePlan(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    plan_id: int | None = Field(default=None, ge=1)
    status: SpinePlanStatus = "none"
    position: int | None = Field(default=None, ge=1)
    total: int | None = Field(default=None, ge=0)
    step_id: int | None = Field(default=None, ge=1)
    section_uid: str | None = Field(default=None, max_length=160)
    section_name: str | None = Field(default=None, max_length=255)
    chapter_uid: str | None = Field(default=None, max_length=160)
    capability_id: str | None = Field(default=None, max_length=120)
    method: str | None = Field(default=None, max_length=40)
    method_label: str | None = Field(default=None, max_length=80)
    message: str = ""


class SpineTask(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    run_id: str | None = Field(default=None, max_length=64)
    goal: str | None = Field(default=None, max_length=500)
    status: str | None = Field(default=None, max_length=32)
    current_activity_id: str | None = Field(default=None, max_length=64)
    next_activity_mode: str | None = Field(default=None, max_length=32)
    independent_passed: int = Field(default=0, ge=0)
    minutes: int | None = Field(default=None, ge=1, le=600)


class SpineAction(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    kind: SpineActionKind = "none"
    title: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=500)
    minutes: int = Field(default=0, ge=0, le=120)
    section_uid: str | None = Field(default=None, max_length=160)
    chapter_uid: str | None = Field(default=None, max_length=160)
    capability_id: str | None = Field(default=None, max_length=120)
    method: str | None = Field(default=None, max_length=40)
    run_id: str | None = Field(default=None, max_length=64)
    why: str = Field(default="", max_length=500)
    evidence_refs: list[str] = Field(default_factory=list, max_length=12)


class SpineNext(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    kind: SpineNextKind = "none"
    title: str = Field(default="", max_length=300)
    due_at: datetime | None = None
    success_criteria: str = Field(default="", max_length=300)


class SpineMetacognition(BaseModel):
    """任务前/中/后的自我调节提示；只读文案，不记录对错。"""

    model_config = {"extra": "forbid", "strict": True}

    before: str = "先说出目标、已知条件和成功标准，再开始。"
    during: str = "每一步先预测下一步，再对照反馈；卡住时说明卡在哪。"
    after: str = "用自己的话复述关键区别，并写下一个仍不确定的点。"
    question_quality: str = "问 AI 时带上题目、你已试到哪一步、卡在哪里。"


class LearningSpine(BaseModel):
    """学生可见的唯一学习主线；只读，不创建任务。"""

    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "rejected"] = "resolved"
    message: str = ""
    course_id: int
    course_name: str = ""
    captured_at: datetime
    evidence_version: str = ""
    goal: SpineGoal = Field(default_factory=SpineGoal)
    plan: SpinePlan = Field(default_factory=SpinePlan)
    task: SpineTask = Field(default_factory=SpineTask)
    primary_action: SpineAction | None = None
    review_due: int = Field(default=0, ge=0)
    next: SpineNext | None = None
    why: list[str] = Field(default_factory=list, max_length=8)
    metacognition: SpineMetacognition = Field(default_factory=SpineMetacognition)
    note: str = "学习主线只读；任务、判分和掌握度仍由现有账本决定。"

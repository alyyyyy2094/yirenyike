"""课程学情只读契约：带采集时间、课程身份、证据引用与分类的整课视图。

分类纪律：
- `verified`：已有独立验证通过的该小节任务；
- `in_progress`：有进行中的该小节任务；
- `observed_difficulty`：本人错题、开放卡点、活跃错题共性或到期复习；
- `pending_verification`：有学习/作答记录，但尚未独立验证；
- `unevaluated`：当前课程/账号下没有该小节可用记录。

分类允许重叠，`flags` 明确标出；`status` 只表示导航时优先展示的分类。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_run import PositiveId
from app.schemas.learning_target import TargetReadiness

SectionStatusKind = Literal[
    "verified", "in_progress", "observed_difficulty",
    "pending_verification", "unevaluated",
]
NavigationAction = Literal["start", "continue", "review", "verify"]
NavigationStage = Literal["continue", "weak", "new", "verify"]
PlanStatus = Literal["draft", "active", "superseded", "archived", "ended"]
MasteryBand = Literal["untracked", "weak", "developing", "solid", "proficient"]
EvidenceStrength = Literal["strong", "medium", "weak", "insufficient"]
AttentionKind = Literal["continue_task", "review_due", "weak", "verify", "start"]
AttentionTarget = Literal["workbench", "review", "practice", "stuck", "mistakes", "route"]


class CourseStatusRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    window_days: int = Field(default=30, ge=1, le=365)


class StudyStatusExplainRequest(CourseStatusRequest):
    """请求 AI 解释已有学情；只解释，不写回。"""


class StudyStatusExplanation(BaseModel):
    """AI 解释结果；只读展示，不是新的评级或掌握度。"""

    model_config = {"extra": "forbid", "strict": True}

    explanation: str
    model: str = ""
    read_only: bool = True


class EvidenceFlags(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    verified: bool = False
    in_progress: bool = False
    observed_difficulty: bool = False
    pending_verification: bool = False
    missing_records: bool = False


class EvidenceItem(BaseModel):
    """可展示的一条证据摘要；只带本人记录，标题截断，不展开作答正文。"""

    model_config = {"extra": "forbid", "strict": True}

    id: str
    title: str
    detail: str = ""
    count: int = Field(default=1, ge=1)


class NodeMastery(BaseModel):
    """单个知识点的账本掌握度；只展示本人节点，不回写。"""

    model_config = {"extra": "forbid", "strict": True}

    node_name: str
    node_uid: str | None = Field(default=None, max_length=36)
    mastery_degree: float = Field(default=0, ge=0, le=5)
    mastery_band: MasteryBand = "untracked"
    mastery_label: str = "暂无掌握度记录"
    answered: int = Field(default=0, ge=0)
    correct: int = Field(default=0, ge=0)
    accuracy: float | None = Field(default=None, ge=0, le=1)
    last_answered_at: datetime | None = None


class CheckpointFeedback(BaseModel):
    method: str
    label: str
    attempt_id: str
    hint: str
    submitted_at: datetime


class SectionEvidence(BaseModel):
    """单节证据摘要；引用只带本人数据，不展开作答正文。"""

    model_config = {"extra": "forbid", "strict": True}

    answered: int = Field(default=0, ge=0)
    correct: int = Field(default=0, ge=0)
    wrong_total: int = Field(default=0, ge=0)
    wrong_recent: int = Field(default=0, ge=0)
    recent_answered: int = Field(default=0, ge=0)
    recent_correct: int = Field(default=0, ge=0)
    recent_accuracy: float | None = Field(default=None, ge=0, le=1)
    previous_answered: int = Field(default=0, ge=0)
    previous_correct: int = Field(default=0, ge=0)
    previous_accuracy: float | None = Field(default=None, ge=0, le=1)
    accuracy_delta: float | None = Field(default=None, ge=-1, le=1)
    open_stuck: int = Field(default=0, ge=0)
    active_mistakes: int = Field(default=0, ge=0)
    review_total: int = Field(default=0, ge=0)
    review_due: int = Field(default=0, ge=0)
    mastery_degree: float = Field(default=0, ge=0, le=5)
    mastery_band: MasteryBand = "untracked"
    mastery_label: str = "暂无掌握度记录"
    evidence_strength: EvidenceStrength = "insufficient"
    nodes: list[NodeMastery] = Field(default_factory=list)
    weak_nodes: list[NodeMastery] = Field(default_factory=list)
    strong_nodes: list[NodeMastery] = Field(default_factory=list)
    wrong_items: list[EvidenceItem] = Field(default_factory=list)
    stuck_items: list[EvidenceItem] = Field(default_factory=list)
    mistake_items: list[EvidenceItem] = Field(default_factory=list)
    first_evidence_at: datetime | None = None
    last_evidence_at: datetime | None = None
    run_ids: list[str] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    checkpoint_feedback: CheckpointFeedback | None = None
    # EP-2 统一证据总线：新来源统一投影到单节证据，旧字段保持兼容。
    operation_total: int = Field(default=0, ge=0)
    operation_correct: int = Field(default=0, ge=0)
    operation_wrong: int = Field(default=0, ge=0)
    operation_independent_correct: int = Field(default=0, ge=0)
    operation_helped_correct: int = Field(default=0, ge=0)
    operation_first_wrong_total: int = Field(default=0, ge=0)
    operation_last_at: datetime | None = None
    exam_question_total: int = Field(default=0, ge=0)
    study_time_seconds: int = Field(default=0, ge=0)
    study_time_capped_total: int = Field(default=0, ge=0)
    review_grade_total: int = Field(default=0, ge=0)
    reflection_total: int = Field(default=0, ge=0)
    strategy_attempt_total: int = Field(default=0, ge=0)
    process_event_total: int = Field(default=0, ge=0)
    process_event_counts: dict[str, int] = Field(default_factory=dict)
    personal_evidence_total: int = Field(default=0, ge=0)
    personal_items: list[EvidenceItem] = Field(default_factory=list)
    source_counts: dict[str, int] = Field(default_factory=dict)


class SectionRecommendation(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    action: NavigationAction
    stage: NavigationStage
    reason_code: str
    reason_text: str
    priority: float = Field(default=0, ge=0)
    estimated_minutes: int = Field(default=20, ge=1, le=120)
    can_verify: bool = False


class MethodProgress(BaseModel):
    method: str
    label: str
    capability_id: str
    can_verify: bool = True
    progress: ChapterSectionProgress


class SectionStatus(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    chapter_uid: str
    chapter_name: str
    capability_id: str | None = None
    readiness: TargetReadiness
    status: SectionStatusKind
    flags: EvidenceFlags
    evidence: SectionEvidence
    progress: ChapterSectionProgress = Field(default_factory=ChapterSectionProgress)
    methods: list[MethodProgress] = Field(default_factory=list)
    conclusion: str = ""
    recommendation: SectionRecommendation | None = None


class StudyCategoryCounts(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int = Field(default=0, ge=0)
    verified: int = Field(default=0, ge=0)
    verified_methods: int = Field(default=0, ge=0)
    in_progress: int = Field(default=0, ge=0)
    observed_difficulty: int = Field(default=0, ge=0)
    pending_verification: int = Field(default=0, ge=0)
    unevaluated: int = Field(default=0, ge=0)


class CourseStatusLearner(StudyCategoryCounts):
    answered: int = Field(default=0, ge=0)
    correct: int = Field(default=0, ge=0)
    wrong_total: int = Field(default=0, ge=0)
    wrong_recent: int = Field(default=0, ge=0)
    recent_answered: int = Field(default=0, ge=0)
    recent_correct: int = Field(default=0, ge=0)
    recent_accuracy: float | None = Field(default=None, ge=0, le=1)
    previous_answered: int = Field(default=0, ge=0)
    previous_correct: int = Field(default=0, ge=0)
    previous_accuracy: float | None = Field(default=None, ge=0, le=1)
    accuracy_delta: float | None = Field(default=None, ge=-1, le=1)
    open_stuck: int = Field(default=0, ge=0)
    active_mistakes: int = Field(default=0, ge=0)
    review_total: int = Field(default=0, ge=0)
    review_due: int = Field(default=0, ge=0)
    review_stability: float | None = Field(default=None, ge=0, le=1)
    evidence_coverage: int = Field(default=0, ge=0)
    average_mastery: float | None = Field(default=None, ge=0, le=5)
    mastery_sections: int = Field(default=0, ge=0)
    evidence_strength: EvidenceStrength = "insufficient"
    has_records: bool = False
    operation_total: int = Field(default=0, ge=0)
    operation_correct: int = Field(default=0, ge=0)
    operation_wrong: int = Field(default=0, ge=0)
    operation_independent_correct: int = Field(default=0, ge=0)
    operation_helped_correct: int = Field(default=0, ge=0)
    operation_first_wrong_total: int = Field(default=0, ge=0)
    exam_question_total: int = Field(default=0, ge=0)
    study_time_seconds: int = Field(default=0, ge=0)
    study_time_capped_total: int = Field(default=0, ge=0)
    review_grade_total: int = Field(default=0, ge=0)
    reflection_total: int = Field(default=0, ge=0)
    strategy_attempt_total: int = Field(default=0, ge=0)
    process_event_total: int = Field(default=0, ge=0)
    personal_evidence_total: int = Field(default=0, ge=0)


class EvidenceSource(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str
    label: str
    count: int = Field(default=0, ge=0)
    last_at: datetime | None = None
    truncated: bool = False


class ChapterStatus(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    chapter_uid: str
    chapter_name: str
    progress: ChapterProgress = Field(default_factory=ChapterProgress)
    counts: StudyCategoryCounts = Field(default_factory=StudyCategoryCounts)
    sections: list[SectionStatus] = Field(default_factory=list)
    recommended_section_uid: str | None = None
    evidence_sections: int = Field(default=0, ge=0)
    recent_answered: int = Field(default=0, ge=0)
    recent_correct: int = Field(default=0, ge=0)
    recent_accuracy: float | None = Field(default=None, ge=0, le=1)
    previous_answered: int = Field(default=0, ge=0)
    previous_correct: int = Field(default=0, ge=0)
    previous_accuracy: float | None = Field(default=None, ge=0, le=1)
    accuracy_delta: float | None = Field(default=None, ge=-1, le=1)
    average_mastery: float | None = Field(default=None, ge=0, le=5)
    mastery_sections: int = Field(default=0, ge=0)
    evidence_strength: EvidenceStrength = "insufficient"
    focus_items: list[str] = Field(default_factory=list)
    conclusion: str = ""


class CourseAttentionItem(BaseModel):
    """学情首屏的优先处理条目；只读派生，不创建任务、不写账本。"""

    model_config = {"extra": "forbid", "strict": True}

    kind: AttentionKind
    priority: int = Field(default=0, ge=0, le=1000)
    title: str = Field(min_length=1, max_length=300)
    section_uid: str | None = None
    chapter_uid: str | None = None
    capability_id: str | None = None
    method: str | None = Field(default=None, max_length=32)
    reason: str = Field(default="", max_length=300)
    action_label: str = Field(default="去处理", max_length=20)
    target: AttentionTarget = "workbench"
    run_id: str | None = None
    minutes: int | None = Field(default=None, ge=1, le=120)
    evidence_refs: list[str] = Field(default_factory=list)
    sample_size: int = Field(default=0, ge=0)


class CourseStatus(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "rejected"]
    message: str
    course_id: int
    course_name: str
    captured_at: datetime
    evidence_version: str
    window_days: int = 30
    learner: CourseStatusLearner = Field(default_factory=CourseStatusLearner)
    sources: list[EvidenceSource] = Field(default_factory=list)
    chapters: list[ChapterStatus] = Field(default_factory=list)
    conclusions: list[str] = Field(default_factory=list)
    suggestions: list[SectionStatus] = Field(default_factory=list)
    next_step: SectionStatus | None = None
    headline: str = ""
    attention: list[CourseAttentionItem] = Field(default_factory=list)
    source_counts: dict[str, int] = Field(default_factory=dict)
    truncated: bool = False
    truncated_sources: list[str] = Field(default_factory=list)
    study_time_days: dict[str, int] = Field(default_factory=dict)
    route_version: str = "course-status-v2"


class NavigationRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    chapter_uid: str | None = Field(default=None, max_length=160)
    section_uid: str | None = Field(default=None, max_length=160)
    capability_id: str | None = Field(default=None, max_length=120)
    method: str | None = Field(default=None, min_length=1, max_length=32)

    def target(self) -> tuple[str | None, str | None, str | None, str | None]:
        return self.chapter_uid, self.section_uid, self.capability_id, self.method


class NavigationSection(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    status: SectionStatusKind
    capability_id: str | None = None
    progress: ChapterSectionProgress = Field(default_factory=ChapterSectionProgress)
    has_run: bool = False
    run_id: str | None = None


class NavigationTarget(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    chapter_uid: str
    chapter_name: str
    capability_id: str | None = None
    method: str | None = None
    method_label: str | None = None
    reading_only: bool = False
    action: NavigationAction = "start"
    goal_text: str


class NavigationExistingRun(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str
    status: str
    updated_at: datetime | None = None


class NavigationResponse(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "needs_selection", "rejected"]
    message: str
    course_id: int
    course_name: str
    chapter_uid: str | None = None
    chapter_name: str | None = None
    section: NavigationSection | None = None
    chapter_sections: list[NavigationSection] = Field(default_factory=list)
    target: NavigationTarget | None = None
    existing_run: NavigationExistingRun | None = None


class StudyPlanDraftRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    goal: str = Field(default="", max_length=400)
    deadline: date | None = None
    weekly_minutes: int = Field(default=120, ge=20, le=1200)
    # 前端双击/重试幂等键；同一学生同一课程相同键只生成一份草案。
    request_id: str | None = Field(default=None, max_length=80)

    @field_validator("deadline", mode="before")
    @classmethod
    def _parse_deadline(cls, value):
        """strict 模式下 JSON 日期字符串不会自动转 date；这里只接受 ISO 日期。"""
        if isinstance(value, str) and value.strip():
            try:
                return date.fromisoformat(value.strip())
            except ValueError:
                raise ValueError("deadline 必须是 YYYY-MM-DD") from None
        return value or None


class StudyPlanStepEvidence(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    captured_at: datetime
    status: SectionStatusKind
    flags: EvidenceFlags
    evidence: SectionEvidence


class StudyPlanStep(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: int
    position: int = Field(ge=1)
    chapter_uid: str
    chapter_name: str
    section_uid: str
    section_name: str
    capability_id: str | None = None
    method: str | None = None
    method_label: str | None = None
    reading_only: bool = False
    action: NavigationAction
    stage: NavigationStage
    reason_code: str
    reason_text: str
    estimated_minutes: int = Field(ge=1, le=120)
    status: SectionStatusKind
    flags: EvidenceFlags
    progress: ChapterSectionProgress = Field(default_factory=ChapterSectionProgress)
    run_id: str | None = None
    completed: bool = False
    available: bool = True
    evidence_snapshot: StudyPlanStepEvidence | None = None


class StudyPlanProgress(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int = Field(default=0, ge=0)
    completed: int = Field(default=0, ge=0)
    in_progress: int = Field(default=0, ge=0)
    pending: int = Field(default=0, ge=0)


class StudyScheduleWeek(BaseModel):
    """按每周可用分钟数切分的一周安排；只做预测，不写任务。"""

    model_config = {"extra": "forbid", "strict": True}

    week: int = Field(ge=1)
    start_date: date
    minutes: int = Field(default=0, ge=0)
    step_positions: list[int] = Field(default_factory=list)
    focus: list[str] = Field(default_factory=list)


class StudySchedule(BaseModel):
    """剩余路线的期限推算；不改变步骤顺序或完成判定。"""

    model_config = {"extra": "forbid", "strict": True}

    remaining_steps: int = Field(default=0, ge=0)
    remaining_minutes: int = Field(default=0, ge=0)
    weeks_needed: int = Field(default=0, ge=0)
    estimated_finish_date: date | None = None
    deadline: date | None = None
    on_time: bool | None = None
    margin_days: int | None = None
    weeks: list[StudyScheduleWeek] = Field(default_factory=list)
    note: str = ""


class StudyPlanRead(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    plan_id: int
    status: PlanStatus
    plan_version: int | None = None
    course_id: int
    course_name: str
    goal_text: str = ""
    deadline: date | None = None
    weekly_minutes: int = Field(default=120, ge=20, le=1200)
    summary: str = ""
    rationale: str = ""
    evidence_version: str = ""
    evidence_captured_at: datetime | None = None
    confirmed_at: datetime | None = None
    ended_at: datetime | None = None
    evidence_changed: bool = False
    steps: list[StudyPlanStep] = Field(default_factory=list)
    progress: StudyPlanProgress = Field(default_factory=StudyPlanProgress)
    schedule: StudySchedule = Field(default_factory=StudySchedule)
    this_week: list[StudyPlanStep] = Field(default_factory=list)
    later: list[StudyPlanStep] = Field(default_factory=list)
    next_step: StudyPlanStep | None = None
    message: str = ""
    plan_version_label: str = "study-plan-v1"


class StudyPlanListResponse(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "none"]
    message: str = ""
    current: StudyPlanRead | None = None
    draft: StudyPlanRead | None = None


RevisionChangeKind = Literal["remove_verified", "keep_weak", "keep", "add_weak", "stale"]


class StudyPlanRevisionChange(BaseModel):
    diagnostic_skill: str | None = None
    """A702 路线修订建议；只提议，不建任务、不改计划。"""

    model_config = {"extra": "forbid", "strict": True}

    kind: RevisionChangeKind
    section_uid: str
    section_name: str
    method: str | None = None
    reason: str
    evidence_refs: list[str] = Field(default_factory=list, max_length=12)


class StudyPlanRevisionProposal(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "none"]
    message: str = ""
    course_id: int
    plan_id: int | None = None
    plan_version: int | None = None
    evidence_version: str = ""
    requires_confirmation: bool = True
    changes: list[StudyPlanRevisionChange] = Field(default_factory=list)
    summary: str = ""
    note: str = "只提议修订；经学生确认后才能生成新草案或建任务。"


class StudyPlanDiff(BaseModel):
    """相邻两个路线版本的步骤差异；只比较小节身份，不比较完成状态。"""

    model_config = {"extra": "forbid", "strict": True}

    against_plan_id: int | None = None
    against_version: int | None = None
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    kept: int = Field(default=0, ge=0)
    summary: str = ""


class StudyPlanHistoryItem(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    plan_id: int
    status: PlanStatus
    plan_version: int | None = None
    goal_text: str = ""
    deadline: date | None = None
    weekly_minutes: int = Field(default=120, ge=20, le=1200)
    created_at: datetime | None = None
    confirmed_at: datetime | None = None
    ended_at: datetime | None = None
    step_count: int = Field(default=0, ge=0)
    completed_count: int = Field(default=0, ge=0)
    diff: StudyPlanDiff = Field(default_factory=StudyPlanDiff)


class StudyPlanHistoryResponse(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "none"]
    message: str = ""
    items: list[StudyPlanHistoryItem] = Field(default_factory=list)

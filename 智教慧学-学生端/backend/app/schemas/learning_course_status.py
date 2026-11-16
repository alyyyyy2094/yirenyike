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

from pydantic import BaseModel, Field

from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_run import PositiveId
from app.schemas.learning_target import TargetReadiness

SectionStatusKind = Literal[
    "verified", "in_progress", "observed_difficulty",
    "pending_verification", "unevaluated",
]
NavigationAction = Literal["start", "continue", "review", "verify"]
NavigationStage = Literal["continue", "weak", "new", "verify"]
PlanStatus = Literal["draft", "active", "superseded", "archived"]
MasteryBand = Literal["untracked", "weak", "developing", "solid", "proficient"]
EvidenceStrength = Literal["strong", "medium", "weak", "insufficient"]


class CourseStatusRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    window_days: int = Field(default=30, ge=1, le=365)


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
    open_stuck: int = Field(default=0, ge=0)
    active_mistakes: int = Field(default=0, ge=0)
    review_total: int = Field(default=0, ge=0)
    review_due: int = Field(default=0, ge=0)
    mastery_degree: float = Field(default=0, ge=0, le=5)
    mastery_band: MasteryBand = "untracked"
    mastery_label: str = "暂无掌握度记录"
    evidence_strength: EvidenceStrength = "insufficient"
    wrong_items: list[EvidenceItem] = Field(default_factory=list)
    stuck_items: list[EvidenceItem] = Field(default_factory=list)
    mistake_items: list[EvidenceItem] = Field(default_factory=list)
    last_evidence_at: datetime | None = None
    run_ids: list[str] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)


class SectionRecommendation(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    action: NavigationAction
    stage: NavigationStage
    reason_code: str
    reason_text: str
    priority: float = Field(default=0, ge=0)
    estimated_minutes: int = Field(default=20, ge=1, le=120)
    can_verify: bool = False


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
    conclusion: str = ""
    recommendation: SectionRecommendation | None = None


class StudyCategoryCounts(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int = Field(default=0, ge=0)
    verified: int = Field(default=0, ge=0)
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


class EvidenceSource(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str
    label: str
    count: int = Field(default=0, ge=0)
    last_at: datetime | None = None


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
    average_mastery: float | None = Field(default=None, ge=0, le=5)
    mastery_sections: int = Field(default=0, ge=0)
    evidence_strength: EvidenceStrength = "insufficient"
    focus_items: list[str] = Field(default_factory=list)
    conclusion: str = ""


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
    route_version: str = "course-status-v2"


class NavigationRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    chapter_uid: str | None = Field(default=None, max_length=160)
    section_uid: str | None = Field(default=None, max_length=160)
    capability_id: str | None = Field(default=None, max_length=120)

    def target(self) -> tuple[str | None, str | None, str | None]:
        return self.chapter_uid, self.section_uid, self.capability_id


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
    evidence_changed: bool = False
    steps: list[StudyPlanStep] = Field(default_factory=list)
    progress: StudyPlanProgress = Field(default_factory=StudyPlanProgress)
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

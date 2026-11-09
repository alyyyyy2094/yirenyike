"""章节级只读汇总契约：章节、小节就绪、本人证据与单节任务序列。"""
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.learning_run import PositiveId
from app.schemas.learning_target import SectionOption, TargetReadiness

ChapterProgressStatus = Literal["not_started", "in_progress", "completed"]
ChapterVerificationStatus = Literal["not_available", "not_started", "learned", "verified"]
ChapterSequenceAction = Literal["continue", "start", "review"]
ChapterSequenceReason = Literal[
    "continue_active", "weak_evidence", "review_due",
    "history_without_verification", "verified", "learned", "not_started",
]


class ChapterSummaryRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    chapter: str = Field(min_length=1, max_length=120)
    minutes_per_session: int = Field(default=20, ge=10, le=120)


class CourseRouteRequest(BaseModel):
    """课程路线只读请求；chapter_uids 为空时汇总全部章，否则只汇总所选章。"""

    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    minutes_per_session: int = Field(default=20, ge=10, le=120)
    chapter_uids: list[str] = Field(default_factory=list, max_length=8)


class ChapterEvidence(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    mastery_degree: float = Field(default=0, ge=0, le=5)
    answered: int = Field(default=0, ge=0)
    correct: int = Field(default=0, ge=0)
    wrong_count: int = Field(default=0, ge=0)
    open_stuck: int = Field(default=0, ge=0)
    active_mistakes: int = Field(default=0, ge=0)
    review_total: int = Field(default=0, ge=0)
    review_due: int = Field(default=0, ge=0)
    plan_pending: int = Field(default=0, ge=0)
    runs_completed: int = Field(default=0, ge=0)
    runs_active: int = Field(default=0, ge=0)


class ChapterSectionProgress(BaseModel):
    """单节进展：任务状态与独立验证分开，不用“学过”冒充已验证。"""

    model_config = {"extra": "forbid", "strict": True}

    status: ChapterProgressStatus = "not_started"
    verification_status: ChapterVerificationStatus = "not_started"
    run_id: str | None = None
    run_status: str | None = None
    completion_mode: str | None = None
    independent_passed: int = Field(default=0, ge=0)
    required_checks: int = Field(default=0, ge=0)


class ChapterSequenceStep(BaseModel):
    """章节复习序列的一步；每一步仍是一个单小节任务。"""

    model_config = {"extra": "forbid", "strict": True}

    order: int = Field(ge=1)
    section_uid: str
    section_name: str
    capability_id: str | None = None
    action: ChapterSequenceAction
    reason: ChapterSequenceReason
    priority: float = Field(ge=0)
    progress: ChapterSectionProgress


class ChapterProgress(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    total: int = Field(default=0, ge=0)
    completed: int = Field(default=0, ge=0)
    in_progress: int = Field(default=0, ge=0)
    not_started: int = Field(default=0, ge=0)
    verified: int = Field(default=0, ge=0)


ChapterRouteStage = Literal["continue", "weak", "new", "verify"]


class ChapterRouteStep(BaseModel):
    """路线中的一步；仍对应一个 `node:<小节UID>` 单节任务。"""

    model_config = {"extra": "forbid", "strict": True}

    order: int = Field(ge=1)
    section_uid: str
    section_name: str
    capability_id: str | None = None
    action: ChapterSequenceAction
    reason: ChapterSequenceReason
    stage: ChapterRouteStage
    priority: float = Field(ge=0)
    estimated_minutes: int = Field(ge=1)
    can_verify: bool = False
    gaps: list[str] = Field(default_factory=list)
    progress: ChapterSectionProgress


class ChapterRoutePhase(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    phase_id: ChapterRouteStage
    title: str
    reason: str
    milestone: str
    total_minutes: int = Field(ge=0)
    steps: list[ChapterRouteStep] = Field(default_factory=list)


class ChapterRoute(BaseModel):
    """章节学习路线：阶段、时间估算与下一步；不生成跨节巨型任务。"""

    model_config = {"extra": "forbid", "strict": True}

    phases: list[ChapterRoutePhase] = Field(default_factory=list)
    total_minutes: int = Field(default=0, ge=0)
    estimated_sessions: int = Field(default=0, ge=0)
    minutes_per_session: int = Field(default=20, ge=10, le=120)
    next_step: ChapterRouteStep | None = None
    message: str = ""


class ChapterSectionSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    capability_id: str | None = None
    readiness: TargetReadiness
    evidence: ChapterEvidence
    priority: float = Field(ge=0)
    progress: ChapterSectionProgress = Field(default_factory=ChapterSectionProgress)


class ChapterSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "needs_clarification", "rejected"]
    message: str
    chapter_uid: str | None = None
    chapter_name: str | None = None
    sections: list[ChapterSectionSummary] = Field(default_factory=list)
    options: list[SectionOption] = Field(default_factory=list)
    progress: ChapterProgress = Field(default_factory=ChapterProgress)
    sequence: list[ChapterSequenceStep] = Field(default_factory=list)
    route: ChapterRoute | None = None
    next_section_uid: str | None = None


class CourseRouteLearner(BaseModel):
    """课程路线的确定性个人证据摘要；不是教学结论。"""

    model_config = {"extra": "forbid", "strict": True}

    total_sections: int = Field(default=0, ge=0)
    in_progress_sections: int = Field(default=0, ge=0)
    weak_sections: int = Field(default=0, ge=0)
    review_due_sections: int = Field(default=0, ge=0)
    verified_sections: int = Field(default=0, ge=0)


class CourseRouteNextStep(ChapterRouteStep):
    """全局下一步：在章节步骤上补充章节身份。"""

    chapter_uid: str
    chapter_name: str


class CourseRouteChapter(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    chapter_uid: str
    chapter_name: str
    progress: ChapterProgress = Field(default_factory=ChapterProgress)
    route: ChapterRoute
    message: str = ""


class CourseRoute(BaseModel):
    """整门课路线：章节自然序展示，下一步按阶段全局排序。"""

    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "rejected"]
    message: str
    course_id: int
    course_name: str
    chapters: list[CourseRouteChapter] = Field(default_factory=list)
    progress: ChapterProgress = Field(default_factory=ChapterProgress)
    learner: CourseRouteLearner = Field(default_factory=CourseRouteLearner)
    total_minutes: int = Field(default=0, ge=0)
    estimated_sessions: int = Field(default=0, ge=0)
    minutes_per_session: int = Field(default=20, ge=10, le=120)
    next_step: CourseRouteNextStep | None = None
    route_version: str = "course-route-v1"

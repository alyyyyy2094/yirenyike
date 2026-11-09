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
    next_section_uid: str | None = None

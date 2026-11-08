"""章节级只读汇总契约：章节、6 个小节的资源就绪与本人证据。"""
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.learning_run import PositiveId
from app.schemas.learning_target import SectionOption, TargetReadiness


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


class ChapterSectionSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    capability_id: str | None = None
    readiness: TargetReadiness
    evidence: ChapterEvidence
    priority: float = Field(ge=0)


class ChapterSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "needs_clarification", "rejected"]
    message: str
    chapter_uid: str | None = None
    chapter_name: str | None = None
    sections: list[ChapterSectionSummary] = Field(default_factory=list)
    options: list[SectionOption] = Field(default_factory=list)

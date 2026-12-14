"""小节级证据诊断契约：本人错题、卡点、错题共性、前置能力与受控来源。"""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.learning_chapter import ChapterEvidence, ChapterSectionProgress
from app.schemas.learning_run import PositiveId
from app.schemas.learning_target import TargetReadiness


class DiagnoseSectionRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    section_uid: Annotated[str, Field(min_length=1, max_length=160)]
    limit: Annotated[int, Field(ge=1, le=10)] = 5


class SectionRecentError(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    attempt_id: str
    activity_id: str
    mode: str
    question_description: str
    question_options: list[str] = Field(default_factory=list)
    student_answer: str
    correct_answer: str
    assisted: bool = False
    submitted_at: str | None = None
    explanation: str = ""
    method: str = ""
    source: dict = Field(default_factory=dict)


class SectionStuckPoint(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: int
    node_name: str | None = None
    description: str
    status: Literal["open", "resolved"]


class SectionMistakePattern(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: int
    node_name: str | None = None
    description: str
    suggestion: str
    status: Literal["active", "resolved"]


class SectionPrerequisite(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    node_uid: str | None = None
    node_name: str
    mastery_degree: float = Field(default=0, ge=0, le=5)
    answered: int = Field(default=0, ge=0)
    status: Literal["unseen", "weak", "developing", "mastered", "ambiguous"]
    relation: str = ""


class SectionSource(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    kind: Literal["textbook_chunk", "personal_material", "rule"]
    id: str
    title: str
    excerpt: str


class SectionTutoring(BaseModel):
    """受控讲解：只复述可见教材和已审核规则，不是自由生成或掌握度结论。"""

    model_config = {"extra": "forbid", "strict": True}

    summary: str
    method: str
    rule_explanation: str
    textbook_excerpt: str
    next_action: Literal["start_task", "review_rule", "practice_more", "verified"]
    sources: list[SectionSource] = Field(default_factory=list)


class SectionDiagnosis(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    status: Literal["resolved", "rejected"]
    message: str
    section_uid: str
    section_name: str
    capability_id: str | None = None
    readiness: TargetReadiness | None = None
    evidence: ChapterEvidence | None = None
    progress: ChapterSectionProgress | None = None
    priority: float = 0
    recent_errors: list[SectionRecentError] = Field(default_factory=list)
    stuck_points: list[SectionStuckPoint] = Field(default_factory=list)
    mistake_patterns: list[SectionMistakePattern] = Field(default_factory=list)
    prerequisites: list[SectionPrerequisite] = Field(default_factory=list)
    tutoring: SectionTutoring | None = None


class AskSectionRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    request_id: Annotated[str, Field(min_length=8, max_length=100, pattern=r"^\S+$")]
    course_id: PositiveId
    section_uid: Annotated[str, Field(min_length=1, max_length=160)]
    question: Annotated[str, Field(min_length=1, max_length=1000)]


class SectionAskCitation(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    source_id: str
    title: str
    kind: Literal["textbook", "personal", "rule"]
    excerpt: str


class SectionAskResult(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str
    status: Literal["completed", "failed", "pending", "deferred"]
    message: str
    question: str
    section_uid: str
    section_name: str
    answer: str = ""
    uncertainty: str = ""
    followup: str = ""
    citations: list[SectionAskCitation] = Field(default_factory=list)
    model: str | None = None
    remaining: int | None = Field(default=None, ge=0)
    error_code: str | None = None


class TutorSectionRequest(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    request_id: Annotated[str, Field(min_length=8, max_length=100, pattern=r"^\S+$")]
    course_id: PositiveId
    section_uid: Annotated[str, Field(min_length=1, max_length=160)]
    question: Annotated[str, Field(min_length=1, max_length=1000)]
    intent: Literal["question", "errors"] = "question"
    reply_to_id: Annotated[str, Field(min_length=8, max_length=100, pattern=r"^\S+$")] | None = None


class SectionTutoringErrorRef(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    index: int = Field(ge=1, le=3)
    attempt_id: str
    question: str
    student_answer: str
    correct_answer: str


class SectionTutoringTurn(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    id: str
    question: str
    intent: Literal["question", "errors"]
    answer: str
    focus: str = ""
    check_question: str = ""
    error_analysis: str = ""
    error_refs: list[SectionTutoringErrorRef] = Field(default_factory=list)
    uncertainty: str = ""
    followup: str = ""
    citations: list[SectionAskCitation] = Field(default_factory=list)
    created_at: str | None = None


class SectionTutoringResult(SectionTutoringTurn):
    status: Literal["completed", "failed", "pending", "deferred"]
    message: str
    section_uid: str
    section_name: str
    model: str | None = None
    remaining: int | None = Field(default=None, ge=0)
    reply_to_id: str | None = None
    error_code: str | None = None


class SectionTutoringHistory(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str
    section_name: str
    turns: list[SectionTutoringTurn] = Field(default_factory=list)
    remaining: int | None = Field(default=None, ge=0)


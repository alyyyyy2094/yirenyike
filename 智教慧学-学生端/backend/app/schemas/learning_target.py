"""通用目标解析的只读契约；不创建任务、不写资源、不调用模型。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.learning_run import PositiveId


class TargetBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ResolveTarget(TargetBody):
    course_id: PositiveId
    goal: Annotated[str, Field(max_length=400)] = ""
    object: Annotated[str, Field(max_length=120)] = ""
    action: Annotated[str, Field(max_length=200)] = ""
    constraints: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list, max_length=8)
    node_uid: Annotated[str, Field(min_length=1, max_length=160)] | None = None

    @model_validator(mode="after")
    def need_identity(self):
        if not (self.goal.strip() or self.object.strip() or self.node_uid):
            raise ValueError("至少提供目标文本、对象或节点 UID")
        return self


class TargetReadiness(TargetBody):
    can_study: bool
    can_practice: bool
    can_verify: bool
    # visible 为当前学生账号实际可见数量；total 为课程内来源总量。
    textbook_chunks: int = Field(ge=0)
    textbook_total: int = Field(default=0, ge=0)
    bank_questions: int = Field(ge=0)
    bank_total: int = Field(default=0, ge=0)
    practice_questions: int = Field(ge=0)
    practice_total: int = Field(default=0, ge=0)
    verification_rule: str | None = None
    planned_verification_rule: str | None = None
    gaps: list[str] = Field(default_factory=list)


class TargetLearner(TargetBody):
    """目标卡上的本人证据摘要；只读、不改变判分或掌握度。"""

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
    progress_status: Literal["not_started", "in_progress", "completed"] = "not_started"
    verification_status: Literal["not_available", "not_started", "learned", "verified"] = "not_started"
    reason: str = ""
    priority: float = Field(default=0, ge=0)


class TargetCandidate(TargetBody):
    capability_id: str | None = None
    capability_version: str | None = None
    node_uid: str
    node_name: str
    node_type: str | None = None
    section_uid: str | None = None
    section_name: str | None = None
    action: str = ""
    method: str = ""
    readiness: TargetReadiness
    learner: TargetLearner | None = None


class SectionOption(TargetBody):
    section_uid: str
    section_name: str


class TargetResolution(TargetBody):
    status: Literal["resolved", "needs_clarification", "unsupported_capability", "needs_resources", "rejected"]
    message: str
    candidates: list[TargetCandidate] = Field(default_factory=list)
    section_options: list[SectionOption] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    near_miss: list[str] = Field(default_factory=list)

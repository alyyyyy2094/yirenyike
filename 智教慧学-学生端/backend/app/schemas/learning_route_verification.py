"""学生主动核验试点请求与响应。"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_course_status import StudyPlanRead

VerificationStatus = Literal["open", "passed", "failed", "assisted", "exited", "stale"]


class RouteVerificationIssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    request_id: str = Field(min_length=1, max_length=100)
    step_id: int = Field(ge=1)


class RouteVerificationHintRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    request_id: str = Field(min_length=1, max_length=100)


class RouteVerificationSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    request_id: str = Field(min_length=1, max_length=100)
    answer: str = Field(default="", max_length=2000)
    used_hint: bool = False
    exited: bool = False


class RouteVerificationQuestionOption(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str
    label: str


class RouteVerificationQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    verification_id: str
    plan_id: int
    plan_version: int
    step_id: int
    section_uid: str
    section_name: str
    method: str | None = None
    method_label: str
    basis: str
    scope: str
    prompt: str
    options: list[RouteVerificationQuestionOption] = Field(default_factory=list)
    allow_free_text: bool = True
    hint_available: bool = True
    expires_at: datetime | None = None
    completion_standard: str
    note: str = "这是一道短核验，不计入掌握度；正式完成标准仍按原路线执行。"


class RouteVerificationHint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    verification_id: str
    hint: str
    hinted: bool = True


class RouteVerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    verification_id: str
    status: VerificationStatus
    correct: bool | None = None
    independent: bool = False
    message: str
    basis: str
    completion_standard: str
    meets_original_standard: bool = False
    verified_forms: list[str] = Field(default_factory=list)
    remaining_forms: int = Field(default=0, ge=0)
    evidence_ref: str
    explanation: str = ""
    adjustment: StudyPlanRead | None = None


class RouteVerificationListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int
    plan_id: int
    items: list[RouteVerificationResult] = Field(default_factory=list)
    total: int = 0

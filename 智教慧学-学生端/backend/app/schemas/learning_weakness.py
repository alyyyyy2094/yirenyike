"""只读弱点画像：从现有课程学情投影 active/pending/resolved 弱点。

不建第二套掌握度，不写学习账本；`active` 是观察，`resolved` 必须有独立
验证依据。画像保留证据引用，便于学生和后续 Agent 回查。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.learning_agent_contracts import (
    WeaknessConfidence,
    WeaknessEvidenceSummary,
    WeaknessSeverity,
    WeaknessStatus,
)

PROFILE_VERSION = "weakness-profile/1.0.0"


class WeaknessItem(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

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


class StrengthItem(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    strength_id: str = Field(min_length=1, max_length=80)
    scope: Literal["section", "method", "node"] = "section"
    claim: str = Field(min_length=1, max_length=300)
    section_uid: str = Field(min_length=1, max_length=160)
    section_name: str = Field(min_length=1, max_length=255)
    method: str | None = Field(default=None, max_length=40)
    method_label: str | None = Field(default=None, max_length=80)
    node_name: str | None = Field(default=None, max_length=160)
    evidence_refs: list[str] = Field(default_factory=list, max_length=16)
    evidence: WeaknessEvidenceSummary = Field(default_factory=WeaknessEvidenceSummary)


class UnknownArea(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    section_uid: str = Field(min_length=1, max_length=160)
    section_name: str = Field(min_length=1, max_length=255)
    method: str | None = Field(default=None, max_length=40)
    method_label: str | None = Field(default=None, max_length=80)
    reason: str = Field(default="尚无本人记录", max_length=160)


class TeachingNote(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    note_id: str = Field(min_length=1, max_length=80)
    section_uid: str = Field(min_length=1, max_length=160)
    section_name: str = Field(min_length=1, max_length=255)
    method: str | None = Field(default=None, max_length=40)
    note: str = Field(min_length=1, max_length=300)
    source: Literal["checkpoint_feedback", "mistake_pattern", "stuck_point", "review_due"] = "checkpoint_feedback"
    evidence_ref: str = Field(default="", max_length=160)


class WeaknessSummary(BaseModel):
    model_config = {"extra": "forbid", "strict": True}

    active: int = Field(default=0, ge=0)
    pending: int = Field(default=0, ge=0)
    resolved: int = Field(default=0, ge=0)
    strengths: int = Field(default=0, ge=0)
    unknowns: int = Field(default=0, ge=0)
    high_severity: int = Field(default=0, ge=0)


class WeaknessProfile(BaseModel):
    """整课弱点画像；只读，不能作为掌握度或成绩结论。"""

    model_config = {"extra": "forbid", "strict": True}

    schema_version: Literal[PROFILE_VERSION] = PROFILE_VERSION
    status: Literal["resolved", "rejected"] = "resolved"
    message: str = ""
    course_id: int
    captured_at: datetime
    evidence_version: str
    window_days: int = Field(default=30, ge=1, le=365)
    personalization_enabled: bool = True
    summary: WeaknessSummary = Field(default_factory=WeaknessSummary)
    weaknesses: list[WeaknessItem] = Field(default_factory=list, max_length=120)
    strengths: list[StrengthItem] = Field(default_factory=list, max_length=120)
    unknowns: list[UnknownArea] = Field(default_factory=list, max_length=120)
    teaching_notes: list[TeachingNote] = Field(default_factory=list, max_length=40)
    note: str = "只读弱点画像；active/pending 是观察，resolved 以独立验证为准；同节可同时有小节、方法和知识点视角。"

"""学习记忆、证据与掌握度读取的响应模型。

这些端点只读本人课程记忆、证据和掌握度，不推断未记录为不会，也不写掌握度或复习
账本。嵌套证据列表已显式建模；记忆覆盖率和进度摘要保持稳定外层。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning import (MasteryNodeState, StudentCourseMasteryResponse,
                                  StudentKnowledgeMasteryResponse)


class MemoryAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail_key: str
    label: str
    method: str
    section_code: str
    micro_topic_id: str
    description: str


class MemoryAnchorRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    note: str
    items: list[MemoryAnchor] = Field(default_factory=list)


class MemoryCoverageBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    label: str
    registered: int
    covered: int
    active: int


class MemoryCoverageItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail_key: str
    label: str
    method: str
    section_code: str
    covered: bool
    active_count: int
    last_updated: str | None = None


class MemoryCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    registry_version: str
    registered: int
    covered: int
    ratio: float
    active_nodes: int
    by_method: list[MemoryCoverageBucket] = Field(default_factory=list)
    items: list[MemoryCoverageItem] = Field(default_factory=list)
    boundary: str


class MemoryNodeRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    node_type: Literal["evidence", "fact", "abstract"]
    claim: str
    source_ref: str
    confidence: Literal["low", "medium", "high"]
    anchor_level: Literal["course", "section", "method", "checkpoint", "micro_topic", "node"] | None = None
    section_uid: str | None = None
    method: str | None = None
    detail_key: str | None = None
    node_uid: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    status: Literal["active", "superseded", "deleted"]
    supersedes_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MemoryNodeList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    items: list[MemoryNodeRead] = Field(default_factory=list)
    total: int


class MasteryPendingReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    effects: dict[str, str] = Field(default_factory=dict)


class MasteryExerciseEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: int
    question_id: int
    correct: bool | None = None
    score: float | None = None
    difficulty: int | None = None
    assisted: bool | None = None
    first_recorded_at: datetime | None = None


class MasteryTaskAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt_id: str
    run_id: str
    mode: str
    status: str
    correct: bool | None = None
    score: float | None = None
    assisted: bool
    submitted_at: datetime | None = None
    effects: dict[str, str] = Field(default_factory=dict)


class MasteryOperationAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: int
    question_id: int
    correct: bool
    retried: bool
    created_at: datetime | None = None


class MasteryEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    kg_id: int
    node_uid: str
    node_name: str
    mastery: MasteryNodeState | None = None
    answered_question_coverage: int
    independent_passes: int
    review_count: int
    last_evidence_at: datetime | None = None
    verification_scopes: list[str] = Field(default_factory=list)
    pending_receipts: list[MasteryPendingReceipt] = Field(default_factory=list)
    limit_per_source: int
    exercises: list[MasteryExerciseEvidence] = Field(default_factory=list)
    task_attempts: list[MasteryTaskAttempt] = Field(default_factory=list)
    operation_attempts: list[MasteryOperationAttempt] = Field(default_factory=list)


class LearningProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_mastery: list[StudentCourseMasteryResponse] = Field(default_factory=list)
    knowledge_mastery: list[StudentKnowledgeMasteryResponse] = Field(default_factory=list)

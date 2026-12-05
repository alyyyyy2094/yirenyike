"""学习记忆与策略归因的只读响应模型。

记忆和归因只做本人课程内的只读汇总；不写掌握度、不创建任务、不把相关性写成
因果。动态教学目标/证据仍保留为受控字典，稳定计数和分桶显式建模。
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_evidence_out import MemoryNodeRead
from app.schemas.learning_personalization import LearnerStrategyAttempt


class MemoryPlanNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    revision: int | None = None
    capability: str
    status: str
    goal: str
    strategy: str


class MemoryExecutionNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    revision: int | None = None
    type: str
    status: str
    source_refs: list[str] = Field(default_factory=list)
    summary: str


class LearningMemorySession(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_count: int
    capabilities: dict[str, int] = Field(default_factory=dict)
    recent_goals: list[str] = Field(default_factory=list)
    failed_turns: int
    plan_nodes: list[MemoryPlanNode] = Field(default_factory=list)
    execution_nodes: list[MemoryExecutionNode] = Field(default_factory=list)
    note: str


class LearningMemoryProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weak_concepts: list[str] = Field(default_factory=list)
    teaching_notes: list[str] = Field(default_factory=list)
    source: str
    read_only: bool


class LearningMemoryRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    conversation_count: int
    lifecycle_nodes: list[MemoryNodeRead] = Field(default_factory=list)
    lifecycle_available: bool
    session: LearningMemorySession
    profile: LearningMemoryProfile
    boundary: str


class StrategyAttemptList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    items: list[LearnerStrategyAttempt] = Field(default_factory=list)
    total: int


class StrategyBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: str
    attempts: int
    independent_correct: int
    assisted_correct: int
    incorrect: int
    hint_requested: int
    avg_hint_rung: float
    independent_rate: float | None = None


class StrategyAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    sample_size: int
    by_strategy: list[StrategyBucket] = Field(default_factory=list)
    note: str


class StrategyLongTermBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strategy: str
    attempts: int
    followup_attempts: int
    followup_correct: int
    independent_followup_correct: int
    retention_reviews: int
    retention_good: int
    followup_accuracy: float | None = None
    independent_followup_rate: float | None = None
    retention_rate: float | None = None


class StrategyLongTermAttribution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int
    window_days: int
    sample_size: int
    by_strategy: list[StrategyLongTermBucket] = Field(default_factory=list)
    note: str

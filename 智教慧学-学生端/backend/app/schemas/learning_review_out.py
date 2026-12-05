"""学习回看、诊断、讲解与示例解析的只读响应模型。

这些端点只返回本人已保存的回执、诊断或受控讲解，不改变任务、评分或复习状态。
辅导对话和活动回看的嵌套内容仍在演进，因此只固定外层字段，动态载荷保留为字典。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_run_out import LearningRunReceipt


class CoachingEvidence(BaseModel):
    """错题回执对照的检查点证据；不同题型保留可扩展字段。"""

    model_config = ConfigDict(extra="allow")

    resource_id: str
    version: str
    question: str
    selected: list[str] = Field(default_factory=list)
    position: int | None = None
    method: str
    checkpoint: str | None = None
    observation: str | None = None


class CoachingPreviewOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str
    text: str


class CoachingPreview(BaseModel):
    model_config = ConfigDict(extra="allow")

    question: str
    options: list[CoachingPreviewOption] = Field(default_factory=list)


class CoachingRepair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    correct: bool | None = None


class CoachingTurnRead(BaseModel):
    """`GET /runs/{id}/workspace-coaching` 的单条对话。"""

    model_config = ConfigDict(extra="allow")

    id: str
    attempt_id: str
    message: str
    created_at: str
    reply: str
    focus: Literal["receipt", "preview"]
    evidence: CoachingEvidence
    repair: CoachingRepair | None = None
    preview: CoachingPreview | None = None
    proposal: Literal["retry_practice"] | None = None


class CoachingTurnList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turns: list[CoachingTurnRead] = Field(default_factory=list)


class ActivityReviewRead(BaseModel):
    """`GET /activities/{id}/review`：阅读回看或已提交作答回执。"""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["reading", "answer"]
    content: dict[str, Any] | None = None
    receipt: LearningRunReceipt | None = None
    student_answer: str | None = None
    correct_answer: str | None = None
    explanation: str | None = None
    notice: str | None = None


class AttemptExplanationRead(BaseModel):
    """`POST /attempts/{id}/explain` 的受控规则讲解；不调用模型。"""

    model_config = ConfigDict(extra="forbid")

    attempt_id: str
    activity_id: str
    explanation: str
    hint: str
    method: str
    source: dict[str, Any] = Field(default_factory=dict)

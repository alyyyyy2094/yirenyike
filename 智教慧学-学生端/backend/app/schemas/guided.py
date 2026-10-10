"""统一引导请求；客户端不能提供题库身份或判分证据。"""
from typing import Literal
from pydantic import BaseModel, Field, PositiveInt, model_validator


class GuidedHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class GuidedRequest(BaseModel):
    question_id: PositiveInt = Field(strict=True)
    level: int = Field(default=1, ge=1, le=3, strict=True)
    unveil: bool = Field(default=False, strict=True)
    repeat: bool = Field(default=False, strict=True)
    student_answer: str | None = Field(default=None, max_length=2000)
    history: list[GuidedHistoryItem] = Field(default_factory=list, max_length=12)
    source_document_ids: list[PositiveInt] = Field(default_factory=list, max_length=10)

    @model_validator(mode="before")
    @classmethod
    def reject_retired_contract(cls, value):
        if isinstance(value, dict) and set(value) & {"action", "stage", "hint_level", "attempt"}:
            raise ValueError("旧引导动作契约已停用，请使用level/unveil/repeat")
        return value

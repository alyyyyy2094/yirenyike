"""EP-4 错误做法候选匹配与确认反馈契约。"""
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_run import PositiveId


class MisconceptionMatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    method: Optional[str] = Field(default=None, max_length=32)
    kg_node_uid: Optional[str] = Field(default=None, max_length=36)
    kg_node_name: Optional[str] = Field(default=None, max_length=128)
    observation: Any = None


class MisconceptionCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rule_id: str
    method: str
    kg_node_uid: Optional[str] = None
    kg_node_name: Optional[str] = None
    title: str
    kind: Literal["simulate", "misconception"]
    guess: str
    wrong_behavior: str
    observable: str
    support: str
    refutation: str
    probe: str
    source: str
    simulation: Optional[dict[str, Any] | None] = None
    basis: dict[str, Any] = Field(default_factory=dict)


class MisconceptionMatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["candidates", "none"]
    message: str
    candidates: list[MisconceptionCandidate] = Field(default_factory=list, max_length=3)


class MisconceptionFeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    course_id: Optional[PositiveId] = None
    kg_id: Optional[PositiveId] = None
    kg_node_uid: Optional[str] = Field(default=None, max_length=36)
    kg_node_name: Optional[str] = Field(default=None, max_length=128)
    method: Optional[str] = Field(default=None, max_length=32)
    rule_ids: list[str] = Field(default_factory=list, max_length=3)
    choice: Literal["confirmed", "rejected", "other"]
    own_words: Optional[str] = Field(default=None, max_length=500)
    client_event_id: Optional[str] = Field(default=None, max_length=64)


class MisconceptionFeedbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    recorded: bool
    choice: Literal["confirmed", "rejected", "other"]
    rule_ids: list[str] = Field(default_factory=list)
    own_words_saved: bool = False
    message: str = ""

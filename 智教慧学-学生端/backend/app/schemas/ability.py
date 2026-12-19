"""五格能力读接口与能力核验请求/响应模型（EP-3）。"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_run import PositiveId

DimensionId = Literal["remember", "understand", "operate", "transfer", "explain"]
AbilityStatus = Literal["unseen", "helped", "just_learned", "steady"]


class AbilityDimensionOut(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: DimensionId
    label: str
    description: str = ""


class AbilityMasteryItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Optional[int] = None
    course_id: int
    kg_id: Optional[int] = None
    kg_node_uid: str
    kg_node_name: Optional[str] = None
    dimension: DimensionId
    dimension_label: str
    status: AbilityStatus
    status_label: str
    evidence_count: int = Field(default=0, ge=0)
    independent_count: int = Field(default=0, ge=0)
    helped_count: int = Field(default=0, ge=0)
    last_evidence_at: datetime | None = None
    last_independent_at: datetime | None = None
    basis: str = ""


class AbilityProfileSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    total_items: int = Field(default=0, ge=0)
    by_status: dict[str, int] = Field(default_factory=dict)
    by_dimension: dict[str, int] = Field(default_factory=dict)


class AbilityProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    items: list[AbilityMasteryItem] = Field(default_factory=list)
    summary: AbilityProfileSummary = Field(default_factory=AbilityProfileSummary)
    dimensions: list[AbilityDimensionOut] = Field(default_factory=list)


class AbilityCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    course_id: PositiveId
    kg_id: Optional[PositiveId] = None
    kg_node_uid: str = Field(min_length=1, max_length=36)
    kg_node_name: Optional[str] = Field(default=None, max_length=128)
    dimension: DimensionId
    # remember：不看选项/书先自己回忆的关键结论文本 + 一道小题确认 + 是否看过答案
    recalled_text: Optional[str] = Field(default=None, max_length=500)
    small_question_correct: bool = False
    saw_answer: bool = False
    # explain：不看资料讲一遍 + 现有 Agent 追问 1～2 句；未接上追问不伪造独立通过
    explained_text: Optional[str] = Field(default=None, max_length=500)
    explained_without_reference: bool = False
    follow_up_available: bool = False
    follow_up_answered: bool = False
    used_reference: bool = False


class AbilityCheckResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dimension: DimensionId
    recorded: Literal["independent", "helped", "practiced", "ignored"]
    independent: bool = False
    status: Optional[AbilityStatus] = None
    reason: str = ""
    matched_key_points: list[str] = Field(default_factory=list)
    missing_key_points: list[str] = Field(default_factory=list)

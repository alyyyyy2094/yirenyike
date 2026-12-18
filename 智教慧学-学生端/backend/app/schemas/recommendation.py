"""非LLM推荐契约：练习前只返回题干，理由来自现有学习记录。"""
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class RecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: PositiveInt
    # 由页面保存本次已展示题目，后端不另建推荐账本。
    exclude_question_ids: list[PositiveInt] = Field(default_factory=list, max_length=100)


class RecommendedQuestion(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    question_id: int
    question_description: str
    question_options: Any = None
    question_type: str
    question_difficulty: int
    course_id: int
    kg_id: int | None = None
    kg_node_name: str | None = None
    kg_node_uid: str | None = None


class RecommendationEvidence(BaseModel):
    mastery: float | None = None
    answered_count: int = 0
    current_wrong_question_count: int = 0


class RecommendationResponse(BaseModel):
    course_id: int
    status: Literal["ready", "empty", "exhausted"]
    mode: Literal["new", "retry", "none"]
    reason_code: Literal["weak_new", "mistake_new", "new_question", "wrong_retry", "skipped_retry",
                         "no_questions", "all_excluded", "completed"]
    reason: str
    question: RecommendedQuestion | None = None
    evidence: RecommendationEvidence = Field(default_factory=RecommendationEvidence)

"""P1 巩固闭环 Pydantic 请求/响应模型 — 卡点本 / SM-2 复习 / 偏好"""
from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------- 卡点本 ----------------

from app.schemas.stuck_point import (StuckPointCreate, StuckPointPatch as StuckPointUpdate,
                                    StuckPointResponse as StuckPointItem)


class StuckPointRedo(BaseModel):
    """卡点重做练习：该知识点下的题目 id 列表（前端带 idList 进练习面板）。"""
    kg_node_name: Optional[str]
    question_ids: list[int]
    total: int


# ---------------- SM-2 复习队列 ----------------

class ReviewItemOut(BaseModel):
    id: int
    target_type: str
    question_id: Optional[int]
    kg_node_name: Optional[str]
    question_stem: Optional[str] = None
    # 概念闪卡内容快照（target_type='card' 时有值）：图谱描述 / 教材章节路径 / 教材文件名
    card_meta: Optional[dict] = None
    interval_days: int
    reps: int
    ease_factor: float
    due_date: datetime
    last_result: Optional[str]
    overdue_days: int = 0

    class Config:
        from_attributes = True


class ReviewDueResponse(BaseModel):
    items: list[ReviewItemOut]
    total: int


class ReviewForecastDay(BaseModel):
    date: str
    count: int


class ReviewCardGenerateRequest(BaseModel):
    """知识点闪卡批量生成（确认制之外的确定性组卡：模板组装零 LLM）。

    kg_node_names 单次上限 10（超出截断并在响应 omitted 明牌）；
    graph_name 用于节点存在性校验（ai 图数据）与教材切片出处定位。
    """
    kg_node_names: list[str] = Field(min_length=1, max_length=20)
    graph_name: Optional[str] = Field(default=None, max_length=128)


class CardSkipItem(BaseModel):
    kg_node_name: str
    reason: Literal["not_in_graph", "exists", "identity_conflict", "ambiguous_or_missing_node"]


class ReviewCardGenerateResponse(BaseModel):
    created: list[str]
    skipped: list[CardSkipItem]
    omitted: int = 0


class ReviewGradeRequest(BaseModel):
    rating: Literal["forget", "hard", "good"]
    expected_due_date: datetime | None = None


class ReviewRecallAnswer(BaseModel):
    attempt_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    answer: str = Field(min_length=1, max_length=500)


class ReviewRecallFocus(BaseModel):
    requested: str | None = None
    actual: str
    matched: bool


class ReviewRecallQuestion(BaseModel):
    attempt_id: str
    question: str
    options: dict[str, str]
    answer_fields: list[str] | None = None
    field_input: str | None = None
    focus: ReviewRecallFocus | None = None


class ReviewRecallReceipt(BaseModel):
    attempt_id: str
    answer: str
    correct: bool
    expected: str
    explanation: str
    due_date: datetime
    focus: ReviewRecallFocus | None = None
    diagnostic_skill: str | None = None
    course_id: int | None = None


# ---------------- 偏好设置 ----------------

class PreferenceOut(BaseModel):
    exam_date: Optional[datetime]
    goal: Optional[str]
    explanation_style: str
    strictness: str
    answer_policy: Literal["full", "hints_only"] = "full"
    examples_first: bool = False
    pace: Literal["slow", "normal", "fast"] = "normal"
    personalization: bool
    process_recording_enabled: bool = True

    class Config:
        from_attributes = True


class PreferenceUpdate(BaseModel):
    exam_date: Optional[datetime] = None
    goal: Optional[str] = Field(default=None, max_length=255)
    explanation_style: Optional[Literal["neutral", "example", "exam"]] = None
    strictness: Optional[Literal["direct", "socratic"]] = None
    answer_policy: Optional[Literal["full", "hints_only"]] = None
    examples_first: Optional[bool] = None
    pace: Optional[Literal["slow", "normal", "fast"]] = None
    personalization: Optional[bool] = None
    process_recording_enabled: Optional[bool] = None

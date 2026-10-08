"""P1 巩固闭环 Pydantic 请求/响应模型 — 卡点本 / SM-2 复习 / 偏好"""
from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


# ---------------- 卡点本 ----------------

class StuckPointCreate(BaseModel):
    kg_node_name: Optional[str] = Field(default=None, max_length=128)
    kg_id: Optional[int] = None
    description: str = Field(min_length=1, max_length=2000)
    evidence: Optional[str] = Field(default=None, max_length=2000)
    source: Literal["chat", "review"] = "chat"


class StuckPointUpdate(BaseModel):
    status: Optional[Literal["open", "resolved"]] = None
    description: Optional[str] = Field(default=None, min_length=1, max_length=2000)


class StuckPointItem(BaseModel):
    id: int
    kg_node_name: Optional[str]
    kg_id: Optional[int]
    description: str
    evidence: Optional[str]
    status: str
    source: str
    created_at: datetime

    class Config:
        from_attributes = True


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


class ReviewGradeRequest(BaseModel):
    rating: Literal["forget", "hard", "good"]


# ---------------- 偏好设置 ----------------

class PreferenceOut(BaseModel):
    exam_date: Optional[datetime]
    goal: Optional[str]
    explanation_style: str
    strictness: str
    personalization: bool

    class Config:
        from_attributes = True


class PreferenceUpdate(BaseModel):
    exam_date: Optional[datetime] = None
    goal: Optional[str] = Field(default=None, max_length=255)
    explanation_style: Optional[Literal["neutral", "example", "exam"]] = None
    strictness: Optional[Literal["direct", "socratic"]] = None
    personalization: Optional[bool] = None

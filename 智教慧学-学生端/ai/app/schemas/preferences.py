"""后端按登录身份注入的偏好上下文，不参与判分或掌握度计算。"""
from datetime import date
from typing import Literal
from pydantic import BaseModel, Field


class ChatPreferences(BaseModel):
    explanation_style: Literal['neutral', 'example', 'exam'] = 'neutral'
    strictness: Literal['direct', 'socratic'] = 'direct'


class PlanPreferences(BaseModel):
    exam_date: date | None = None
    goal: str | None = Field(default=None, max_length=255)

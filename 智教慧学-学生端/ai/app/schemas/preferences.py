"""后端按登录身份注入的偏好上下文，不参与判分或掌握度计算。"""
from typing import Literal
from pydantic import BaseModel


class ChatPreferences(BaseModel):
    explanation_style: Literal['neutral', 'example', 'exam'] = 'neutral'
    strictness: Literal['direct', 'socratic'] = 'direct'

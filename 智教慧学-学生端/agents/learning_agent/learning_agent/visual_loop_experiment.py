"""W14 默认关闭的实验反馈端点助手；纯函数、零模型、零网络、零文件写入。"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from .visual_agent_loop import build_loop_feedback, validate_loop_feedback


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class LoopFeedbackRequest(Strict):
    student_id: str = Field(pattern=r"^[0-9]{1,20}$")
    attempts: JsonValue = None
    observation: JsonValue = None
    budget: JsonValue = None


def run_loop_feedback(payload: LoopFeedbackRequest) -> dict:
    feedback = build_loop_feedback(payload.attempts, payload.observation, payload.budget)
    validate_loop_feedback(feedback)
    return feedback

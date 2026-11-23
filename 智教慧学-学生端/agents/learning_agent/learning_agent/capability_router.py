"""Capability 轻量路由：只返回结构化能力 ID，不执行教学动作。"""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .llm_planning import DeepSeekTransport
from .prompts import prompt_system

CAPABILITY_IDS = ("tutor", "practice", "demo", "diagnose", "plan", "review", "task")


class RouteCapabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(pattern=r"^[0-9]{1,20}$")
    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    course_id: int = Field(gt=0)
    message: str = Field(min_length=1, max_length=4000)
    current: str | None = Field(default=None, max_length=32)
    has_task: bool = False


class CapabilityRouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    capability: Literal["tutor", "practice", "demo", "diagnose", "plan", "review", "task"]
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(default="", max_length=300)
    needs_clarification: bool = False

    @field_validator("reason", mode="before")
    @classmethod
    def none_to_text(cls, value):
        return "" if value is None else value


async def decide_capability_route(settings, inputs: RouteCapabilityInput, transport=None) -> dict:
    payload = inputs.model_dump(exclude={"student_id"})
    raw = await (transport or DeepSeekTransport(settings)).complete([
        {"role": "system", "content": prompt_system("router")},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ])
    text = (raw.content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3].rstrip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("路由模型没有返回 JSON") from None
        data = json.loads(text[start:end + 1])
    decision = CapabilityRouteDecision.model_validate(data)
    return {
        "capability": decision.capability,
        "confidence": decision.confidence,
        "reason": decision.reason,
        "needs_clarification": decision.needs_clarification,
        "prompt_tokens": raw.prompt_tokens,
        "completion_tokens": raw.completion_tokens,
    }

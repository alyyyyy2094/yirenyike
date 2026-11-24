"""Capability 轻量路由：只返回结构化能力 ID，不执行教学动作。"""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .llm_planning import DeepSeekTransport
from .prompts import prompt_system

CAPABILITY_IDS = ("tutor", "practice", "demo", "diagnose", "plan", "review", "task")
CapabilityId = Literal["tutor", "practice", "demo", "diagnose", "plan", "review", "task"]


class RouteCapabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(pattern=r"^[0-9]{1,20}$")
    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    course_id: int = Field(gt=0)
    message: str = Field(min_length=1, max_length=4000)
    current: str | None = Field(default=None, max_length=32)
    has_task: bool = False
    history: list[str] = Field(default_factory=list, max_length=8)
    current_example: dict | None = None


class TeachingAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability: CapabilityId
    instruction: str = Field(min_length=1, max_length=1200)
    reuse_example: bool = False
    start: str | None = Field(default=None, max_length=1)
    directed: bool | None = None
    method: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9_]+$")
    hints_only: bool | None = None


class CapabilityRouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    capability: CapabilityId
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(default="", max_length=300)
    needs_clarification: bool = False
    clarification: str = Field(default="", max_length=300)
    actions: list[TeachingAction] = Field(default_factory=list, max_length=6)
    hints_only: bool = False

    @field_validator("reason", "clarification", mode="before")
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
        "clarification": decision.clarification,
        "actions": [action.model_dump(mode="json") for action in decision.actions],
        "hints_only": decision.hints_only,
        "prompt_tokens": raw.prompt_tokens,
        "completion_tokens": raw.completion_tokens,
    }

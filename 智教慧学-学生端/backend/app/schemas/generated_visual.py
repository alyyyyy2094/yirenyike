"""互动图示生成请求与响应契约。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.teaching_runtime import RuntimeTurnSnapshot


class GenerateRuntimeVisualRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["auto", "explicit", "manual"] = "auto"
    request_id: str | None = Field(default=None, min_length=1, max_length=100)
    selected_text: str | None = Field(default=None, max_length=4000)
    anchor_quote: str | None = Field(default=None, max_length=4000)


class RuntimeVisualGenerationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["generated", "skipped", "failed"]
    reason: str | None = Field(default=None, max_length=300)
    snapshot: RuntimeTurnSnapshot | None = None

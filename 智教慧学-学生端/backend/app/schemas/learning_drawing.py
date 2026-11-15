"""对话绘图请求与结果；只返回确定性演算，不写学习账本。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class ResolveDrawing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    run_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None = None
    activity_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None = None


class DrawingTargetResult(BaseModel):
    vertex: str
    event: Literal["enqueue", "dequeue"]
    occurrence: int


class ResolveDrawingResult(BaseModel):
    status: Literal["ok", "clarify", "rejected"]
    reply: str = ""
    clarification: str = ""
    target: DrawingTargetResult | None = None
    description: str = ""
    graph: dict | None = None
    steps: list[dict] = Field(default_factory=list)
    target_index: int | None = None

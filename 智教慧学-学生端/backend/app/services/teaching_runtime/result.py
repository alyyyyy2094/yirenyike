"""统一运行时结果 envelope：能力、状态、文本、产物、来源、用量和轨迹引用。

字段先按 Capability 计划落地；不替换 P3 事件或 P5 效果账本，只把同一回合的
公开结果收口成 API/前端/测试可一致读取的结构。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.teaching_runtime.capabilities import get_capability


class RuntimeUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_calls: int = Field(default=0, ge=0)
    route_calls: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    expert_calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    tokens: int = Field(default=0, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)
    wall_ms: int = Field(default=0, ge=0)


class RuntimeTraceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str
    label: str
    status: str = "done"
    duration_ms: int | None = Field(default=None, ge=0)
    summary: str = Field(default="", max_length=300)
    tool: str | None = None
    source_count: int = Field(default=0, ge=0)


class RuntimeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability_id: str = "tutor"
    capability_label: str = "讲解"
    status: Literal["finished", "waiting", "failed", "cancelled"] = "finished"
    response_text: str = ""
    artifacts: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    render_hints: dict[str, Any] = Field(default_factory=dict)
    usage: RuntimeUsage = Field(default_factory=RuntimeUsage)
    error: dict[str, Any] | None = None
    trace: list[RuntimeTraceEntry] = Field(default_factory=list)
    trace_ref: str | None = None


def usage_from_budget(budget: dict[str, Any] | None, *, wall_ms: int = 0) -> RuntimeUsage:
    data = dict(budget or {})
    return RuntimeUsage(
        model_calls=int(data.get("model_calls") or 0),
        route_calls=int(data.get("route_calls") or 0),
        tool_calls=int(data.get("tool_calls") or 0),
        expert_calls=int(data.get("expert_calls") or 0),
        prompt_tokens=int(data.get("prompt_tokens") or 0),
        completion_tokens=int(data.get("completion_tokens") or 0),
        tokens=int(data.get("tokens") or 0),
        cost_usd=data.get("cost_usd"),
        wall_ms=max(0, int(data.get("wall_ms") or wall_ms or 0)),
    )


def render_hints_for(artifacts: list[dict[str, Any]]) -> dict[str, Any]:
    types = {str(item.get("type") or "") for item in artifacts if isinstance(item, dict)}
    hints = {"primary": "text"}
    if types & {"simulate_example", "method_demo", "demonstrate_method", "demonstrate_process"}:
        hints["primary"] = "visual"
        hints["visual"] = True
    if types & {"practice_question", "practice_feedback"}:
        hints["practice"] = True
    if types & {"diagnosis_report"}:
        hints["report"] = True
    if types & {"formal_effect"}:
        hints["receipt"] = True
    hints["capability"] = True
    return hints


def build_result(
    *, capability: str, status: str, text: str,
    artifacts: list[dict[str, Any]], budget: dict[str, Any] | None,
    error: dict[str, Any] | None = None,
    trace: list[dict[str, Any]] | None = None,
    trace_ref: str | None = None,
) -> RuntimeResult:
    try:
        spec = get_capability(capability)
        capability_id, label = spec.id, spec.label
    except Exception:
        capability_id, label = "tutor", "讲解"
    sources = sorted({
        str(ref) for item in artifacts if isinstance(item, dict)
        for ref in (item.get("source_refs") or [])
    })
    return RuntimeResult(
        capability_id=capability_id, capability_label=label,
        status=status if status in {"finished", "waiting", "failed", "cancelled"} else "finished",
        response_text=text[:8000], artifacts=artifacts, sources=sources[:32],
        render_hints=render_hints_for(artifacts),
        usage=usage_from_budget(budget),
        error=error or None,
        trace=[RuntimeTraceEntry.model_validate(item) for item in (trace or [])],
        trace_ref=trace_ref,
    )


def merge_result(turn_result: dict[str, Any] | None, envelope: RuntimeResult) -> dict[str, Any]:
    """保留既有字段（text/artifacts/formal_effect），同时写入统一 envelope。"""
    base = dict(turn_result or {})
    data = envelope.model_dump(mode="json")
    existing_hints = base.get("render_hints") if isinstance(base.get("render_hints"), dict) else {}
    hints = dict(data["render_hints"])
    for key in ("lesson", "text_only", "generated_visual_enabled", "generated_visual_auto_enabled"):
        if key in existing_hints:
            hints[key] = existing_hints[key]
    return {
        **base,
        "text": base.get("text") or envelope.response_text,
        "capability": data["capability_id"],
        "capability_label": data["capability_label"],
        "status": data["status"],
        "response_text": data["response_text"],
        "sources": data["sources"],
        "render_hints": hints,
        "usage": data["usage"],
        "error": data["error"],
        "trace": data["trace"],
        "trace_ref": data["trace_ref"],
    }

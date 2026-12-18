"""Capability 路由：显式选择优先；auto 由 Agent 的轻量模型路由。

路由只判断“这一回合由哪个能力接管”，不决定正式写权限，也不执行工具。
模型不可用、输出非法或置信度不足时一律回到 tutor + 澄清，不猜演示/练习。
"""
from __future__ import annotations

from typing import Any, Protocol

from .registry import CAPABILITIES, DEFAULT_CAPABILITY, default_route
from .spec import CapabilityId, CapabilityRoute


class CapabilityRouterPort(Protocol):
    async def route(self, *, student_id: int, course_id: int, message: str,
                    current: str | None = None, has_task: bool = False,
                    history: list[str] | None = None, current_example: dict | None = None,
                    turn_context: dict | None = None,
                    knowledge_pack: dict | None = None) -> dict[str, Any]:
        ...


def parse_route(raw: Any, *, source: str = "llm") -> CapabilityRoute:
    """严格解析路由输出；非法 ID/概率/额外结构不采纳。"""
    if not isinstance(raw, dict):
        return default_route(source="fallback", reason="路由输出不是对象")
    capability = str(raw.get("capability") or "").strip().lower()
    if capability not in CAPABILITIES:
        return default_route(source="fallback", reason="路由返回未知能力")
    try:
        confidence = float(raw.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    reason = str(raw.get("reason") or "").strip()[:300]
    needs = bool(raw.get("needs_clarification", False))
    usage = {}
    for key in ("prompt_tokens", "completion_tokens"):
        value = raw.get(key)
        if type(value) is int and 0 <= value <= 1_000_000:
            usage[key] = value
    actions = raw.get("actions")
    validated = []
    if isinstance(actions, list) and len(actions) <= 6:
        for item in actions:
            if (not isinstance(item, dict) or not isinstance(item.get("capability"), str)
                    or item["capability"] not in CAPABILITIES or item["capability"] == "task"
                    or not isinstance(item.get("instruction"), str) or not item["instruction"].strip()):
                validated.clear()
                break
            validated.append({
                "capability": item["capability"], "instruction": item["instruction"][:1200],
                "reuse_example": item.get("reuse_example") is True,
                "start": item.get("start") if isinstance(item.get("start"), str) else None,
                "directed": item.get("directed") if isinstance(item.get("directed"), bool) else None,
                "method": item["method"][:40] if isinstance(item.get("method"), str) else None,
                "hints_only": item.get("hints_only") if isinstance(item.get("hints_only"), bool) else None,
            })
    return CapabilityRoute(
        capability=capability,  # type: ignore[arg-type]
        confidence=confidence,
        reason=reason or "模型路由",
        needs_clarification=needs,
        source=source,
        actions=tuple(validated),
        hints_only=raw.get("hints_only") is True,
        clarification=str(raw.get("clarification") or "").strip()[:300],
        **usage,
    )


async def route_capability(
    *, student_id: int, course_id: int, message: str,
    current: str | None = None, has_task: bool = False,
    port: CapabilityRouterPort | None = None,
    history: list[str] | None = None,
    current_example: dict | None = None,
    turn_context: dict | None = None,
    knowledge_pack: dict[str, Any] | None = None,
) -> CapabilityRoute:
    """执行 auto 路由；任何异常都降级为 tutor，不抛给回合执行器。"""
    if not message.strip():
        return default_route(source="fallback", reason="空消息不做能力路由")
    if current and current in CAPABILITIES:
        # 恢复回合/同一等待内不切换能力；由调用方决定是否保留。
        return CapabilityRoute(
            capability=current, confidence=1.0, source="inherited",
            reason="恢复回合继承上一回合能力",
        )
    if port is None:
        return default_route(source="fallback", reason="路由端口未配置")
    try:
        context = {}
        if history:
            context["history"] = history
        if current_example:
            context["current_example"] = current_example
        if turn_context:
            context["turn_context"] = turn_context
        if knowledge_pack is not None:
            context["knowledge_pack"] = knowledge_pack
        raw = await port.route(
            student_id=student_id, course_id=course_id, message=message[:4000],
            current=current, has_task=has_task,
            **context,
        )
    except Exception:
        return default_route(source="fallback", reason="路由模型不可用，按讲解安全兜底")
    return parse_route(raw)


DEFAULT = DEFAULT_CAPABILITY

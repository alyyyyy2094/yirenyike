"""Capability 注册表与公开视图。

注册表是唯一事实源：显式能力、auto 路由、工具白名单和前端模式都从这里读取。
"""
from __future__ import annotations

from typing import Any

from .spec import (
    CORE_CAPABILITIES,
    CapabilityId,
    CapabilityRoute,
    CapabilitySpec,
    TUTOR,
)

CAPABILITIES: dict[str, CapabilitySpec] = {spec.id: spec for spec in CORE_CAPABILITIES}
DEFAULT_CAPABILITY: CapabilityId = "tutor"
AUTO_CAPABILITY = "auto"
FREE_TEXT_OPTION = "__free_text__"


class CapabilityError(ValueError):
    """未知/禁用能力；HTTP 层转换为 422 CAPABILITY_UNKNOWN。"""


def get_capability(value: str | None, *, fallback: str = DEFAULT_CAPABILITY) -> CapabilitySpec:
    key = (value or fallback).strip().lower()
    spec = CAPABILITIES.get(key)
    if spec is None:
        raise CapabilityError(f"未知的教学能力：{value}")
    return spec


def normalize_capability(value: str | None) -> str:
    """把请求值收口为注册表 ID；`auto` 保持原样交给路由器。"""
    key = (value or DEFAULT_CAPABILITY).strip().lower()
    if key == AUTO_CAPABILITY:
        return AUTO_CAPABILITY
    return get_capability(key).id


def capability_by_prompt_pack(pack: str) -> CapabilitySpec | None:
    return next((spec for spec in CAPABILITIES.values() if spec.prompt_pack == pack), None)


def public_capabilities() -> list[dict[str, Any]]:
    """前端模式选择器只需要稳定字段；不暴露内部 prompt 文件路径。"""
    return [
        {
            "id": spec.id,
            "label": spec.label,
            "description": spec.description,
            "answer_policy": spec.answer_policy,
            "write_policy": spec.write_policy,
            "artifact_types": list(spec.artifact_types),
        }
        for spec in CAPABILITIES.values() if spec.visible_to_user
    ]


def tools_for(capability: str | None, *, independent: bool = False) -> tuple[str, ...]:
    spec = get_capability(capability)
    if independent and spec.id == "practice":
        # 独立验证只允许提交/受限提示/受限换题；演示和题库答案工具不挂载。
        return ("compare_trace",)
    return spec.tools


def default_route(source: str = "default", reason: str = "未指定能力，按讲解处理") -> CapabilityRoute:
    return CapabilityRoute(
        capability=TUTOR.id, confidence=1.0, reason=reason, source=source,
    )

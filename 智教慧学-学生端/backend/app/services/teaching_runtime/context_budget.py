"""运行时上下文预算：估算 token、按优先级裁剪，不改变业务事实。"""
from __future__ import annotations

from typing import Any


def estimate_tokens(text: str) -> int:
    """中文按字、英文按 4 字符粗估；只用于预算，不用于计费。"""
    value = text or ""
    chinese = sum(1 for char in value if "\u4e00" <= char <= "\u9fff")
    other = max(0, len(value) - chinese)
    return chinese + (other + 3) // 4


def trim_text(text: str, max_tokens: int) -> str:
    if max_tokens <= 0:
        return ""
    value = text or ""
    if estimate_tokens(value) <= max_tokens:
        return value
    # 保留开头和结尾，中间省略；教学内容优先保留开头。
    head = value[: max(80, max_tokens * 2 // 3)]
    tail = value[-max(40, max_tokens // 4):]
    return f"{head}\n…[已按上下文预算截断]…\n{tail}"


def fit_payload(payload: dict[str, Any], *, max_tokens: int = 12000) -> dict[str, Any]:
    """按字段优先级裁剪协调者输入；返回新 dict，不写回状态。"""
    data = dict(payload)
    priority = ("message", "last_observation", "teaching_state", "personalization_context",
                "teaching_policy", "available_actions", "available_experts", "budget", "permissions")
    total = estimate_tokens(str(data))
    if total <= max_tokens:
        data["_context_budget"] = {"estimated_tokens": total, "max_tokens": max_tokens,
                                   "trimmed": False}
        return data
    for key in priority:
        if key not in data:
            continue
        if isinstance(data[key], str):
            data[key] = trim_text(data[key], max(200, max_tokens // 4))
        elif isinstance(data[key], list):
            data[key] = data[key][: max(1, len(data[key]) // 2)]
        elif isinstance(data[key], dict):
            data[key] = {k: v for k, v in list(data[key].items())[:8]}
        total = estimate_tokens(str(data))
        if total <= max_tokens:
            break
    data["_context_budget"] = {"estimated_tokens": estimate_tokens(str(data)),
                               "max_tokens": max_tokens, "trimmed": True}
    return data

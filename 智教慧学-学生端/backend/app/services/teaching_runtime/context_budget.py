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
    """先保留题面、约束与权限，再按预算丢弃可选上下文。"""
    data = dict(payload)
    dropped: list[str] = []

    def estimate() -> int:
        return estimate_tokens(str(data))

    if estimate() > max_tokens:
        # 个人化上下文最先让位；工具清单是模型可行动的前提，不能整块静默删掉。
        if data.pop("personalization_context", None):
            dropped.append("personalization_context")
        if estimate() > max_tokens and isinstance(data.get("teaching_policy"), dict):
            policy = data["teaching_policy"]
            protected = ("answer_policy", "max_hint_rung", "hint_rung", "scaffold_level", "recommended_strategy")
            data["teaching_policy"] = {key: policy[key] for key in protected if key in policy}
            if data["teaching_policy"] != policy:
                dropped.append("teaching_policy.details")
        if estimate() > max_tokens and isinstance(data.get("teaching_state"), dict):
            snapshot = data["teaching_state"]
            required = ("task", "capability", "goal", "constraints", "strategy", "scaffold", "version")
            data["teaching_state"] = {key: snapshot[key] for key in required if key in snapshot}
            if data["teaching_state"] != snapshot:
                dropped.append("teaching_state.history")
        # 仍超限时只压缩工具说明，保留工具名和参数键，避免模型“看不到工具”只能收尾。
        if estimate() > max_tokens and isinstance(data.get("available_actions"), list):
            actions = []
            for item in data["available_actions"]:
                if not isinstance(item, dict):
                    continue
                actions.append({key: item[key] for key in ("name", "description", "arguments") if key in item})
            data["available_actions"] = [
                {**item, "description": str(item.get("description", ""))[:120]}
                for item in actions
            ]
            dropped.append("available_actions.details")
        if estimate() > max_tokens and isinstance(data.get("available_experts"), list):
            data["available_experts"] = [
                {**item, "description": str(item.get("description", ""))[:120]}
                if isinstance(item, dict) else item
                for item in data["available_experts"]
            ]
            dropped.append("available_experts.details")
        # 可选上下文都已丢弃仍超预算时，最后才裁剪本轮题面，保留开头和结尾。
        if estimate() > max_tokens and isinstance(data.get("message"), str):
            trimmed = trim_text(data["message"], max(200, max_tokens // 4))
            if trimmed != data["message"]:
                data["message"] = trimmed
                dropped.append("message")
    actual = estimate()
    data["_context_budget"] = {"estimated_tokens": actual, "max_tokens": max_tokens,
                               "trimmed": actual > max_tokens or bool(dropped),
                               "fits": actual <= max_tokens, "dropped_fields": dropped}
    return data

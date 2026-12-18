"""运行时上下文预算：估算 token、按优先级裁剪，不改变业务事实。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MANIFEST_VERSION = "teaching-context/1.0.0"
# 必填项：当前题面、运行模式、答案权限、提示上限、活动和证据引用。
REQUIRED_FIELDS = (
    "schema_version", "role", "student_id", "course_id", "capability",
    "message", "last_observation", "teaching_state", "teaching_policy",
    "permissions", "budget",
)
OPTIONAL_FIELDS = (
    "turn_context", "personalization_context", "available_actions", "available_experts", "repair_error",
    "knowledge_pack",
)
REQUIRED_STATE_FIELDS = (
    "task", "capability", "goal", "constraints", "strategy", "scaffold",
    "evidence", "pending", "version",
)
REQUIRED_POLICY_FIELDS = (
    "answer_policy", "max_hint_rung", "hint_rung", "scaffold_level",
    "recommended_strategy", "next_action",
)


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
        if data.pop("turn_context", None):
            dropped.append("turn_context")
        # 个人化上下文最先让位；工具清单是模型可行动的前提，不能整块静默删掉。
        if estimate() > max_tokens and data.pop("personalization_context", None):
            dropped.append("personalization_context")
        if estimate() > max_tokens and isinstance(data.get("teaching_policy"), dict):
            policy = data["teaching_policy"]
            data["teaching_policy"] = {key: policy[key] for key in REQUIRED_POLICY_FIELDS if key in policy}
            if data["teaching_policy"] != policy:
                dropped.append("teaching_policy.details")
        if estimate() > max_tokens and isinstance(data.get("teaching_state"), dict):
            snapshot = data["teaching_state"]
            data["teaching_state"] = {key: snapshot[key] for key in REQUIRED_STATE_FIELDS if key in snapshot}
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
        if estimate() > max_tokens and isinstance(data.get("knowledge_pack"), dict):
            pack = data["knowledge_pack"]
            if pack.get("status") == "ok":
                pack = {**pack}
                current = pack.get("current")
                if isinstance(current, dict):
                    current = {**current, "micro_topics": []}
                    pack["current"] = current
                pack["neighbors"] = []
                data["knowledge_pack"] = pack
                dropped.append("knowledge_pack.micro_topics_neighbors")
                if estimate() > max_tokens:
                    data.pop("knowledge_pack", None)
                    dropped.append("knowledge_pack")
            else:
                data.pop("knowledge_pack", None)
                dropped.append("knowledge_pack")
        # 可选上下文都已丢弃仍超预算时，最后才裁剪本轮题面，保留开头和结尾。
        if estimate() > max_tokens and isinstance(data.get("message"), str):
            trimmed = trim_text(data["message"], max(200, max_tokens // 4))
            if trimmed != data["message"]:
                data["message"] = trimmed
                dropped.append("message")
    actual = estimate()
    required_kept = [key for key in REQUIRED_FIELDS if key in data]
    missing_required = [key for key in REQUIRED_FIELDS if key not in data]
    optional_kept = [key for key in OPTIONAL_FIELDS if key in data]
    state_value = data.get("teaching_state")
    policy_value = data.get("teaching_policy")
    state_payload: dict[str, Any] = state_value if isinstance(state_value, dict) else {}
    policy_payload: dict[str, Any] = policy_value if isinstance(policy_value, dict) else {}
    data["_context_budget"] = {
        "manifest_version": MANIFEST_VERSION,
        "estimated_tokens": actual,
        "max_tokens": max_tokens,
        "trimmed": actual > max_tokens or bool(dropped),
        "fits": actual <= max_tokens,
        "dropped_fields": dropped,
        "required_fields": required_kept,
        "missing_required": missing_required,
        "optional_kept": optional_kept,
        "required_state_kept": [key for key in REQUIRED_STATE_FIELDS if key in state_payload],
        "required_policy_kept": [key for key in REQUIRED_POLICY_FIELDS if key in policy_payload],
        # 必填项自身超预算时不伪造裁剪成功；调用方应转程序收尾。
        "program_finalize": actual > max_tokens,
    }
    return data


@dataclass(frozen=True)
class ContextCompilation:
    """教学输入投影：必填项优先，可选清单与丢弃原因可回放。"""

    payload: dict[str, Any]
    manifest: dict[str, Any]

    @property
    def fits(self) -> bool:
        return bool(self.manifest.get("fits"))


def compile_context(payload: dict[str, Any], *, max_tokens: int = 12000) -> ContextCompilation:
    fitted = fit_payload(payload, max_tokens=max_tokens)
    manifest = fitted.pop("_context_budget", {})
    return ContextCompilation(payload=fitted, manifest=manifest)

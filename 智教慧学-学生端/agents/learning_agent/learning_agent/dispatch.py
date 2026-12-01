"""三角色共用的确定性介入边界；未实现的推理不被静默替代。

`goal_confirmed`、`diagnosis_requested`、`help_requested` 已在
GenericPlanning/LlmDiagnosis/LlmTutoring 入口调用；`verification_failed`
和 `effects_failed` 仍作为业务恢复/后续核验的保留事件，不在 Agent
模型入口直接触发。
"""
from dataclasses import dataclass
from typing import Literal
from .shared import RoleRejected, TrustedContext


@dataclass(frozen=True)
class RoleRoute:
    role: Literal["planning", "diagnosis", "tutoring"] | None
    status: Literal["ready", "contract_only", "business_recovery"]
    evidence_port: str
    allowed_output: str


WIRED_EVENTS = frozenset({"diagnosis_requested", "goal_confirmed", "help_requested"})
RESERVED_EVENTS = frozenset({"verification_failed", "effects_failed"})

ROUTES = {
    "diagnosis_requested": RoleRoute("diagnosis", "ready", "本人已提交回执窗口与严格证据版本", "暂定解释、证据引用和后续核验建议；无账本写入权限"),
    "goal_confirmed": RoleRoute("planning", "ready", "可信目标/专题资源/本人最小事实与版本", "安排建议与事实引用；不可采纳或写账本"),
    "help_requested": RoleRoute("tutoring", "ready", "当前活动或本人提交回执/帮助记录/答案权限", "受限提示或讲解；不可提前开放答案或判定完成"),
    "verification_failed": RoleRoute("diagnosis", "ready", "已提交回执/资源身份/帮助与错误证据", "暂定困难及下一步核验建议；不可改判分或掌握度"),
    "effects_failed": RoleRoute(None, "business_recovery", "已保存的判分与效果回执", "调用业务恢复；不能将系统故障诊断为学生薄弱"),
}


def route_event(event: str, context: TrustedContext, *, activity_id: str | None = None):
    if event not in ROUTES:
        raise RoleRejected("EVENT_UNSUPPORTED", "当前事件没有明确角色边界")
    if event in ("help_requested", "verification_failed") and (not activity_id or context.activity_id != activity_id):
        raise RoleRejected("ACTIVITY_MISMATCH", "角色只能处理当前可信活动的证据")
    return ROUTES[event]

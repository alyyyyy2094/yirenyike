"""三角色共用的确定性介入边界；未实现的推理不被静默替代。"""
from dataclasses import dataclass
from typing import Literal
from .shared import RoleRejected, TrustedContext


@dataclass(frozen=True)
class RoleRoute:
    role: Literal["planning", "diagnosis", "tutoring"] | None
    status: Literal["ready", "contract_only", "business_recovery"]
    evidence_port: str
    allowed_output: str


ROUTES = {
    "goal_confirmed": RoleRoute("planning", "ready", "可信目标/专题资源/本人最小事实与版本", "安排建议与事实引用；不可采纳或写账本"),
    "help_requested": RoleRoute("tutoring", "contract_only", "当前活动/帮助记录/答案权限", "活动内解释建议；不可开放独立题答案或判定完成"),
    "verification_failed": RoleRoute("diagnosis", "contract_only", "已提交回执/资源身份/帮助与错误证据", "暂定困难及下一步核验建议；不可改判分或掌握度"),
    "effects_failed": RoleRoute(None, "business_recovery", "已保存的判分与效果回执", "调用业务恢复；不能将系统故障诊断为学生薄弱"),
}


def route_event(event: str, context: TrustedContext, *, activity_id: str | None = None):
    if event not in ROUTES:
        raise RoleRejected("EVENT_UNSUPPORTED", "当前事件没有明确角色边界")
    if event in ("help_requested", "verification_failed") and (not activity_id or context.activity_id != activity_id):
        raise RoleRejected("ACTIVITY_MISMATCH", "角色只能处理当前可信活动的证据")
    return ROUTES[event]

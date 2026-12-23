"""Agent 对外合同统一导出；避免注册表与实际 Schema 漂移。"""
from .capability_router import CapabilityRouteDecision, RouteCapabilityInput
from .teaching_step import AnswerBasis, TeachingStepDecision, TeachingStepInput
from .workspace_step import WorkspaceDecision, WorkspaceStepInput

# 命名对齐合同文档；实际类名保留历史兼容。
WorkspaceStepDecision = WorkspaceDecision
RouteCapabilityDecision = CapabilityRouteDecision

AGENT_ROUTES: tuple[tuple[str, str], ...] = (
    ("POST", "/choose-learning-tool"),
    ("POST", "/replan-local"),
    ("POST", "/tutor"),
    ("POST", "/diagnose"),
    ("POST", "/v2/plan"),
    ("POST", "/understand-goal"),
    ("POST", "/ask-section"),
    ("POST", "/tutor-section"),
    ("POST", "/extract-drawing-intent"),
    ("POST", "/workspace/step"),
    ("POST", "/teaching/step"),
    ("POST", "/route-capability"),
    ("POST", "/visuals/plan"),
    ("POST", "/visual-apps/{phase}"),
    ("POST", "/visual-experiment/loop-feedback"),
    ("POST", "/visuals/generate"),
    ("GET", "/health"),
    ("GET", "/ready"),
    ("GET", "/version"),
    ("GET", "/metrics"),
    ("GET", "/capabilities"),
)

__all__ = [
    "AGENT_ROUTES",
    "AnswerBasis",
    "CapabilityRouteDecision",
    "RouteCapabilityInput",
    "RouteCapabilityDecision",
    "TeachingStepDecision",
    "TeachingStepInput",
    "WorkspaceDecision",
    "WorkspaceStepDecision",
    "WorkspaceStepInput",
]

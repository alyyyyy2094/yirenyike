"""一个 Agent 服务、三个产品角色、多个能力端点的静态注册表。

这里只描述当前实现，不自动调用模型或工具。新规划只走 `/v2/plan`；
局部重规划是 planning 的 fallback 能力，不是独立角色。
"""
from dataclasses import asdict, dataclass
from typing import Literal

from .shared import RoleName

CapabilityStatus = Literal["current", "specialized", "fallback", "deprecated"]


@dataclass(frozen=True)
class RoleDefinition:
    role: RoleName
    status: Literal["local_fixture_ready", "model_ready", "contract_only"]
    input_schema: str
    output_schema: str
    declared_tool_ports: tuple[str, ...]


@dataclass(frozen=True)
class CapabilityDefinition:
    capability_id: str
    role: RoleName
    method: Literal["GET", "POST"]
    endpoint: str
    status: CapabilityStatus
    input_schema: str
    output_schema: str
    note: str = ""


ROLE_DEFINITIONS = (
    RoleDefinition("planning", "model_ready", "GenericModelInput", "GenericRun",
                   ("read_learner_snapshot", "list_legal_activities")),
    RoleDefinition("diagnosis", "model_ready", "DiagnosisModelInput", "DiagnosisProposal",
                   ("read_attempt_evidence", "read_resource_metadata")),
    RoleDefinition("tutoring", "model_ready", "TutoringModelInput", "TutoringProposal",
                   ("read_current_activity", "read_authorized_material")),
)

CAPABILITY_DEFINITIONS = (
    CapabilityDefinition("planning.tool_decision", "planning", "POST", "/choose-learning-tool", "current",
        "ToolDecisionRequest", "ToolDecision", "根据工具观测选择下一次只读调用；业务后端执行并约束作用域和额度。"),
    CapabilityDefinition(
        "planning.understand_goal", "planning", "POST", "/understand-goal", "current",
        "GoalUnderstandInput", "GoalUnderstandRun",
        "规划前置能力：把原话整理为对象、动作、条件和范围，不决定学习目标。",
    ),
    CapabilityDefinition(
        "planning.generic_plan", "planning", "POST", "/v2/plan", "current",
        "GenericModelInput", "GenericRun",
        "当前规划协议；新任务只走 v0.2，旧 v0.1 不再产生新流量。",
    ),
    CapabilityDefinition(
        "planning.teaching_step", "planning", "POST", "/teaching/step", "current",
        "TeachingStepInput", "TeachingStepDecision",
        "P4 协调者单步决策：按教学状态选择工具/专家/等待/回复；不执行工具、不写账本。",
    ),
    CapabilityDefinition(
        "planning.route_capability", "planning", "POST", "/route-capability", "current",
        "RouteCapabilityInput", "CapabilityRouteDecision",
        "把本轮消息收敛为一个能力 ID 和有序只读动作；不执行动作、不创建任务。",
    ),
    CapabilityDefinition(
        "tutoring.workspace_step", "tutoring", "POST", "/workspace/step", "specialized",
        "WorkspaceStepInput", "WorkspaceDecision",
        "工作台副驾单步选择读取/演算/追问/收尾；工具执行和配额在后端。",
    ),
    CapabilityDefinition(
        "planning.local_replan", "planning", "POST", "/replan-local", "fallback",
        "LocalReplanInput", "LocalReplanRun",
        "受阻后的局部补练建议，属于 planning fallback，不是独立角色。",
    ),
    CapabilityDefinition(
        "diagnosis.attempt", "diagnosis", "POST", "/diagnose", "current",
        "DiagnosisModelInput", "DiagnosisRun",
        "按已提交证据生成待核验诊断，不直接改写任务状态。",
    ),
    CapabilityDefinition(
        "tutoring.activity", "tutoring", "POST", "/tutor", "current",
        "TutoringModelInput", "TutoringRun",
        "任务内提示、资料解释和提交后讲解。",
    ),
    CapabilityDefinition(
        "tutoring.section_qa", "tutoring", "POST", "/ask-section", "specialized",
        "SectionQaInput", "SectionQaRun",
        "小节单轮自由问答，来源由后端硬过滤。",
    ),
    CapabilityDefinition(
        "tutoring.section_tutoring", "tutoring", "POST", "/tutor-section", "specialized",
        "SectionTutoringInput", "SectionTutoringRun",
        "小节多轮完整辅导，带本人错题与前置能力。",
    ),
    CapabilityDefinition(
        "tutoring.example_intent", "tutoring", "POST", "/extract-drawing-intent", "specialized",
        "DrawingIntentInput", "DrawingIntentRun",
        "从学生消息提取 BFS 无向图边、起点和目标步骤；后端校验后调用确定性演算。",
    ),
    CapabilityDefinition(
        "tutoring.visual_plan", "tutoring", "POST", "/visuals/plan", "specialized",
        "VisualPlanInput", "VisualPlanOutput",
        "判断回答是否需要互动图示并给出标题、锚点与参数；不生成代码。",
    ),
    CapabilityDefinition(
        "tutoring.visual_app", "tutoring", "POST", "/visual-apps/{phase}", "specialized",
        "visual_apps.Request", "Planning|Product|Suite|Review|Explanation",
        "教学应用的规划、生成、测试设计、独立审查与修复。",
    ),
    CapabilityDefinition(
        "tutoring.visual_loop_feedback", "tutoring", "POST", "/visual-experiment/loop-feedback", "specialized",
        "LoopFeedbackRequest", "visual_agent_feedback.v1",
        "W14 有状态修复停止反馈；默认关闭，纯函数不调用模型或修改冻结测试。",
    ),
    CapabilityDefinition(
        "tutoring.visual_generate", "tutoring", "POST", "/visuals/generate", "specialized",
        "VisualGenerateInput", "VisualGenerateOutput",
        "生成自包含互动图示 HTML 片段；后端负责校验、沙箱展示与持久化。",
    ),
)

SERVICE_ENDPOINTS = (
    {"method": "GET", "endpoint": "/health", "status": "ops", "note": "只证明进程能响应，并返回配置存在性与构建标识。"},
    {"method": "GET", "endpoint": "/ready", "status": "ops", "note": "受服务令牌保护的就绪检查：模型凭据缺失时返回 503。"},
    {"method": "GET", "endpoint": "/version", "status": "ops", "note": "公开的构建标识，用于发布核对。"},
    {"method": "GET", "endpoint": "/metrics", "status": "ops", "note": "受服务令牌保护的进程内请求/延迟指标。"},
    {"method": "GET", "endpoint": "/capabilities", "status": "ops", "note": "受服务令牌保护的角色—能力—端点注册表。"},
)


def _role_payload(item: RoleDefinition) -> dict:
    return dict(asdict(item), tool_ports_status="declared_only",
                model_status="implemented_requires_config",
                capability_ids=[cap.capability_id for cap in CAPABILITY_DEFINITIONS
                                if cap.role == item.role])


def describe_roles() -> list[dict]:
    return [_role_payload(item) for item in ROLE_DEFINITIONS]


def describe_capabilities() -> list[dict]:
    return [dict(asdict(item), deprecated=item.status == "deprecated") for item in CAPABILITY_DEFINITIONS]


def describe_service() -> dict:
    return {
        "service": "learning_agent",
        "topology": "one_service_three_roles_multiple_capabilities",
        "roles": describe_roles(),
        "capabilities": describe_capabilities(),
        "service_endpoints": [dict(item) for item in SERVICE_ENDPOINTS],
        "fallbacks": [item["capability_id"] for item in describe_capabilities() if item["status"] == "fallback"],
        "deprecated": [item["capability_id"] for item in describe_capabilities() if item["status"] == "deprecated"],
    }


def capability_for_endpoint(endpoint: str, method: str = "POST") -> dict | None:
    for item in describe_capabilities():
        if item["endpoint"] == endpoint and item["method"] == method.upper():
            return item
    return None

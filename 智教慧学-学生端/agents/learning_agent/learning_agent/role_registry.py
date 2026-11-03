"""静态角色说明，未实现的角色不会被自动调用；工具名称仅是待接适配口。"""
from dataclasses import asdict, dataclass
from typing import Literal

from .shared import RoleName


@dataclass(frozen=True)
class RoleDefinition:
    role: RoleName
    status: Literal["local_fixture_ready", "model_ready", "contract_only"]
    input_schema: str
    output_schema: str
    declared_tool_ports: tuple[str, ...]


ROLE_DEFINITIONS = (
    RoleDefinition("planning", "local_fixture_ready", "PlanningInput", "PlanningProposal", ("read_learner_snapshot", "list_legal_activities")),
    RoleDefinition("diagnosis", "model_ready", "DiagnosisModelInput", "DiagnosisProposal", ("read_attempt_evidence", "read_resource_metadata")),
    RoleDefinition("tutoring", "contract_only", "TutoringInput", "TutoringResult", ("read_current_activity", "read_authorized_material")),
)


def describe_roles() -> list[dict]:
    return [dict(asdict(item), tool_ports_status="declared_only",
                 model_status="implemented_requires_config" if item.role in ("planning", "diagnosis") else "contract_only") for item in ROLE_DEFINITIONS]

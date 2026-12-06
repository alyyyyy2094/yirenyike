"""跨服务契约：Agent 决策与 backend P4 决策的字段/枚举必须一致。"""
import sys
from pathlib import Path
from typing import get_args

from app.services.teaching_runtime.capabilities.router import parse_route
from app.services.teaching_runtime.p4.decisions import TeachingDecision

AGENT_ROOT = Path(__file__).resolve().parents[2] / "agents" / "learning_agent"
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from learning_agent.contracts import SCHEMA_VERSION, PlanningInput  # noqa: E402
from learning_agent.teaching_step import TeachingStepDecision  # noqa: E402


def _literal_values(field):
    return set(get_args(field.annotation))


def test_agent_planning_schema_version_uses_single_constant():
    """Agent 规划入口的 schema_version 必须由唯一常量派生，避免字段漂移。"""
    assert get_args(PlanningInput.model_fields["schema_version"].annotation) == (SCHEMA_VERSION,)


def test_decision_fields_and_enums_match_agent_contract():
    assert set(TeachingDecision.model_fields) == set(TeachingStepDecision.model_fields)
    for name in ("kind", "strategy"):
        assert _literal_values(TeachingDecision.model_fields[name]) == _literal_values(
            TeachingStepDecision.model_fields[name]), name
    for name in ("hypothesis_updates", "condition_update", "action", "expert", "wait",
                 "reply", "artifact", "expected_observation"):
        assert name in TeachingDecision.model_fields


def test_parse_route_ignores_agent_rule_trace():
    """Agent 新增的规则命中轨迹是只读审计字段，backend 解析必须继续兼容。"""
    route = parse_route({
        "capability": "practice",
        "confidence": 0.9,
        "reason": "学生明确要求带练",
        "needs_clarification": False,
        "hints_only": True,
        "matched_rules": ["practice_guided_request"],
    })
    assert route.capability == "practice"
    assert route.hints_only is True
    assert route.needs_clarification is False

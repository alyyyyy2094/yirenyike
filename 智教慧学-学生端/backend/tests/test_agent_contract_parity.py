"""跨服务契约：Agent 决策与 backend P4 决策的字段/枚举必须一致。"""
import sys
from pathlib import Path
from typing import get_args

from app.services.teaching_runtime.p4.decisions import TeachingDecision

AGENT_ROOT = Path(__file__).resolve().parents[2] / "agents" / "learning_agent"
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from learning_agent.teaching_step import TeachingStepDecision  # noqa: E402


def _literal_values(field):
    return set(get_args(field.annotation))


def test_decision_fields_and_enums_match_agent_contract():
    assert set(TeachingDecision.model_fields) == set(TeachingStepDecision.model_fields)
    for name in ("kind", "strategy"):
        assert _literal_values(TeachingDecision.model_fields[name]) == _literal_values(
            TeachingStepDecision.model_fields[name]), name
    for name in ("hypothesis_updates", "condition_update", "action", "expert", "wait",
                 "reply", "artifact", "expected_observation"):
        assert name in TeachingDecision.model_fields

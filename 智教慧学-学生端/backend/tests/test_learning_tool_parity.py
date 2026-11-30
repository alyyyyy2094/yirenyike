"""工具目录一致性：注册表、策略和 P4 动作清单不能各自漂移。"""
from app.services.learning_tool_registry import REGISTRY
from app.services.teaching_runtime.catalog import (
    ANALYZE_QUANTITATIVE, COMPARE_TRACE, DEMONSTRATE_METHOD, DEMONSTRATE_PROCESS, FIND_EXERCISE,
    FIND_REFERENCE, LIST_RESUMABLE_RUNS, READ_LEARNING_EVIDENCE, READ_LEARNING_HISTORY,
    READ_REVIEW_DUE, READ_STUDY_PLAN, READ_VISIBLE_SOURCE, REVIEW_OPEN_ANSWER, SIMULATE_EXAMPLE,
    VERIFY_MATERIAL_QUOTES,
)
from app.services.teaching_runtime.p4.strategies import ACTION_CATALOG, available_actions
from app.services.teaching_runtime.policy import POLICIES, policy_for

CATALOG_TOOLS = {item.name for item in (
    ANALYZE_QUANTITATIVE, COMPARE_TRACE, DEMONSTRATE_METHOD, DEMONSTRATE_PROCESS, FIND_EXERCISE,
    FIND_REFERENCE, LIST_RESUMABLE_RUNS, READ_LEARNING_EVIDENCE, READ_LEARNING_HISTORY,
    READ_REVIEW_DUE, READ_STUDY_PLAN, READ_VISIBLE_SOURCE, REVIEW_OPEN_ANSWER, SIMULATE_EXAMPLE,
    VERIFY_MATERIAL_QUOTES,
)}


def test_every_registered_tool_has_policy():
    for name in REGISTRY:
        assert policy_for(name) is not None, name


def test_every_p4_action_has_policy_and_is_read_only():
    names = [item["name"] for item in available_actions()]
    assert len(names) == len(set(names))
    for name in names:
        policy = policy_for(name)
        assert policy is not None, name
        assert policy.read_only is True, name
    assert set(names) <= set(ACTION_CATALOG)


def test_shared_tool_names_are_visible_to_both_surfaces():
    shared = {"simulate_example", "read_learning_evidence", "find_reference"}
    assert shared <= set(REGISTRY)
    assert shared <= {item["name"] for item in available_actions()}


def test_policy_catalog_has_no_unknown_read_only_names():
    known = set(REGISTRY) | CATALOG_TOOLS | set(ACTION_CATALOG)
    for name, policy in POLICIES.items():
        if policy.read_only and not name.startswith(("formal:", "goal:", "run:", "practice:")):
            assert name in known, name

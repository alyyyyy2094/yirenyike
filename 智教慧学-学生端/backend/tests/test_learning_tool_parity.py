"""工具目录一致性：注册表、策略和 P4 动作清单不能各自漂移。"""
from app.services.learning_tool_registry import REGISTRY, SHARED_ASSISTANT_DEFINITIONS
from app.services.teaching_runtime.catalog import (
    ANALYZE_QUANTITATIVE,
    COMPARE_TRACE,
    DEMONSTRATE_METHOD,
    DEMONSTRATE_PROCESS,
    FIND_EXERCISE,
    FIND_REFERENCE,
    LIST_RESUMABLE_RUNS,
    READ_FACT_CARD,
    READ_LEARNING_EVIDENCE,
    READ_LEARNING_HISTORY,
    READ_LEARNING_MEMORY,
    READ_REVIEW_DUE,
    READ_STUDY_PLAN,
    READ_VISIBLE_SOURCE,
    REVIEW_OPEN_ANSWER,
    SIMULATE_EXAMPLE,
    TRACE_PREREQUISITE_GAP,
    VERIFY_MATERIAL_QUOTES,
)
from app.services.teaching_runtime.p4.strategies import (
    ACTION_CATALOG,
    available_actions,
)
from app.services.teaching_runtime.policy import POLICIES, policy_for
from app.services.tool_registry import REGISTRATIONS, names_for
from app.services.tool_specs import TOOL_SPECS

CATALOG_TOOLS = {item.name for item in (
    ANALYZE_QUANTITATIVE, COMPARE_TRACE, DEMONSTRATE_METHOD, DEMONSTRATE_PROCESS, FIND_EXERCISE,
    FIND_REFERENCE, LIST_RESUMABLE_RUNS, READ_FACT_CARD, READ_LEARNING_EVIDENCE, READ_LEARNING_HISTORY,
    READ_LEARNING_MEMORY, READ_REVIEW_DUE, READ_STUDY_PLAN, READ_VISIBLE_SOURCE, REVIEW_OPEN_ANSWER,
    SIMULATE_EXAMPLE, TRACE_PREREQUISITE_GAP, VERIFY_MATERIAL_QUOTES,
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


def test_single_registry_index_covers_specs_and_surfaces():
    assert set(REGISTRATIONS) == set(TOOL_SPECS)
    assert names_for("assistant") == tuple(sorted(REGISTRY))
    assert names_for("p4") == tuple(sorted(CATALOG_TOOLS))
    for name, item in REGISTRATIONS.items():
        assert item.spec is TOOL_SPECS[name]
        assert item.policy is POLICIES[name]
        assert ("assistant" in item.surfaces) == ("assistant" in item.spec.surfaces)
        assert ("p4" in item.surfaces) == bool(item.spec.surfaces & {"p4", "p3"})


def test_shared_tools_use_one_tool_definition_for_both_surfaces():
    assert set(SHARED_ASSISTANT_DEFINITIONS) == {
        "find_reference", "find_exercise", "list_resumable_runs",
        "read_learning_evidence", "simulate_example",
    }
    for name, definition in SHARED_ASSISTANT_DEFINITIONS.items():
        assert REGISTRATIONS[name].p4 is definition
        assert REGISTRATIONS[name].shared_definition is definition
    # 仅助手可用的目标核验没有 P4 ToolDefinition。
    assert REGISTRATIONS["resolve_learning_target"].shared_definition is None


def test_specs_are_the_single_metadata_source():
    assert set(TOOL_SPECS) == CATALOG_TOOLS | {"resolve_learning_target"}
    for name, spec in TOOL_SPECS.items():
        policy = policy_for(name)
        assert policy is not None, name
        assert policy.allow_during_independent_check == spec.allow_during_independent_check, name
        assert policy.requires_personalization == spec.requires_personalization, name
        assert policy.requires_course == spec.requires_course, name
        assert policy.requires_section == spec.requires_section, name
        if name in REGISTRY:
            assert "assistant" in spec.surfaces, name
        if name in ACTION_CATALOG:
            assert "p4" in spec.surfaces, name
        if name in CATALOG_TOOLS:
            assert spec.surfaces & {"p3", "p4"}, name
        assert spec.scope in {"public_catalog", "current_student_course"}
        assert spec.timeout_seconds > 0

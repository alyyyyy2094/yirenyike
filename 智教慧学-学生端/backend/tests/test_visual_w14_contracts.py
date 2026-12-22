"""W14 共享契约与合成 TeachingSpec 示例回归。零模型、零网络、零数据库。"""
import copy

import pytest

from app.services import visual_w14_contracts as c


def deque_spec():
    return {
        "schema": c.TEACHING_SPEC_SCHEMA,
        "spec_version": c.TEACHING_SPEC_VERSION,
        "topic": "deque",
        "source": {"origin": "clarified_default", "references": ["合成教学规格示例"]},
        "semantics": {
            "front": "left",
            "rear": "right",
            "capacity": "unbounded",
            "empty_removal": "reject",
            "elements": ["string"],
        },
        "initial_state": {"items": [], "size": 0, "operation_accepted": True,
                          "initial_items": []},
        "actions": [
            {
                "name": "push_front",
                "kind": "mutation",
                "params": [{"name": "value", "kind": "string", "required": True}],
                "preconditions": ["当前动作处于允许写入阶段"],
                "completion": {"timing": "after_action",
                               "observables": ["items", "size", "operation_accepted"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "operation_accepted"]},
            },
            {
                "name": "pop_front",
                "kind": "query",
                "params": [],
                "preconditions": ["items 非空"],
                "completion": {"timing": "after_action",
                               "observables": ["items", "size", "removed_value"]},
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {"timing": "after_action",
                               "observables": ["items", "size"]},
            },
        ],
        "observables": {
            "items": {"kind": "array", "item_kind": "string", "compare": "exact",
                      "timing": "after_action", "meaning": "逻辑队首到队尾顺序"},
            "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "removed_value": {"kind": "string", "nullable": True, "compare": "exact",
                              "timing": "after_action"},
            "operation_accepted": {"kind": "boolean", "compare": "exact",
                                   "timing": "after_action"},
            "initial_items": {"kind": "array", "item_kind": "string", "compare": "exact",
                              "timing": "initial"},
        },
        "invariants": [
            {"id": "size_equals_items_length", "observables": ["size", "items"]},
            {"id": "empty_removal_preserves_state", "observables": ["items", "operation_accepted"]},
        ],
        "acceptance": [
            {"id": "c1", "check": "向右加入 A、B 后从左移除 A，剩 B。",
             "observables": ["items", "size", "removed_value"]},
        ],
        "presentation": {"show_front_and_rear": True, "show_operation_feedback": True},
        "compatibility": {"state_schema": "deque.v1"},
    }


def bubble(spec, path, value):
    target = copy.deepcopy(spec)
    cursor = target
    for key in path[:-1]:
        cursor = cursor[key]
    cursor[path[-1]] = value
    return target


def test_synthetic_deque_spec_is_valid_digest_is_deterministic_and_input_unchanged():
    spec = deque_spec()
    before = copy.deepcopy(spec)
    c.validate_teaching_spec(spec)
    digest = c.teaching_spec_digest(spec)
    assert len(digest) == 64
    assert c.teaching_spec_digest(spec) == digest
    assert spec == before


@pytest.mark.parametrize("path,value,message", [
    (("schema",), "visual_teaching_spec.v2", "schema"),
    (("spec_version",), True, "版本"),
    (("topic",), "Deque App!", "主题"),
    (("source", "origin"), "guessed", "来源"),
    (("semantics", "front"), {"nested": "x"}, "语义约定"),
    (("initial_state",), {"unknown": 1}, "初始状态"),
    (("observables", "items", "compare"), "approx", "比较关系"),
    (("actions",), [], "语义动作"),
    (("actions", 0, "completion", "observables"), ["unknown"], "未声明"),
    (("invariants", 0, "observables"), ["items", "items"], "重复"),
    (("acceptance", 0, "id"), "c 1", "验收编号"),
    (("compatibility", "previous_spec_digest"), "x" * 10, "previous_spec_digest"),
])
def test_invalid_teaching_spec_is_rejected_without_echoing_input(path, value, message):
    spec = bubble(deque_spec(), path, value)
    with pytest.raises(ValueError) as exc:
        c.validate_teaching_spec(spec)
    assert message in str(exc)
    assert "未知内容哨兵" not in str(exc)


def test_spec_rejects_unknown_top_level_keys_and_missing_initial_observable():
    spec = deque_spec()
    spec["extra"] = "x"
    with pytest.raises(ValueError, match="字段"):
        c.validate_teaching_spec(spec)
    spec = deque_spec()
    del spec["initial_state"]["initial_items"]
    with pytest.raises(ValueError, match="缺少初始"):
        c.validate_teaching_spec(spec)


def valid_trace(spec):
    return {
        "schema": c.SEMANTIC_TRACE_SCHEMA,
        "spec_digest": c.teaching_spec_digest(spec),
        "initial_state": {"initial_items": [], "items": [], "size": 0},
        "steps": [
            {"index": 1, "action": "push_front", "args": {"value": "A"},
             "accepted": True, "state": {"items": ["A"], "size": 1},
             "observables": {"items": ["A"], "size": 1, "operation_accepted": True}},
        ],
        "terminal_state": {"items": ["A"], "size": 1},
        "violations": [{"code": "empty_removal_rejected", "step": 1}],
    }


def test_semantic_trace_validation_and_digest_binding():
    spec = deque_spec()
    trace = valid_trace(spec)
    c.validate_semantic_trace(trace, spec)
    bad = copy.deepcopy(trace)
    bad["spec_digest"] = "0" * 64
    with pytest.raises(ValueError, match="摘要"):
        c.validate_semantic_trace(bad, spec)
    bad = copy.deepcopy(trace)
    bad["steps"][0]["index"] = 2
    with pytest.raises(ValueError, match="序号"):
        c.validate_semantic_trace(bad, spec)


def test_arbitration_input_accepts_unsafe_revision_proposal_but_result_rejects_it():
    proposal = {
        "from_version": "v1", "to_version": "v2", "independent": False,
        "assertions_preserved": False, "equiv_checks": ["acceptance_ids"],
        "status": "accepted",
    }
    observation = {
        "schema": c.ARBITRATION_INPUT_SCHEMA,
        "page_matches_test": False,
        "reference_matches_test": False,
        "reference_matches_page": True,
        "invariant_holds": True,
        "control_completed": True,
        "spec_valid": True,
        "metamorphic_relation": "not_applicable",
        "http_status": None,
        "test_revision_proposal": proposal,
    }
    c.validate_arbitration_input(observation)
    result = {
        "schema": c.ARBITRATION_SCHEMA, "fault": "test_error", "action": "revise_tests",
        "basis": ["independent_reference"], "reason_code": "unsafe",
        "test_revision": proposal,
    }
    with pytest.raises(ValueError, match="安全等价"):
        c.validate_arbitration_result(result)


@pytest.mark.parametrize("fault,action", [
    ("none", "repair_page"),
    ("page_error", "accept"),
    ("test_error", "repair_page"),
    ("shared_error", "accept"),
    ("infrastructure_error", "accept"),
    ("unknown", "accept"),
])
def test_arbitration_result_rejects_unsafe_fault_action_pairs(fault, action):
    result = {
        "schema": c.ARBITRATION_SCHEMA, "fault": fault, "action": action,
        "basis": ["independent_reference"], "reason_code": "unsafe_pair",
        "test_revision": None,
    }
    with pytest.raises(ValueError):
        c.validate_arbitration_result(result)


def test_browser_diagnostic_and_log_boundary_validation():
    diagnostic = {
        "schema": c.BROWSER_DIAGNOSTIC_SCHEMA,
        "code": "control_obscured", "stage": "action", "step_index": 2,
        "control_index": 4, "action": "click", "first_divergence": True,
        "snapshot_consistent": False, "retryable": True,
    }
    c.validate_browser_diagnostic(diagnostic)
    bad = dict(diagnostic, code="raw_dom_text")
    with pytest.raises(ValueError, match="错误码"):
        c.validate_browser_diagnostic(bad)
    c.validate_log_record({
        "schema": c.EVIDENCE_BATCH_SCHEMA, "suite": "open_matrix",
        "task_id": "open-case-9", "status": "ready", "calls": 5,
        "tokens": 44209, "field_names": ["result", "stable"], "cost": 0,
    })
    for forbidden in ({"html": "x"}, {"student_text": "x"}, {"prompt": "x"},
                      {"domain_payload": {"x": 1}}):
        with pytest.raises(ValueError):
            c.validate_log_record(forbidden)


def test_role_permissions_are_fixed_and_unknown_roles_rejected():
    assert c.permitted_actions("generator") == ("repair_page",)
    assert set(c.permitted_actions("arbiter")) == {"block", "replan_spec", "revise_tests"}
    assert c.DEFAULT_BUDGET == {"calls": 16, "tokens": 100000, "repairs": 2}
    assert c.BUDGET_FALLBACK["on_unknown_evidence"] == "block"
    with pytest.raises(ValueError, match="角色"):
        c.permitted_actions("publisher")

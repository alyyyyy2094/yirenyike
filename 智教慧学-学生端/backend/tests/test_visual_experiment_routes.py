"""W14 实验路由与脱敏反馈适配器测试；零模型、零网络、零数据库。"""
import copy

import pytest

from app.core.config import settings
from app.services import visual_experiment_routes as routes
from app.services import visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_fault_judge as judge


def diagnostic(code="control_disabled", **overrides):
    value = {
        "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
        "code": code,
        "stage": "action",
        "step_index": 1,
        "control_index": 0,
        "action": "click",
        "first_divergence": True,
        "snapshot_consistent": True,
        "retryable": True,
    }
    value.update(overrides)
    contracts.validate_browser_diagnostic(value)
    return value


def feedback(**overrides):
    value = {
        "schema": contracts.AGENT_FEEDBACK_SCHEMA,
        "step_index": 1,
        "code": "control_disabled",
        "stage": "action",
        "first_divergence": True,
        "snapshot_consistent": True,
        "previous_fingerprint_changed": None,
        "fingerprint_changed": True,
        "repeated_diagnostic_count": 0,
        "attempt_count": 0,
        "remaining": {"calls": 4, "tokens": 5000, "repairs": 2},
        "stop": False,
        "reason_code": "continue",
    }
    value.update(overrides)
    contracts.validate_agent_feedback(value)
    return value


def test_experiment_contract_is_strict_and_does_not_echo_sentinel():
    spec = visual_teaching_spec.example_teaching_specs()["linear_deque"]
    contract = {
        "schema": routes.EXPERIMENT_CONTRACT_SCHEMA,
        "topic": "双端队列",
        "topic_id": "deque_endpoints",
        "spec_digest": contracts.teaching_spec_digest(spec),
        "snapshot_fields": {
            "items": {"kind": "array", "item_kind": "string", "meaning": "队列元素"},
            "size": {"kind": "number", "meaning": "当前长度"},
            "last_result": {"kind": "string", "nullable": True, "meaning": "最近结果"},
        },
        "initial_snapshot": {"items": ["B", "C"], "size": 2, "last_result": None},
        "allowed_expected_fields": ["items", "size", "last_result"],
        "semantic_cases": [{"name": "deque-terminal", "description": "队列操作终态"}],
    }
    assert routes.validate_experiment_contract(contract) == contract
    bad = dict(contract, extra="哨兵值")
    with pytest.raises(ValueError) as error:
        routes.validate_experiment_contract(bad)
    assert "哨兵" not in str(error.value)
    for broken in (
        dict(contract, spec_digest="not-a-digest"),
        dict(contract, allowed_expected_fields=["missing"]),
        dict(contract, semantic_cases=[{"name": "same", "description": "a"},
                                       {"name": "same", "description": "b"}]),
        dict(contract, snapshot_fields={"items": {"kind": "array", "item_kind": "哨兵", "meaning": "x"}}),
    ):
        with pytest.raises(ValueError):
            routes.validate_experiment_contract(broken)


def test_default_route_is_a_and_unknown_route_rejected(monkeypatch):
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "a")
    assert routes.current_route() == "a"
    assert routes.is_experiment_route() is False
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "b")
    assert routes.current_route() == "b"
    assert routes.is_experiment_route() is True
    monkeypatch.setattr(settings, "VISUAL_EXPERIMENT_ROUTE", "z")
    with pytest.raises(ValueError):
        routes.current_route()


def test_diagnostic_extraction_keeps_valid_fixture_and_rejects_invalid_rows():
    valid = diagnostic()
    invalid = dict(valid, extra="不可信哨兵")
    rows = [
        {"ok": True},
        {"ok": False, "diagnostic": invalid},
        {"ok": False, "diagnostics": [invalid, valid]},
    ]
    before = copy.deepcopy(rows)
    extracted = routes.diagnostic_from_runs(rows)
    assert extracted == valid
    assert rows == before
    assert routes.diagnostic_from_runs([{"diagnostic": invalid}]) is None
    assert routes.diagnostic_from_runs(None) is None


def test_loop_observation_attempt_and_budget_are_fixed_and_conservative():
    diag = diagnostic()
    observation = routes.loop_observation(diag, fingerprint_changed=True)
    assert observation == {**diag, "fingerprint_changed": True}
    assert diag == diagnostic()
    attempt = routes.attempt_from_diagnostic(
        diag, fingerprint_changed=True, patch_effect="repair",
    )
    assert set(attempt) == {
        "diagnostic_code", "stage", "step_index", "control_index", "action",
        "first_divergence", "snapshot_consistent", "retryable",
        "fingerprint_changed", "patch_effect",
    }
    assert attempt["diagnostic_code"] == "control_disabled"
    budget = routes.remaining_budget(
        calls_used=15, tokens_used=94000, repairs_used=2, repair_limit=2,
        uncertain_tokens=3000, reserved_tokens=2000, other_calls=1, other_tokens=1000,
    )
    assert budget == {"calls_left": 0, "tokens_left": 0, "repairs_left": 0}
    with pytest.raises(ValueError):
        routes.loop_observation(diag, fingerprint_changed="yes")
    with pytest.raises(ValueError):
        routes.attempt_from_diagnostic(diag, fingerprint_changed=True, patch_effect="bad")
    with pytest.raises(ValueError):
        routes.remaining_budget(calls_used=-1, tokens_used=0, repairs_used=0, repair_limit=2)


def test_feedback_contract_rejects_unknown_and_inconsistent_stop_without_echo():
    valid = feedback()
    contracts.validate_agent_feedback(valid)
    unknown = dict(valid, extra="不可信哨兵")
    with pytest.raises(ValueError) as exc:
        contracts.validate_agent_feedback(unknown)
    assert "不可信哨兵" not in str(exc.value)
    with pytest.raises(ValueError):
        contracts.validate_agent_feedback(feedback(stop=True, reason_code="continue"))
    with pytest.raises(ValueError):
        contracts.validate_agent_feedback(feedback(stop=False, reason_code="repair_limit"))
    with pytest.raises(ValueError):
        contracts.validate_agent_feedback(feedback(remaining={"calls": 1, "tokens": 2}))


def test_with_loop_feedback_is_non_mutating_and_blocks_stop_feedback():
    issues = {"first_failure": {"name": "c1"}, "other_failures": [], "cases": []}
    original_issues = copy.deepcopy(issues)
    valid = feedback()
    original_feedback = copy.deepcopy(valid)
    merged = routes.with_loop_feedback(issues, valid)
    assert merged["first_failure"] == issues["first_failure"]
    assert merged["loop_feedback"] == valid
    assert issues == original_issues and valid == original_feedback
    with pytest.raises(ValueError):
        routes.with_loop_feedback(issues, feedback(stop=True, reason_code="repeated_diagnostic"))
    with pytest.raises(ValueError):
        routes.with_loop_feedback([], valid)


def test_c_preflight_and_arbitration_adapter_keep_permissions_and_truth():
    specs = visual_teaching_spec.example_teaching_specs()
    spec = specs["linear_deque"]
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "pop_rear", "args": {}},
    ]
    before_spec = copy.deepcopy(spec)
    before_actions = copy.deepcopy(actions)
    preflight = routes.c_preflight(spec, actions)
    assert preflight["all_hold"] is True
    assert preflight["step_count"] == 3
    assert preflight["property_count"] > 0
    assert len(preflight["spec_digest"]) == 64
    assert spec == before_spec and actions == before_actions
    with pytest.raises(ValueError):
        routes.c_preflight({"bad": True}, actions)

    cases = judge.fault_cases()
    before_cases = copy.deepcopy(cases)
    decisions = {}
    for case in cases:
        decision = routes.c_arbitrate(case["input"])
        contracts.validate_arbitration_result(decision)
        decisions[case["id"]] = decision
    assert cases == before_cases
    report = judge.judge_fault_decisions(
        cases, decisions, usage={"model_calls": 0, "tokens": 0, "unknown_tokens": 0},
    )
    assert report["counts"]["correct_attribution"] == 9
    assert report["counts"]["false_release"] == 0
    assert report["counts"]["unknown"] == 0
    with pytest.raises(ValueError):
        routes.c_arbitrate({"bad": True})


def test_c_observation_requires_semantic_mapping_and_complete_mismatch_data():
    spec = visual_teaching_spec.example_teaching_specs()["linear_deque"]
    actions = [{"action": "push_front", "args": {"value": "A"}}]
    frozen = [{
        "name": "deque-terminal",
        "steps": [{"action": "click", "selector": "#go"}],
        "expected": {"items": ["A"], "size": 1},
    }]
    runs = [{
        "name": "deque-terminal", "width": 960, "ok": False, "matched": False,
        "mismatches": [{
            "index": 1, "key": "items", "expected": '["A"]', "actual": '["B"]',
        }],
    }]
    assert routes.c_observation(spec, {}, frozen, runs) is None
    observation = routes.c_observation(
        spec, {"deque-terminal": actions}, frozen, runs,
    )
    assert observation["page_matches_test"] is False
    assert observation["reference_matches_test"] is True
    assert observation["reference_matches_page"] is False
    assert observation["invariant_holds"] is True
    broken = copy.deepcopy(runs)
    broken[0]["mismatches"][0]["actual"] = "not-json"
    assert routes.c_observation(
        spec, {"deque-terminal": actions}, frozen, broken,
    ) is None


def test_request_loop_feedback_uses_fixed_endpoint_and_validates_response():
    class Client:
        def __init__(self, response):
            self.response = response
            self.calls = []

        async def _post(self, path, payload, *, student, timeout, max_bytes, label):
            self.calls.append((path, copy.deepcopy(payload), student, timeout, max_bytes, label))
            return copy.deepcopy(self.response)

    import asyncio

    diag = diagnostic()
    expected = feedback()
    client = Client(expected)
    result = asyncio.run(routes.request_loop_feedback(
        client,
        student=42,
        attempts=[],
        observation=routes.loop_observation(diag, fingerprint_changed=True),
        budget={"calls_left": 4, "tokens_left": 5000, "repairs_left": 2},
    ))
    assert result == expected
    path, payload, student, timeout, max_bytes, label = client.calls[0]
    assert path == "/visual-experiment/loop-feedback"
    assert payload["student_id"] == "42"
    assert payload["attempts"] == []
    assert payload["observation"]["code"] == "control_disabled"
    assert payload["budget"] == {"calls_left": 4, "tokens_left": 5000, "repairs_left": 2}
    assert (student, timeout, max_bytes, label) == (42, 5.0, 20000, "W14反馈")

    invalid = Client(dict(expected, extra="x"))
    with pytest.raises(ValueError, match="反馈响应非法"):
        asyncio.run(routes.request_loop_feedback(
            invalid,
            student=42,
            attempts=[],
            observation=routes.loop_observation(diag, fingerprint_changed=True),
            budget={"calls_left": 4, "tokens_left": 5000, "repairs_left": 2},
        ))

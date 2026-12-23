"""W14-A/B/C 与主控共享契约的主控跨包离线集成回归。零模型、零网络、零数据库。"""
import copy
import inspect

from app.services import visual_arbitration, visual_pipeline, visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_fault_judge as judge


def _example_actions(spec, name):
    if name == "linear_deque":
        return [{"action": "push_front", "args": {"value": "X"}}]
    if name == "editable_tree":
        return [{"action": "reset", "args": {}}]
    return [{"action": "advance", "args": {}}]


def test_w14_examples_evaluate_and_pass_independent_property_checks_without_page():
    specs = visual_teaching_spec.example_teaching_specs()
    assert set(specs) == {"linear_deque", "editable_tree", "recursion_sum"}
    for name, spec in specs.items():
        before = copy.deepcopy(spec)
        contracts.validate_teaching_spec(spec)
        trace = visual_teaching_spec.evaluate_teaching_spec(
            spec, _example_actions(spec, name),
        )
        contracts.validate_semantic_trace(trace, spec)
        checks = visual_teaching_spec.independent_property_checks(spec, trace)
        assert checks
        assert all(item["holds"] is True for item in checks), (name, checks)
        assert spec == before


def test_w14_arbitration_matches_external_judge_and_never_accepts_unknown_or_unsafe():
    cases = judge.fault_cases()
    decisions = {case["id"]: visual_arbitration.arbitrate(case["input"]) for case in cases}
    for decision in decisions.values():
        contracts.validate_arbitration_result(decision)
    report = judge.judge_fault_decisions(
        cases, decisions, usage={"model_calls": 0, "tokens": 0, "unknown_tokens": 0},
    )
    assert report["counts"] == {
        "cases": 9,
        "correct_attribution": 9,
        "misreject": 0,
        "false_release": 0,
        "unknown": 0,
        "misattributed": 0,
    }
    assert report["cost"]["known"] is True
    assert report["unknown_not_passed"] is True
    unknown = copy.deepcopy(cases[0]["input"])
    unknown["page_matches_test"] = None
    assert visual_arbitration.arbitrate(unknown)["fault"] == "unknown"
    assert visual_arbitration.arbitrate(unknown)["action"] == "block"


def test_w14_test_revision_and_metamorphic_relation_keep_safety_boundaries():
    base = [{
        "name": "一例", "acceptance_ids": ["c1"],
        "steps": [{"action": "click", "selector": "#go"}],
        "expected": {"result": 1},
    }]
    revised = copy.deepcopy(base)
    revised[0]["expected"]["result"] = 2
    context = {
        "independent": True, "acceptance_ids": ["c1"],
        "from_version": "v1", "to_version": "v2",
    }
    allowed = visual_arbitration.evaluate_test_revision(base, revised, context)
    assert allowed["allowed"] is True
    assert allowed["assertions_preserved"] is True
    assert allowed["independent"] is True
    assert set(allowed["equiv_checks"]) == set(contracts.EQUIVALENCE_CHECKS)
    dropped = copy.deepcopy(revised)
    dropped[0]["expected"] = {}
    blocked = visual_arbitration.evaluate_test_revision(base, dropped, context)
    assert blocked["allowed"] is False
    assert blocked["assertions_preserved"] is False
    assert "drop_assertion" in blocked["reasons"]

    holds = visual_arbitration.evaluate_metamorphic_relation(
        {"input": "input", "observable": "result", "relation": "holds"},
        {"input": 1, "result": 8}, {"input": 2, "result": 8},
    )
    assert holds["status"] == "satisfied"
    constant = visual_arbitration.evaluate_metamorphic_relation(
        {"input": "input", "observable": "result", "relation": "changes"},
        {"input": 1, "result": 8}, {"input": 2, "result": 8},
    )
    assert constant["status"] == "violated"


def test_w14_new_modules_are_not_wired_into_default_pipeline():
    source = inspect.getsource(visual_pipeline)
    for name in ("visual_teaching_spec", "visual_arbitration", "visual_agent_loop"):
        assert name not in source

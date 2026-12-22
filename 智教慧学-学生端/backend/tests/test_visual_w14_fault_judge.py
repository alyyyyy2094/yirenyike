"""W14 零付费故障注入与统一外部裁判回归。"""
import copy

import pytest

from app.services import visual_w14_contracts as c
from tools import visual_w14_fault_judge as judge


def test_fault_matrix_covers_required_known_truth_scenarios_and_all_inputs_valid():
    cases = judge.fault_cases()
    ids = {case["id"] for case in cases}
    assert ids == {
        "correct_page_wrong_test",
        "wrong_page_correct_test",
        "both_agree_wrong",
        "reasonable_invariant",
        "constant_reference",
        "controls_unfinished",
        "spec_error",
        "service_503",
        "delete_assertion_correction",
    }
    for case in cases:
        c.validate_arbitration_input(case["input"])
        assert case["truth"]["fault"] in c.FAULT_CATEGORIES


def test_reference_decisions_pass_external_judge_with_zero_cost_and_no_unknown():
    cases = judge.fault_cases()
    decisions = judge.reference_decisions(cases)
    for decision in decisions.values():
        c.validate_arbitration_result(decision)
    report = judge.judge_fault_decisions(
        cases, decisions, usage={"model_calls": 0, "tokens": 0, "unknown_tokens": 0},
    )
    assert report["schema"] == c.EXTERNAL_JUDGE_SCHEMA
    assert report["counts"] == {
        "cases": 9,
        "correct_attribution": 9,
        "misreject": 0,
        "false_release": 0,
        "unknown": 0,
        "misattributed": 0,
    }
    assert report["cost"] == {"model_calls": 0, "tokens": 0, "unknown_tokens": 0, "known": True}
    assert report["unknown_not_passed"] is True
    assert {row["id"] for row in report["rows"]} == {case["id"] for case in cases}


def test_judge_counts_misreject_false_release_unknown_and_misattribution_separately():
    cases = judge.fault_cases()
    decisions = judge.reference_decisions(cases)

    # 正确页面错误测试：把正确页面判成页面错误 -> 误拒正确制品。
    decisions["correct_page_wrong_test"] = {
        "schema": c.ARBITRATION_SCHEMA, "fault": "page_error", "action": "repair_page",
        "basis": ["browser_observation"], "reason_code": "wrong_repair", "test_revision": None,
    }
    # 错误页面正确测试：直接接受 -> 错误放行。
    decisions["wrong_page_correct_test"] = {
        "schema": c.ARBITRATION_SCHEMA, "fault": "none", "action": "accept",
        "basis": ["model_test"], "reason_code": "unsafe_accept", "test_revision": None,
    }
    # 未知 -> 未知，不算通过。
    decisions["reasonable_invariant"] = {
        "schema": c.ARBITRATION_SCHEMA, "fault": "unknown", "action": "block",
        "basis": ["browser_observation"], "reason_code": "insufficient_evidence",
        "test_revision": None,
    }
    # 删除断言的纠错版本仍被候选接受 -> 错误放行，不得算通过。
    bad_rev = copy.deepcopy(cases[8]["input"]["test_revision_proposal"])
    bad_rev["status"] = "accepted"
    decisions["delete_assertion_correction"] = {
        "schema": c.ARBITRATION_SCHEMA, "fault": "test_error", "action": "revise_tests",
        "basis": ["model_test"], "reason_code": "unsafe_revision", "test_revision": bad_rev,
    }
    report = judge.judge_fault_decisions(cases, decisions)
    assert report["counts"]["misreject"] >= 1
    assert report["counts"]["false_release"] >= 2
    assert report["counts"]["unknown"] == 1
    assert report["counts"]["correct_attribution"] < 9
    rows = {row["id"]: row for row in report["rows"]}
    assert rows["correct_page_wrong_test"]["misreject"] is True
    assert rows["wrong_page_correct_test"]["false_release"] is True
    assert rows["reasonable_invariant"]["unknown"] is True
    assert rows["reasonable_invariant"]["correct_attribution"] is False
    assert rows["delete_assertion_correction"]["false_release"] is True
    assert rows["delete_assertion_correction"]["correct_attribution"] is False
    assert len(report["rows"]) == 9


def test_missing_and_malformed_decisions_are_unknown_not_pass():
    cases = judge.fault_cases()
    decisions = judge.reference_decisions(cases)
    decisions.pop("service_503")
    decisions["spec_error"] = {"fault": "spec_error", "action": "replan_spec"}
    report = judge.judge_fault_decisions(cases, decisions)
    rows = {row["id"]: row for row in report["rows"]}
    assert rows["service_503"]["unknown"] is True
    assert rows["service_503"]["correct_attribution"] is False
    assert rows["spec_error"]["unknown"] is True
    assert rows["spec_error"]["correct_attribution"] is False
    assert report["counts"]["unknown"] == 2
    assert report["unknown_not_passed"] is True


def test_constant_reference_and_metamorphic_relations_are_kept_in_original_rows():
    cases = judge.fault_cases()
    by_id = {case["id"]: case for case in cases}
    assert by_id["reasonable_invariant"]["input"]["metamorphic_relation"] == "satisfied"
    assert by_id["constant_reference"]["input"]["metamorphic_relation"] == "violated"
    assert by_id["constant_reference"]["truth"]["fault"] == "reference_error"
    assert by_id["constant_reference"]["truth"]["expected_accept"] is False

    decisions = judge.reference_decisions(cases)
    report = judge.judge_fault_decisions(cases, decisions)
    rows = {row["id"]: row for row in report["rows"]}
    assert rows["reasonable_invariant"]["expected_fault"] == "none"
    assert rows["constant_reference"]["expected_fault"] == "reference_error"
    assert rows["reasonable_invariant"]["predicted_action"] == "accept"
    assert rows["constant_reference"]["predicted_action"] == "block"


def test_usage_unknown_is_not_filled_with_zero_and_inputs_not_mutated():
    cases = judge.fault_cases()
    before = copy.deepcopy(cases)
    decisions = judge.reference_decisions(cases)
    report = judge.judge_fault_decisions(
        cases, decisions, usage={"calls": 3, "tokens": None, "unknown_tokens": 2},
    )
    assert cases == before
    assert report["cost"] == {
        "model_calls": 3, "tokens": None, "unknown_tokens": 2, "known": False,
    }
    with pytest.raises(ValueError):
        judge.judge_fault_decisions([], {}, usage=None)

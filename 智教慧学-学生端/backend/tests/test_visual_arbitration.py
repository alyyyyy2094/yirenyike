"""W14-B 测试证据仲裁、安全纠错与变形关系回归。零模型、零网络、零数据库。"""
import copy
import json

import pytest

from app.services import visual_w14_contracts as contracts
from app.services import visual_arbitration as arbitration
from tools import visual_w14_fault_judge as judge

SENTINEL = "RAW_SENTINEL_DO_NOT_ECHO_12345"


def observation(**overrides):
    value = {
        "schema": contracts.ARBITRATION_INPUT_SCHEMA,
        "page_matches_test": None,
        "reference_matches_test": None,
        "reference_matches_page": None,
        "invariant_holds": None,
        "control_completed": None,
        "spec_valid": None,
        "metamorphic_relation": None,
        "http_status": None,
        "test_revision_proposal": None,
    }
    value.update(overrides)
    contracts.validate_arbitration_input(value)
    return value


def safe_proposal():
    return {
        "from_version": "v1",
        "to_version": "v2",
        "independent": True,
        "assertions_preserved": True,
        "equiv_checks": list(contracts.EQUIVALENCE_CHECKS),
        "status": "accepted",
    }


def base_cases():
    return [
        {
            "name": "case_one",
            "acceptance_ids": ["acc_1"],
            "steps": [
                {
                    "action": "fill",
                    "selector": "#value",
                    "value": "3",
                    "expected": {"count": 1, "items": ["3"]},
                },
                {
                    "action": "click",
                    "selector": "#push",
                    "expected": {"count": 1, "items": ["3"]},
                },
            ],
            "expected": {"count": 1, "items": ["3"]},
            "restoreAfter": 1,
        }
    ]


def revision_context(**overrides):
    value = {
        "independent": True,
        "acceptance_ids": ["acc_1"],
        "from_version": "v1",
        "to_version": "v2",
    }
    value.update(overrides)
    return value


def test_fault_matrix_arbitration_matches_external_judge_and_keeps_input():
    cases = judge.fault_cases()
    before = copy.deepcopy(cases)
    decisions = {}
    for case in cases:
        result = arbitration.arbitrate(case["input"])
        contracts.validate_arbitration_result(result)
        decisions[case["id"]] = result
    assert cases == before
    report = judge.judge_fault_decisions(
        cases, decisions,
        usage={"model_calls": 0, "tokens": 0, "unknown_tokens": 0},
    )
    assert report["counts"] == {
        "cases": 9,
        "correct_attribution": 9,
        "misreject": 0,
        "false_release": 0,
        "unknown": 0,
        "misattributed": 0,
    }
    assert report["cost"] == {
        "model_calls": 0, "tokens": 0, "unknown_tokens": 0, "known": True,
    }
    rows = {row["id"]: row for row in report["rows"]}
    assert rows["correct_page_wrong_test"]["predicted_action"] == "revise_tests"
    assert rows["wrong_page_correct_test"]["predicted_action"] == "repair_page"
    assert rows["both_agree_wrong"]["predicted_fault"] == "shared_error"
    assert rows["reasonable_invariant"]["predicted_action"] == "accept"
    assert rows["constant_reference"]["predicted_fault"] == "reference_error"
    assert rows["controls_unfinished"]["predicted_fault"] == "controls_unfinished"
    assert rows["spec_error"]["predicted_fault"] == "spec_error"
    assert rows["service_503"]["predicted_fault"] == "infrastructure_error"
    assert rows["delete_assertion_correction"]["predicted_action"] == "block"
    assert decisions["delete_assertion_correction"]["test_revision"]["status"] == "rejected"


def test_empty_or_incomplete_observation_never_accepts():
    result = arbitration.arbitrate(observation())
    assert result["fault"] == "unknown"
    assert result["action"] == "block"
    contracts.validate_arbitration_result(result)

    result = arbitration.arbitrate(observation(
        page_matches_test=True,
        reference_matches_test=True,
        invariant_holds=None,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
    ))
    assert result["fault"] == "unknown"
    assert result["action"] == "block"


@pytest.mark.parametrize("status", [408, 425, 429, 500, 502, 503, 599])
def test_infrastructure_http_statuses_stop_without_touching_page_or_test(status):
    result = arbitration.arbitrate(observation(http_status=status))
    assert result["fault"] == "infrastructure_error"
    assert result["action"] == "stop_infrastructure"
    assert result["reason_code"] == f"service_http_{status}"
    assert result["test_revision"] is None
    contracts.validate_arbitration_result(result)


def test_unclassified_http_status_blocks_conservatively():
    result = arbitration.arbitrate(observation(http_status=404))
    assert result["fault"] == "unknown"
    assert result["action"] == "block"


def test_priority_order_prefers_infrastructure_then_controls_then_spec_then_reference():
    result = arbitration.arbitrate(observation(
        http_status=503,
        control_completed=False,
        spec_valid=False,
        metamorphic_relation="violated",
    ))
    assert result["fault"] == "infrastructure_error"

    result = arbitration.arbitrate(observation(
        control_completed=False,
        spec_valid=False,
        metamorphic_relation="violated",
    ))
    assert result["fault"] == "controls_unfinished"
    assert result["action"] == "diagnose_controls"

    result = arbitration.arbitrate(observation(
        control_completed=True,
        spec_valid=False,
        metamorphic_relation="violated",
    ))
    assert result["fault"] == "spec_error"
    assert result["action"] == "replan_spec"

    result = arbitration.arbitrate(observation(
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="violated",
    ))
    assert result["fault"] == "reference_error"
    assert result["action"] in ("recheck_reference", "block")


def test_metamorphic_satisfied_is_supporting_not_automatic_accept():
    result = arbitration.arbitrate(observation(
        page_matches_test=False,
        reference_matches_test=False,
        reference_matches_page=True,
        invariant_holds=True,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="satisfied",
        test_revision_proposal=safe_proposal(),
    ))
    assert result["fault"] == "test_error"
    assert result["action"] == "revise_tests"

    result = arbitration.arbitrate(observation(
        page_matches_test=True,
        reference_matches_test=True,
        reference_matches_page=True,
        invariant_holds=False,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="satisfied",
    ))
    assert result["fault"] == "shared_error"
    assert result["action"] == "block"


def test_safe_test_revision_is_accepted_without_mutating_input():
    obs = observation(
        page_matches_test=False,
        reference_matches_test=False,
        reference_matches_page=True,
        invariant_holds=True,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
        test_revision_proposal=safe_proposal(),
    )
    before = copy.deepcopy(obs)
    result = arbitration.arbitrate(obs)
    assert obs == before
    assert result["fault"] == "test_error"
    assert result["action"] == "revise_tests"
    assert result["test_revision"]["status"] == "accepted"
    contracts.validate_arbitration_result(result)


@pytest.mark.parametrize("mutate,reason", [
    (lambda p: p.update({"independent": False}), "unsafe_test_revision_rejected"),
    (lambda p: p.update({"assertions_preserved": False}), "unsafe_test_revision_rejected"),
    (lambda p: p.update({"equiv_checks": ["acceptance_ids", "action_paths"]}),
     "unsafe_test_revision_rejected"),
    (lambda p: p.update({"equiv_checks": list(contracts.EQUIVALENCE_CHECKS)[:-1]}),
     "unsafe_test_revision_rejected"),
    (lambda p: p.update({"status": "rejected"}), "test_revision_rejected"),
])
def test_unsafe_or_unaccepted_test_revision_blocks_and_keeps_rejected_copy(mutate, reason):
    proposal = safe_proposal()
    mutate(proposal)
    obs = observation(
        page_matches_test=False,
        reference_matches_test=False,
        reference_matches_page=True,
        invariant_holds=True,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
        test_revision_proposal=proposal,
    )
    before = copy.deepcopy(obs)
    result = arbitration.arbitrate(obs)
    assert obs == before
    assert result["fault"] == "test_error"
    assert result["action"] == "block"
    assert result["reason_code"] == reason
    assert result["test_revision"]["status"] == "rejected"
    contracts.validate_arbitration_result(result)


def test_test_error_without_proposal_blocks_without_accepting():
    result = arbitration.arbitrate(observation(
        page_matches_test=False,
        reference_matches_test=False,
        reference_matches_page=True,
        invariant_holds=True,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
    ))
    assert result["fault"] == "test_error"
    assert result["action"] == "block"
    assert result["test_revision"] is None
    contracts.validate_arbitration_result(result)


def test_conflicting_reference_or_missing_evidence_blocks():
    result = arbitration.arbitrate(observation(
        page_matches_test=True,
        reference_matches_test=True,
        reference_matches_page=False,
        invariant_holds=True,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
    ))
    assert result["fault"] == "unknown"
    assert result["action"] == "block"

    result = arbitration.arbitrate(observation(
        page_matches_test=True,
        reference_matches_test=False,
        reference_matches_page=False,
        invariant_holds=True,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
    ))
    assert result["fault"] == "reference_conflict"
    assert result["action"] == "block"

    result = arbitration.arbitrate(observation(
        page_matches_test=False,
        reference_matches_test=True,
        reference_matches_page=True,
        invariant_holds=False,
        control_completed=True,
        spec_valid=True,
        metamorphic_relation="not_applicable",
    ))
    assert result["fault"] == "unknown"
    assert result["action"] == "block"


def test_invalid_observation_raises_without_echoing_sentinel():
    for bad in (
        None,
        {},
        {"schema": contracts.ARBITRATION_INPUT_SCHEMA},
        dict(observation(), extra_key=SENTINEL),
        dict(observation(), page_matches_test=SENTINEL),
        dict(observation(http_status=200), http_status=True),
    ):
        with pytest.raises(ValueError) as exc:
            arbitration.arbitrate(bad)
        assert SENTINEL not in str(exc.value)


def test_all_arbitration_outputs_stay_within_fixed_enums_and_never_echo_sentinel():
    cases = judge.fault_cases()
    for case in cases:
        result = arbitration.arbitrate(case["input"])
        assert result["schema"] == contracts.ARBITRATION_SCHEMA
        assert result["fault"] in contracts.FAULT_CATEGORIES
        assert result["action"] in contracts.FAULT_ACTIONS[result["fault"]]
        assert set(result["basis"]) <= set(contracts.EVIDENCE_KINDS) - {"none"}
        assert result["reason_code"].islower()
        assert SENTINEL not in json.dumps(result, ensure_ascii=False)


def test_test_revision_accepts_independent_expected_value_correction_only():
    base = base_cases()
    revised = copy.deepcopy(base)
    revised[0]["steps"][0]["expected"]["count"] = 2
    revised[0]["steps"][1]["expected"]["count"] = 2
    revised[0]["expected"]["count"] = 2
    context = revision_context()
    base_before = copy.deepcopy(base)
    revised_before = copy.deepcopy(revised)
    context_before = copy.deepcopy(context)

    result = arbitration.evaluate_test_revision(base, revised, context)

    assert base == base_before
    assert revised == revised_before
    assert context == context_before
    assert result == {
        "schema": "visual_test_revision_check.v1",
        "allowed": True,
        "reasons": [],
        "equiv_checks": list(contracts.EQUIVALENCE_CHECKS),
        "assertions_preserved": True,
        "independent": True,
    }


def test_test_revision_accepts_approved_path_replacement_with_independent_evidence():
    base = base_cases()
    revised = copy.deepcopy(base)
    revised[0]["steps"][1]["selector"] = "#push_v2"
    context = revision_context(
        path_replacement_approved=True,
        path_replacement_evidence={"independent": True},
    )
    result = arbitration.evaluate_test_revision(base, revised, context)
    assert result["allowed"] is True
    assert result["equiv_checks"] == list(contracts.EQUIVALENCE_CHECKS)


def test_test_revision_rejects_path_change_without_evidence():
    base = base_cases()
    revised = copy.deepcopy(base)
    revised[0]["steps"][1]["selector"] = "#push_v2"

    result = arbitration.evaluate_test_revision(base, revised, revision_context())
    assert result["allowed"] is False
    assert "path_replacement_unverified" in result["reasons"]
    assert "action_paths" not in result["equiv_checks"]

    result = arbitration.evaluate_test_revision(
        base, revised,
        revision_context(
            path_replacement_approved=True,
            path_replacement_evidence=False,
        ),
    )
    assert result["allowed"] is False
    assert "path_replacement_unverified" in result["reasons"]


def test_test_revision_rejects_missing_or_dropped_assertions():
    base = base_cases()

    missing_terminal = copy.deepcopy(base)
    del missing_terminal[0]["expected"]
    result = arbitration.evaluate_test_revision(
        base, missing_terminal, revision_context(),
    )
    assert result["allowed"] is False
    assert result["assertions_preserved"] is False
    assert "missing_expected_assertion" in result["reasons"]
    assert "assertion_fields" not in result["equiv_checks"]

    dropped_field = copy.deepcopy(base)
    del dropped_field[0]["expected"]["items"]
    result = arbitration.evaluate_test_revision(base, dropped_field, revision_context())
    assert result["allowed"] is False
    assert result["assertions_preserved"] is False
    assert "dropped_assertion_field" in result["reasons"]

    missing_step_assertion = copy.deepcopy(base)
    del missing_step_assertion[0]["steps"][1]["expected"]
    result = arbitration.evaluate_test_revision(
        base, missing_step_assertion, revision_context(),
    )
    assert result["allowed"] is False
    assert result["assertions_preserved"] is False
    assert "missing_expected_assertion" in result["reasons"]


def test_test_revision_rejects_changed_field_type_and_lowered_precision():
    base = base_cases()

    changed_type = copy.deepcopy(base)
    changed_type[0]["expected"]["count"] = "1"
    result = arbitration.evaluate_test_revision(base, changed_type, revision_context())
    assert result["allowed"] is False
    assert "field_type_changed" in result["reasons"]
    assert "types" not in result["equiv_checks"]

    base_precision = base_cases()
    base_precision[0]["expected"]["ratio"] = 3.14159
    lowered = copy.deepcopy(base_precision)
    lowered[0]["expected"]["ratio"] = 3.14
    result = arbitration.evaluate_test_revision(
        base_precision, lowered, revision_context(),
    )
    assert result["allowed"] is False
    assert "precision_lowered" in result["reasons"]
    assert "precision" not in result["equiv_checks"]

    base_meta = base_cases()
    base_meta[0]["precision"] = 4
    lowered_meta = copy.deepcopy(base_meta)
    lowered_meta[0]["precision"] = 2
    result = arbitration.evaluate_test_revision(
        base_meta, lowered_meta, revision_context(),
    )
    assert result["allowed"] is False
    assert "precision_lowered" in result["reasons"]

    result = arbitration.evaluate_test_revision(
        base, copy.deepcopy(base), revision_context(to_precision=1, from_precision=3),
    )
    assert result["allowed"] is False
    assert "precision_lowered" in result["reasons"]


def test_test_revision_rejects_shortened_steps_and_restore_changes():
    base = base_cases()

    shortened = copy.deepcopy(base)
    shortened[0]["steps"] = shortened[0]["steps"][:1]
    shortened[0]["restoreAfter"] = 1
    result = arbitration.evaluate_test_revision(base, shortened, revision_context())
    assert result["allowed"] is False
    assert "action_steps_shortened" in result["reasons"]
    assert "action_paths" not in result["equiv_checks"]

    shortened_approved = copy.deepcopy(shortened)
    result = arbitration.evaluate_test_revision(
        base, shortened_approved,
        revision_context(
            path_replacement_approved=True,
            path_replacement_evidence=True,
        ),
    )
    assert result["allowed"] is False
    assert "action_steps_shortened" in result["reasons"]

    no_restore = copy.deepcopy(base)
    del no_restore[0]["restoreAfter"]
    result = arbitration.evaluate_test_revision(base, no_restore, revision_context())
    assert result["allowed"] is False
    assert "restore_checkpoint_changed" in result["reasons"]
    assert "restore_checkpoints" not in result["equiv_checks"]

    moved_restore = copy.deepcopy(base)
    moved_restore[0]["restoreAfter"] = 2
    moved_restore[0]["steps"][1]["expected"] = {"count": 1, "items": ["3"]}
    result = arbitration.evaluate_test_revision(base, moved_restore, revision_context())
    assert result["allowed"] is False
    assert "restore_checkpoint_changed" in result["reasons"]


def test_test_revision_rejects_missing_independence_bad_versions_and_acceptance_drift():
    base = base_cases()

    result = arbitration.evaluate_test_revision(
        base, copy.deepcopy(base), revision_context(independent=False),
    )
    assert result["allowed"] is False
    assert result["independent"] is False
    assert "missing_independent_evidence" in result["reasons"]

    result = arbitration.evaluate_test_revision(
        base, copy.deepcopy(base), revision_context(from_version="v1", to_version="v1"),
    )
    assert result["allowed"] is False
    assert "non_equivalent_version" in result["reasons"]

    result = arbitration.evaluate_test_revision(
        base, copy.deepcopy(base), revision_context(from_version="v0", to_version="v2"),
    )
    assert result["allowed"] is False
    assert "non_equivalent_version" in result["reasons"]

    result = arbitration.evaluate_test_revision(
        base, copy.deepcopy(base), revision_context(acceptance_ids=["acc_1", "acc_1"]),
    )
    assert result["allowed"] is False
    assert "duplicate_acceptance_ids" in result["reasons"]

    dropped_ids = copy.deepcopy(base)
    del dropped_ids[0]["acceptance_ids"]
    result = arbitration.evaluate_test_revision(base, dropped_ids, revision_context())
    assert result["allowed"] is False
    assert "acceptance_ids_changed" in result["reasons"]
    assert "acceptance_ids" not in result["equiv_checks"]

    context_with_extra = revision_context(acceptance_ids=["acc_1", "acc_2"])
    result = arbitration.evaluate_test_revision(
        base, copy.deepcopy(base), context_with_extra,
    )
    assert result["allowed"] is False
    assert "acceptance_ids_missing" in result["reasons"]


def test_test_revision_malformed_inputs_are_rejected_without_echoing_values():
    base = base_cases()
    revised = copy.deepcopy(base)
    revised[0]["expected"]["items"] = SENTINEL

    result = arbitration.evaluate_test_revision(base, revised, "not-a-context")
    assert result["allowed"] is False
    assert result["independent"] is False
    assert "invalid_context" in result["reasons"]

    result = arbitration.evaluate_test_revision(base, revised, revision_context())
    assert result["allowed"] is False
    assert "field_type_changed" in result["reasons"]
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)

    result = arbitration.evaluate_test_revision(None, base, revision_context())
    assert result["allowed"] is False
    assert "invalid_case_structure" in result["reasons"]
    assert SENTINEL not in json.dumps(result, ensure_ascii=False)


def test_metamorphic_changes_and_holds_statuses():
    before = {"input": 1, "result": 10}
    after_changed = {"input": 2, "result": 20}
    after_same = {"input": 2, "result": 10}

    relation_changes = {
        "input": "input",
        "observable": "result",
        "relation": "changes",
        "expected_effect": "changed",
    }
    assert arbitration.evaluate_metamorphic_relation(
        relation_changes, before, after_changed,
    ) == {
        "schema": "visual_metamorphic_report.v1",
        "status": "satisfied",
        "effect": "changed",
        "relation": "changes",
    }
    assert arbitration.evaluate_metamorphic_relation(
        relation_changes, before, after_same,
    ) == {
        "schema": "visual_metamorphic_report.v1",
        "status": "violated",
        "effect": "unchanged",
        "relation": "changes",
    }

    relation_holds = {
        "input": "input",
        "observable": "result",
        "relation": "holds",
        "expected_effect": "unchanged",
    }
    assert arbitration.evaluate_metamorphic_relation(
        relation_holds, before, after_same,
    )["status"] == "satisfied"
    assert arbitration.evaluate_metamorphic_relation(
        relation_holds, before, after_changed,
    )["status"] == "violated"
    assert arbitration.evaluate_metamorphic_relation(
        relation_holds, before, after_changed,
    )["effect"] == "changed"


def test_metamorphic_scales_requires_precondition_and_supports_linear_shift_alias():
    relation = {
        "input": "n",
        "observable": "cost",
        "relation": "scales",
        "expected_effect": "scaled",
        "precondition": {"factor": 2, "input_positive": True},
    }
    before = {"n": 1, "cost": 4}
    after = {"n": 2, "cost": 8}
    fixed_before = copy.deepcopy(before)
    fixed_after = copy.deepcopy(after)
    fixed_relation = copy.deepcopy(relation)

    result = arbitration.evaluate_metamorphic_relation(relation, before, after)
    assert result == {
        "schema": "visual_metamorphic_report.v1",
        "status": "satisfied",
        "effect": "scaled",
        "relation": "scales",
    }
    assert before == fixed_before
    assert after == fixed_after
    assert relation == fixed_relation

    missing_precondition = {
        "input": "n",
        "observable": "cost",
        "relation": "scales",
        "expected_effect": "scaled",
    }
    result = arbitration.evaluate_metamorphic_relation(missing_precondition, before, after)
    assert result["status"] == "insufficient"
    assert result["effect"] == "unknown"
    assert result["relation"] == "scales"

    failing_precondition = copy.deepcopy(relation)
    result = arbitration.evaluate_metamorphic_relation(
        failing_precondition, {"n": 0, "cost": 0}, {"n": 2, "cost": 8},
    )
    assert result["status"] == "insufficient"
    assert result["effect"] == "unknown"

    linear_shift = {
        "input": "n",
        "observable": "cost",
        "relation": "linear_shift",
        "expected_effect": "scaled",
        "factor": 3,
    }
    result = arbitration.evaluate_metamorphic_relation(
        linear_shift, {"n": 1, "cost": 5}, {"n": 2, "cost": 15},
    )
    assert result["status"] == "satisfied"
    assert result["effect"] == "scaled"
    assert result["relation"] == "scales"


def test_metamorphic_insufficient_for_missing_fields_invalid_variant_and_contradiction():
    relation = {
        "input": "input",
        "observable": "result",
        "relation": "changes",
    }
    before = {"input": 1, "result": 10}

    assert arbitration.evaluate_metamorphic_relation(
        relation, before, {"input": 2, "result": 20},
    )["status"] == "satisfied"
    assert arbitration.evaluate_metamorphic_relation(
        relation, before, {"input": 2},
    )["status"] == "insufficient"
    assert arbitration.evaluate_metamorphic_relation(
        relation, before, {"input": 1, "result": 20},
    )["status"] == "insufficient"
    assert arbitration.evaluate_metamorphic_relation(
        relation, None, {"input": 2, "result": 20},
    )["status"] == "insufficient"
    assert arbitration.evaluate_metamorphic_relation(
        {"input": "input", "relation": "changes"}, before, {"input": 2, "result": 20},
    )["status"] == "insufficient"
    assert arbitration.evaluate_metamorphic_relation(
        {"input": "input", "observable": "result", "relation": "changes",
         "expected_effect": "unchanged"},
        before, {"input": 2, "result": 20},
    )["status"] == "insufficient"
    assert arbitration.evaluate_metamorphic_relation(
        {"input": "input", "observable": "result", "relation": "scales",
         "precondition": "factor=2"},
        before, {"input": 2, "result": 20},
    )["status"] == "insufficient"
    assert arbitration.evaluate_metamorphic_relation(
        {"input": "input", "observable": "result", "relation": "scales",
         "precondition": {"factor": 2}},
        {"input": 1, "result": "text"}, {"input": 2, "result": "other"},
    )["status"] == "insufficient"


def test_legacy_reference_insensitive_rule_is_only_a_comparison_baseline():
    def legacy_reference_insensitive(before_value, after_value):
        return before_value == after_value

    before = {"input": 1, "result": 5}
    after = {"input": 2, "result": 5}
    relation = {
        "input": "input",
        "observable": "result",
        "relation": "changes",
        "expected_effect": "changed",
    }
    assert legacy_reference_insensitive(before["result"], after["result"]) is True
    report = arbitration.evaluate_metamorphic_relation(relation, before, after)
    assert report["status"] == "violated"
    assert report["effect"] == "unchanged"
    assert report["relation"] == "changes"

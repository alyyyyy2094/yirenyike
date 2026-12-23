"""W14 零付费离线最小闭环测试：规格预检、派生仲裁、授权动作、反馈停止与脱敏日志。"""
import copy
import json

from app.services import visual_w14_contracts as contracts
from tools import visual_w14_fault_judge as fault_judge
from tools import visual_w14_offline_loop as loop


def test_preflight_executes_three_example_specs_and_properties():
    preflight = loop.build_spec_preflight()
    assert preflight["all_hold"] is True
    assert preflight["failed_codes"] == []
    assert preflight["check_count"] > 0
    assert [item["topic"] for item in preflight["topics"]] == [
        "editable_tree", "linear_deque", "recursion_sum",
    ]
    for item in preflight["topics"]:
        assert item["steps"] > 0
        assert item["checks"] > 0
        assert item["all_hold"] is True
        assert len(item["spec_digest"]) == 64


def test_spec_derived_probe_builds_observations_from_state_model():
    probe = loop.build_spec_derived_probe()
    assert probe["topic"] == "linear_deque"
    assert probe["correct_invariant"] is True
    assert probe["wrong_invariant"] is False
    assert probe["revision_check"]["allowed"] is True
    assert set(probe["revision_check"]["equiv_checks"]) == set(contracts.EQUIVALENCE_CHECKS)
    counts = probe["external_judge"]["counts"]
    assert counts == {
        "cases": 3,
        "correct_attribution": 3,
        "misreject": 0,
        "false_release": 0,
        "unknown": 0,
        "misattributed": 0,
    }
    outcomes = {row["id"]: row for row in probe["cases"]}
    assert outcomes["spec_correct_page_wrong_test"]["fault"] == "test_error"
    assert outcomes["spec_correct_page_wrong_test"]["outcome"] == "test_revision_candidate_v2"
    assert outcomes["spec_correct_page_wrong_test"]["revision_status"] == "accepted"
    assert outcomes["spec_wrong_page_correct_test"]["fault"] == "page_error"
    assert outcomes["spec_wrong_page_correct_test"]["outcome"] == "repair_page_authorized"
    assert outcomes["spec_both_agree_wrong"]["fault"] == "shared_error"
    assert outcomes["spec_both_agree_wrong"]["outcome"] == "blocked_without_repair"
    assert all(row["published"] is False for row in outcomes.values())
    assert all(row["permission_ok"] is True for row in outcomes.values())


def test_offline_loop_report_keeps_separate_denominators_and_zero_cost():
    cases = fault_judge.fault_cases()
    before = copy.deepcopy(cases)
    report = loop.run_loop(cases=cases)
    assert cases == before
    summary = report["summary"]
    assert summary["all_ok"] is True
    assert summary["cases"] == 9
    assert summary["correct_attribution"] == 9
    assert summary["misreject"] == 0
    assert summary["false_release"] == 0
    assert summary["unknown"] == 0
    assert summary["misattributed"] == 0
    assert summary["spec_derived_cases"] == 3
    assert summary["spec_derived_correct"] == 3
    assert summary["spec_derived_misreject"] == 0
    assert summary["spec_derived_false_release"] == 0
    assert summary["spec_derived_unknown"] == 0
    assert summary["permission_violations"] == 0
    assert summary["published"] == 0
    assert summary["model_calls"] == 0
    assert summary["tokens"] == 0
    assert summary["unknown_tokens"] == 0
    assert summary["preflight_ok"] is True
    assert summary["feedback_probes_passed"] == summary["feedback_probes_total"] == 7
    assert summary["browser_diagnostics_valid"] == 2
    assert summary["logs_valid"] is True
    assert report["paid_models_called"] is False
    assert report["external_judge"]["unknown_not_passed"] is True
    assert report["spec_derived"]["external_judge"]["unknown_not_passed"] is True
    assert len(report["logs"]) == 12
    for log in report["logs"]:
        contracts.validate_log_record(log)
        assert log["calls"] == 0
        assert log["tokens"] == 0
        assert log["unknown_tokens"] == 0
    assert set(report["external_judge"]["counts"]) == {
        "cases", "correct_attribution", "misreject", "false_release", "unknown", "misattributed",
    }


def test_offline_loop_outcomes_and_authorized_roles():
    report = loop.run_loop()
    rows = {row["id"]: row for row in report["cases"]}
    expected = {
        "correct_page_wrong_test": ("test_error", "revise_tests", "test_revision_candidate_v2", "accepted"),
        "wrong_page_correct_test": ("page_error", "repair_page", "repair_page_authorized", None),
        "both_agree_wrong": ("shared_error", "block", "blocked_without_repair", None),
        "reasonable_invariant": ("none", "accept", "offline_accept_only", None),
        "constant_reference": ("reference_error", "block", "blocked_without_repair", None),
        "controls_unfinished": ("controls_unfinished", "diagnose_controls", "control_diagnosis_required", None),
        "spec_error": ("spec_error", "replan_spec", "spec_replan_required", None),
        "service_503": ("infrastructure_error", "stop_infrastructure", "infrastructure_stopped", None),
        "delete_assertion_correction": ("test_error", "block", "blocked_without_repair", "rejected"),
    }
    for case_id, (fault, action, outcome, revision) in expected.items():
        row = rows[case_id]
        assert (row["fault"], row["action"], row["outcome"], row["revision_status"]) == (
            fault, action, outcome, revision,
        )
        assert row["permission_ok"] is True
        assert row["published"] is False
        assert row["v1_preserved"] is True
        if action == "revise_tests":
            assert row["authorized_role"] == "arbiter"
            assert row["requires_full_regression"] is True
        if action == "repair_page":
            assert row["authorized_role"] == "generator"
            assert row["requires_full_regression"] is False
        if action == "accept":
            assert row["authorized_role"] == "verifier"
            assert row["outcome"] == "offline_accept_only"


def test_permission_matrix_blocks_generator_test_changes_and_publishing():
    assert loop._authorization("repair_page") == ("generator", True)
    assert loop._authorization("revise_tests") == ("arbiter", True)
    assert loop._authorization("replan_spec") == ("arbiter", True)
    assert loop._authorization("accept") == ("verifier", True)
    assert loop._authorization("diagnose_controls") == ("control_diagnostics", True)
    assert loop._authorization("unknown_action") == (None, False)
    assert "revise_tests" not in contracts.permitted_actions("generator")
    assert "accept" not in contracts.permitted_actions("generator")
    assert "repair_page" not in contracts.permitted_actions("arbiter")
    assert "accept" not in contracts.permitted_actions("arbiter")
    with __import__("pytest").raises(ValueError):
        contracts.permitted_actions("publisher")


def test_feedback_probes_use_agent_loop_without_mutating_inputs():
    feedback = loop._feedback_probes()
    assert feedback["all_matched"] is True
    assert feedback["passed"] == feedback["total"] == 7
    assert feedback["schema"] == "visual_agent_feedback.v1"
    for row in feedback["rows"]:
        assert row["shape_ok"] is True
        assert row["inputs_unchanged"] is True
        assert row["matched"] is True
        assert row["reason_code"] == row["expected_reason"]


def test_offline_loop_cli_outputs_valid_json_and_zero_exit(capsys):
    assert loop.main([]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["schema"] == loop.LOOP_SCHEMA
    assert output["summary"]["all_ok"] is True

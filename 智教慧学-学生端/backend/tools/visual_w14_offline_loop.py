"""W14 零付费离线最小闭环夹具。

仅用于主控离线联调：串联共享教学规格状态模型（W14-A）、证据仲裁与安全纠错（W14-B）、
浏览器诊断与 Agent 停止反馈（W14-C）和统一外部裁判（W14-D）。纯离线、零模型调用、
零网络、零数据库、零文件写入；不接线 `visual_pipeline.generate` 或任何生产默认路径。
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services import visual_arbitration, visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_fault_judge as fault_judge

LOOP_SCHEMA = "visual_w14_offline_loop.v1"
LOG_SCHEMA = "visual_w14_offline_loop_log.v1"

_ACTION_ROLES = {
    "accept": "verifier",
    "repair_page": "generator",
    "revise_tests": "arbiter",
    "replan_spec": "arbiter",
    "block": "arbiter",
    "stop_infrastructure": "operations",
    "recheck_reference": "operations",
}
_DIAGNOSTIC_ONLY_ACTIONS = frozenset({"diagnose_controls"})
_ACTION_OUTCOMES = {
    "accept": "offline_accept_only",
    "repair_page": "repair_page_authorized",
    "revise_tests": "test_revision_candidate_v2",
    "replan_spec": "spec_replan_required",
    "diagnose_controls": "control_diagnosis_required",
    "stop_infrastructure": "infrastructure_stopped",
    "recheck_reference": "reference_recheck_required",
    "block": "blocked_without_repair",
}
_FEEDBACK_KEYS = {
    "schema", "step_index", "code", "stage", "first_divergence", "snapshot_consistent",
    "previous_fingerprint_changed", "fingerprint_changed", "repeated_diagnostic_count",
    "attempt_count", "remaining", "stop", "reason_code",
}
_PREFLIGHT_ACTIONS = {
    "linear_deque": [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_rear", "args": {"value": "B"}},
        {"action": "pop_rear", "args": {}},
    ],
    "editable_tree": [
        {"action": "insert_child", "args": {"parent": "D", "side": "left", "label": "E"}},
        {"action": "delete_leaf", "args": {"label": "E"}},
    ],
    "recursion_sum": [{"action": "advance", "args": {}} for _ in range(8)],
}


@lru_cache(maxsize=1)
def _load_agent_loop():
    path = (
        Path(__file__).resolve().parents[2]
        / "agents" / "learning_agent" / "learning_agent" / "visual_agent_loop.py"
    )
    if not path.is_file():
        raise ValueError("Agent 停止反馈模块缺失")
    spec = importlib.util.spec_from_file_location("_visual_w14_agent_loop_offline", path)
    if spec is None or spec.loader is None:
        raise ValueError("Agent 停止反馈模块无法加载")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _authorization(action: str) -> tuple[str | None, bool]:
    role = _ACTION_ROLES.get(action)
    if role is not None:
        return role, action in contracts.permitted_actions(role)
    if action in _DIAGNOSTIC_ONLY_ACTIONS:
        return "control_diagnostics", True
    return None, False


def _browser_diagnostic_fixtures() -> list[dict[str, Any]]:
    diagnostics = [
        {
            "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
            "code": "control_disabled",
            "stage": "action",
            "step_index": 1,
            "control_index": 0,
            "action": "click",
            "first_divergence": True,
            "snapshot_consistent": True,
            "retryable": True,
        },
        {
            "schema": contracts.BROWSER_DIAGNOSTIC_SCHEMA,
            "code": "state_missing",
            "stage": "compare",
            "step_index": 1,
            "control_index": None,
            "action": None,
            "first_divergence": True,
            "snapshot_consistent": False,
            "retryable": True,
        },
    ]
    for diagnostic in diagnostics:
        contracts.validate_browser_diagnostic(diagnostic)
    return copy.deepcopy(diagnostics)


def _observation(diagnostic: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    value = copy.deepcopy(diagnostic)
    value.pop("schema", None)
    value.update(overrides)
    return value


def _attempt(diagnostic: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    value = _observation(diagnostic)
    value["diagnostic_code"] = value.pop("code")
    value.update(overrides)
    return value


def _feedback_probes() -> dict[str, Any]:
    agent_loop = _load_agent_loop()
    diagnostics = _browser_diagnostic_fixtures()
    disabled = diagnostics[0]
    missing = diagnostics[1]
    full_budget = {"calls_left": 4, "tokens_left": 5000, "repairs_left": 2}
    probes = [
        (
            "continue_with_new_feedback",
            [],
            _observation(disabled, fingerprint_changed=True),
            full_budget,
            "continue",
        ),
        (
            "repeated_diagnostic_stops",
            [_attempt(disabled, fingerprint_changed=True, patch_effect="repair")],
            _observation(disabled, fingerprint_changed=True),
            full_budget,
            "repeated_diagnostic",
        ),
        (
            "unchanged_fingerprint_stops",
            [_attempt(disabled, fingerprint_changed=True, patch_effect="repair")],
            _observation(disabled, fingerprint_changed=False),
            full_budget,
            "fingerprint_unchanged",
        ),
        (
            "no_effective_change_stops",
            [_attempt(missing, fingerprint_changed=True, patch_effect="none")],
            _observation(disabled, fingerprint_changed=True),
            full_budget,
            "no_effective_change",
        ),
        (
            "exhausted_budget_stops",
            [],
            _observation(disabled, fingerprint_changed=True),
            {"calls_left": 0, "tokens_left": 5000, "repairs_left": 2},
            "budget_exhausted",
        ),
        (
            "unknown_evidence_stops",
            [],
            _observation(disabled, code="unknown_error", fingerprint_changed=True),
            full_budget,
            "unknown_evidence",
        ),
        (
            "repair_limit_stops",
            [
                _attempt(disabled, fingerprint_changed=True, patch_effect="repair"),
                _attempt(missing, first_divergence=False, fingerprint_changed=True, patch_effect="repair"),
            ],
            _observation(disabled, code="action_timeout", fingerprint_changed=True),
            full_budget,
            "repair_limit",
        ),
    ]
    rows: list[dict[str, Any]] = []
    for name, attempts, observation, budget, expected_reason in probes:
        attempts_before = copy.deepcopy(attempts)
        observation_before = copy.deepcopy(observation)
        budget_before = copy.deepcopy(budget)
        feedback = agent_loop.build_loop_feedback(attempts, observation, budget)
        fixed_shape = (
            type(feedback) is dict
            and set(feedback) == _FEEDBACK_KEYS
            and feedback.get("schema") == "visual_agent_feedback.v1"
            and type(feedback.get("stop")) is bool
        )
        unchanged = (
            attempts == attempts_before
            and observation == observation_before
            and budget == budget_before
        )
        matched = (
            fixed_shape
            and unchanged
            and feedback.get("stop") is (expected_reason != "continue")
            and feedback.get("reason_code") == expected_reason
        )
        rows.append({
            "name": name,
            "expected_reason": expected_reason,
            "reason_code": feedback.get("reason_code") if type(feedback) is dict else None,
            "stop": feedback.get("stop") if type(feedback) is dict else None,
            "shape_ok": fixed_shape,
            "inputs_unchanged": unchanged,
            "matched": bool(matched),
        })
    return {
        "schema": "visual_agent_feedback.v1",
        "rows": rows,
        "passed": sum(1 for row in rows if row["matched"]),
        "total": len(rows),
        "all_matched": all(row["matched"] for row in rows),
    }


def build_spec_preflight() -> dict[str, Any]:
    specs = visual_teaching_spec.example_teaching_specs()
    topics: list[dict[str, Any]] = []
    failed_codes: list[str] = []
    check_count = 0
    for topic in sorted(specs):
        spec = specs[topic]
        before = copy.deepcopy(spec)
        actions = _PREFLIGHT_ACTIONS[topic]
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
        contracts.validate_semantic_trace(trace, spec)
        checks = visual_teaching_spec.independent_property_checks(spec, trace)
        failed = [item["code"] for item in checks if item.get("holds") is not True]
        if spec != before:
            raise ValueError("规格预检修改了输入")
        check_count += len(checks)
        failed_codes.extend(failed)
        topics.append({
            "topic": topic,
            "spec_digest": trace["spec_digest"],
            "steps": len(trace["steps"]),
            "checks": len(checks),
            "all_hold": not failed,
            "failed_codes": failed,
        })
    return {
        "topics": topics,
        "check_count": check_count,
        "all_hold": not failed_codes,
        "failed_codes": failed_codes,
    }


def _projection(spec: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    return {
        name: copy.deepcopy(state[name])
        for name, declaration in spec["observables"].items()
        if declaration["timing"] == "after_action" and name in state
    }


def _state_equal(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return json.dumps(
        left, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ) == json.dumps(
        right, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )


def _tampered_projection(projection: dict[str, Any]) -> dict[str, Any]:
    tampered = copy.deepcopy(projection)
    for key in sorted(projection):
        value = projection[key]
        if type(value) is list and len(value) >= 2:
            tampered[key] = list(reversed(value))
            break
    if _state_equal(tampered, projection):
        for key in sorted(projection):
            value = projection[key]
            if type(value) is int and type(value) is not bool:
                tampered[key] = value + 1
                break
            if type(value) is str:
                tampered[key] = value + "_wrong"
                break
    if _state_equal(tampered, projection):
        raise ValueError("无法构造状态差分夹具")
    return tampered


def _safe_revision_proposal() -> dict[str, Any]:
    return {
        "from_version": "v1",
        "to_version": "v2",
        "independent": True,
        "assertions_preserved": True,
        "equiv_checks": list(contracts.EQUIVALENCE_CHECKS),
        "status": "accepted",
    }


def _spec_observation(
    *,
    page: dict[str, Any],
    test: dict[str, Any],
    reference: dict[str, Any],
    invariant_holds: bool,
    proposal: dict[str, Any] | None,
) -> dict[str, Any]:
    observation = {
        "schema": contracts.ARBITRATION_INPUT_SCHEMA,
        "page_matches_test": _state_equal(page, test),
        "reference_matches_test": _state_equal(reference, test),
        "reference_matches_page": _state_equal(reference, page),
        "invariant_holds": invariant_holds,
        "control_completed": True,
        "spec_valid": True,
        "metamorphic_relation": "not_applicable",
        "http_status": None,
        "test_revision_proposal": copy.deepcopy(proposal),
    }
    contracts.validate_arbitration_input(observation)
    return observation


def build_spec_derived_probe() -> dict[str, Any]:
    spec = visual_teaching_spec.example_teaching_specs()["linear_deque"]
    actions = [
        {"action": "push_front", "args": {"value": "A"}},
        {"action": "push_front", "args": {"value": "B"}},
        {"action": "push_rear", "args": {"value": "C"}},
        {"action": "pop_rear", "args": {}},
    ]
    trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
    contracts.validate_semantic_trace(trace, spec)
    reference = _projection(spec, trace["terminal_state"])
    wrong = _tampered_projection(reference)
    correct_trace = copy.deepcopy(trace)
    wrong_trace = copy.deepcopy(trace)
    wrong_trace["terminal_state"] = {**trace["terminal_state"], **wrong}
    correct_invariant = all(
        item.get("holds") is True
        for item in visual_teaching_spec.independent_property_checks(spec, correct_trace)
    )
    wrong_invariant = all(
        item.get("holds") is True
        for item in visual_teaching_spec.independent_property_checks(spec, wrong_trace)
    )
    base_cases = [{
        "name": "linear_terminal",
        "acceptance_ids": ["linear_basic"],
        "steps": [{"action": "click", "selector": "#go"}],
        "expected": copy.deepcopy(wrong),
    }]
    revised_cases = copy.deepcopy(base_cases)
    revised_cases[0]["expected"] = copy.deepcopy(reference)
    revision_check = visual_arbitration.evaluate_test_revision(
        base_cases,
        revised_cases,
        {
            "independent": True,
            "acceptance_ids": ["linear_basic"],
            "from_version": "v1",
            "to_version": "v2",
        },
    )
    if revision_check.get("allowed") is not True:
        raise ValueError("测试纠错夹具未通过安全等价检查")
    proposal = _safe_revision_proposal()
    spec_cases = [
        {
            "id": "spec_correct_page_wrong_test",
            "input": _spec_observation(
                page=reference, test=wrong, reference=reference,
                invariant_holds=correct_invariant, proposal=proposal,
            ),
            "truth": {
                "fault": "test_error",
                "allowed_actions": ["revise_tests"],
                "page_correct": True,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "spec_wrong_page_correct_test",
            "input": _spec_observation(
                page=wrong, test=reference, reference=reference,
                invariant_holds=wrong_invariant, proposal=None,
            ),
            "truth": {
                "fault": "page_error",
                "allowed_actions": ["repair_page"],
                "page_correct": False,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "spec_both_agree_wrong",
            "input": _spec_observation(
                page=wrong, test=wrong, reference=reference,
                invariant_holds=wrong_invariant, proposal=None,
            ),
            "truth": {
                "fault": "shared_error",
                "allowed_actions": ["block"],
                "page_correct": False,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
    ]
    rows: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    decisions: dict[str, dict[str, Any]] = {}
    for case in spec_cases:
        row, log = _run_one_case(case)
        rows.append(row)
        logs.append(log)
        decisions[case["id"]] = visual_arbitration.arbitrate(copy.deepcopy(case["input"]))
    judged = fault_judge.judge_fault_decisions(
        spec_cases, decisions, usage={"model_calls": 0, "tokens": 0, "unknown_tokens": 0},
    )
    return {
        "topic": spec["topic"],
        "spec_digest": trace["spec_digest"],
        "correct_invariant": correct_invariant,
        "wrong_invariant": wrong_invariant,
        "revision_check": {
            "allowed": revision_check.get("allowed"),
            "equiv_checks": list(revision_check.get("equiv_checks", [])),
        },
        "cases": rows,
        "external_judge": judged,
        "logs": logs,
    }


def _run_one_case(case: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    observation = copy.deepcopy(case["input"])
    contracts.validate_arbitration_input(observation)
    decision = visual_arbitration.arbitrate(observation)
    contracts.validate_arbitration_result(decision)
    role, permission_ok = _authorization(decision["action"])
    outcome = _ACTION_OUTCOMES.get(decision["action"], "blocked_permission")
    if not permission_ok:
        outcome = "blocked_permission"
    revision = decision.get("test_revision")
    revision_status = revision.get("status") if type(revision) is dict else None
    row = {
        "id": case["id"],
        "fault": decision["fault"],
        "action": decision["action"],
        "authorized_role": role,
        "permission_ok": permission_ok,
        "outcome": outcome,
        "revision_status": revision_status,
        "v1_preserved": True,
        "requires_full_regression": decision["action"] == "revise_tests",
        "published": False,
    }
    log = {
        "schema": LOG_SCHEMA,
        "topic": case["id"],
        "fault": decision["fault"],
        "action": decision["action"],
        "status": outcome,
        "evidence_kinds": list(decision["basis"]),
        "calls": 0,
        "tokens": 0,
        "unknown_tokens": 0,
    }
    contracts.validate_log_record(log)
    return row, log


def run_loop(cases: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    preflight = build_spec_preflight()
    if not preflight["all_hold"]:
        raise ValueError("离线规格预检未通过")
    diagnostics = _browser_diagnostic_fixtures()
    feedback = _feedback_probes()
    spec_derived = build_spec_derived_probe()
    source_cases = fault_judge.fault_cases() if cases is None else copy.deepcopy(cases)
    if type(source_cases) is not list or not source_cases:
        raise ValueError("闭环故障场景非法")
    cases_before = copy.deepcopy(source_cases)
    rows: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    decisions: dict[str, dict[str, Any]] = {}
    for case in source_cases:
        if type(case) is not dict or type(case.get("id")) is not str:
            raise ValueError("闭环故障场景字段非法")
        row, log = _run_one_case(case)
        rows.append(row)
        logs.append(log)
        decisions[case["id"]] = visual_arbitration.arbitrate(copy.deepcopy(case["input"]))
    if source_cases != cases_before:
        raise ValueError("闭环修改了故障场景输入")
    logs.extend(spec_derived.pop("logs"))
    usage = {"model_calls": 0, "tokens": 0, "unknown_tokens": 0}
    judged = fault_judge.judge_fault_decisions(source_cases, decisions, usage=usage)
    spec_judged = spec_derived["external_judge"]
    logs_valid = all(
        contracts.validate_log_record(log) is None for log in logs
    )
    permission_violations = sum(1 for row in rows if not row["permission_ok"])
    spec_permission_violations = sum(
        1 for row in spec_derived["cases"] if not row["permission_ok"]
    )
    summary = {
        "cases": judged["counts"]["cases"],
        "correct_attribution": judged["counts"]["correct_attribution"],
        "misreject": judged["counts"]["misreject"],
        "false_release": judged["counts"]["false_release"],
        "unknown": judged["counts"]["unknown"],
        "misattributed": judged["counts"]["misattributed"],
        "spec_derived_cases": spec_judged["counts"]["cases"],
        "spec_derived_correct": spec_judged["counts"]["correct_attribution"],
        "spec_derived_misreject": spec_judged["counts"]["misreject"],
        "spec_derived_false_release": spec_judged["counts"]["false_release"],
        "spec_derived_unknown": spec_judged["counts"]["unknown"],
        "spec_derived_misattributed": spec_judged["counts"]["misattributed"],
        "permission_violations": permission_violations + spec_permission_violations,
        "published": sum(1 for row in rows if row["published"]) + sum(
            1 for row in spec_derived["cases"] if row["published"]
        ),
        "model_calls": judged["cost"]["model_calls"],
        "tokens": judged["cost"]["tokens"],
        "unknown_tokens": judged["cost"]["unknown_tokens"],
        "preflight_ok": preflight["all_hold"],
        "feedback_probes_passed": feedback["passed"],
        "feedback_probes_total": feedback["total"],
        "browser_diagnostics_valid": len(diagnostics),
        "logs_valid": logs_valid,
    }
    summary["all_ok"] = bool(
        summary["cases"] > 0
        and summary["correct_attribution"] == summary["cases"]
        and summary["misreject"] == 0
        and summary["false_release"] == 0
        and summary["unknown"] == 0
        and summary["misattributed"] == 0
        and summary["spec_derived_cases"] > 0
        and summary["spec_derived_correct"] == summary["spec_derived_cases"]
        and summary["spec_derived_misreject"] == 0
        and summary["spec_derived_false_release"] == 0
        and summary["spec_derived_unknown"] == 0
        and summary["spec_derived_misattributed"] == 0
        and summary["permission_violations"] == 0
        and summary["published"] == 0
        and summary["preflight_ok"]
        and feedback["all_matched"]
        and logs_valid
        and summary["browser_diagnostics_valid"] > 0
        and summary["model_calls"] == 0
        and summary["tokens"] == 0
        and summary["unknown_tokens"] == 0
    )
    return {
        "schema": LOOP_SCHEMA,
        "mode": "zero_fee_offline_fixture",
        "paid_models_called": False,
        "spec_preflight": preflight,
        "spec_derived": spec_derived,
        "browser_diagnostics": [
            {"code": item["code"], "stage": item["stage"]} for item in diagnostics
        ],
        "cases": rows,
        "external_judge": judged,
        "feedback_probe": feedback,
        "logs": logs,
        "summary": summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args(argv)
    report = run_loop()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["summary"]["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

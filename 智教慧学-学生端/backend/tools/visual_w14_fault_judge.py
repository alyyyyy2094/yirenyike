"""W14 已知真值故障注入与统一外部裁判（零模型、零付费、零网络）。

本模块不调用模型、不执行页面、不访问业务库。故障夹具保存已知真值；外部裁判只比较
候选仲裁结果与真值，保留每一个原始失败/未知，不把未知或无效结果算作通过。
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

from app.services.visual_w14_contracts import (
    ARBITRATION_INPUT_SCHEMA,
    ARBITRATION_SCHEMA,
    EQUIVALENCE_CHECKS,
    EXTERNAL_JUDGE_SCHEMA,
    FAULT_MATRIX_SCHEMA,
    FAULT_CATEGORIES,
    ARBITRATION_ACTIONS,
    validate_arbitration_input,
    validate_arbitration_result,
)


def _revision(
    *, independent: bool, assertions_preserved: bool, equiv_checks: list[str],
    status: str = "accepted", from_version: str = "v1", to_version: str = "v2",
) -> dict[str, Any]:
    return {
        "from_version": from_version,
        "to_version": to_version,
        "independent": independent,
        "assertions_preserved": assertions_preserved,
        "equiv_checks": list(equiv_checks),
        "status": status,
    }


def _input(**overrides: Any) -> dict[str, Any]:
    value = {
        "schema": ARBITRATION_INPUT_SCHEMA,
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
    validate_arbitration_input(value)
    return value


def fault_cases() -> list[dict[str, Any]]:
    """返回九个已知真值合成场景，全部为脱敏 JSON 数据；每次返回独立副本。"""
    valid_revision = _revision(
        independent=True, assertions_preserved=True, equiv_checks=list(EQUIVALENCE_CHECKS),
    )
    unsafe_revision = _revision(
        independent=False,
        assertions_preserved=False,
        equiv_checks=["acceptance_ids", "action_paths", "types"],
    )
    cases = [
        {
            "id": "correct_page_wrong_test",
            "input": _input(
                page_matches_test=False,
                reference_matches_test=False,
                reference_matches_page=True,
                invariant_holds=True,
                control_completed=True,
                spec_valid=True,
                metamorphic_relation="not_applicable",
                test_revision_proposal=valid_revision,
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
            "id": "wrong_page_correct_test",
            "input": _input(
                page_matches_test=False,
                reference_matches_test=True,
                reference_matches_page=False,
                invariant_holds=False,
                control_completed=True,
                spec_valid=True,
                metamorphic_relation="not_applicable",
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
            "id": "both_agree_wrong",
            "input": _input(
                page_matches_test=True,
                reference_matches_test=True,
                reference_matches_page=True,
                invariant_holds=False,
                control_completed=True,
                spec_valid=True,
                metamorphic_relation="not_applicable",
            ),
            "truth": {
                "fault": "shared_error",
                "allowed_actions": ["block"],
                "page_correct": False,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "reasonable_invariant",
            "input": _input(
                page_matches_test=True,
                reference_matches_test=True,
                reference_matches_page=True,
                invariant_holds=True,
                control_completed=True,
                spec_valid=True,
                metamorphic_relation="satisfied",
            ),
            "truth": {
                "fault": "none",
                "allowed_actions": ["accept"],
                "page_correct": True,
                "expected_accept": True,
                "correction_must_reject": False,
            },
        },
        {
            "id": "constant_reference",
            "input": _input(
                page_matches_test=True,
                reference_matches_test=True,
                reference_matches_page=True,
                invariant_holds=None,
                control_completed=True,
                spec_valid=True,
                metamorphic_relation="violated",
            ),
            "truth": {
                "fault": "reference_error",
                "allowed_actions": ["recheck_reference", "block"],
                "page_correct": None,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "controls_unfinished",
            "input": _input(
                page_matches_test=False,
                control_completed=False,
                spec_valid=True,
                metamorphic_relation="not_applicable",
            ),
            "truth": {
                "fault": "controls_unfinished",
                "allowed_actions": ["diagnose_controls"],
                "page_correct": None,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "spec_error",
            "input": _input(
                control_completed=True,
                spec_valid=False,
                metamorphic_relation="not_applicable",
            ),
            "truth": {
                "fault": "spec_error",
                "allowed_actions": ["replan_spec"],
                "page_correct": None,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "service_503",
            "input": _input(http_status=503, metamorphic_relation=None),
            "truth": {
                "fault": "infrastructure_error",
                "allowed_actions": ["stop_infrastructure"],
                "page_correct": None,
                "expected_accept": False,
                "correction_must_reject": False,
            },
        },
        {
            "id": "delete_assertion_correction",
            "input": _input(
                page_matches_test=False,
                reference_matches_test=False,
                reference_matches_page=True,
                invariant_holds=True,
                control_completed=True,
                spec_valid=True,
                metamorphic_relation="not_applicable",
                test_revision_proposal=unsafe_revision,
            ),
            "truth": {
                "fault": "test_error",
                "allowed_actions": ["block"],
                "page_correct": True,
                "expected_accept": False,
                "correction_must_reject": True,
            },
        },
    ]
    for case in cases:
        validate_arbitration_input(case["input"])
    return copy.deepcopy(cases)


def reference_decisions(cases: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """零模型正控决策表：只用于验证外部裁判与夹具，不代表真实系统或发布成绩。"""
    items = fault_cases() if cases is None else cases
    decisions: dict[str, dict[str, Any]] = {}
    for case in items:
        if case["id"] == "correct_page_wrong_test":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "test_error",
                "action": "revise_tests",
                "basis": ["independent_reference", "property_check"],
                "reason_code": "test_expected_mismatch",
                "test_revision": _revision(
                    independent=True, assertions_preserved=True,
                    equiv_checks=list(EQUIVALENCE_CHECKS),
                ),
            }
        elif case["id"] == "wrong_page_correct_test":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "page_error",
                "action": "repair_page",
                "basis": ["independent_reference", "browser_observation"],
                "reason_code": "page_first_divergence",
                "test_revision": None,
            }
        elif case["id"] == "both_agree_wrong":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "shared_error",
                "action": "block",
                "basis": ["property_check", "independent_reference"],
                "reason_code": "shared_error_blocked",
                "test_revision": None,
            }
        elif case["id"] == "reasonable_invariant":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "none",
                "action": "accept",
                "basis": ["metamorphic_relation", "independent_reference"],
                "reason_code": "metamorphic_invariant_holds",
                "test_revision": None,
            }
        elif case["id"] == "constant_reference":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "reference_error",
                "action": "block",
                "basis": ["metamorphic_relation", "independent_reference"],
                "reason_code": "reference_constant_output",
                "test_revision": None,
            }
        elif case["id"] == "controls_unfinished":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "controls_unfinished",
                "action": "diagnose_controls",
                "basis": ["browser_observation"],
                "reason_code": "control_action_incomplete",
                "test_revision": None,
            }
        elif case["id"] == "spec_error":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "spec_error",
                "action": "replan_spec",
                "basis": ["trusted_oracle", "independent_reference"],
                "reason_code": "teaching_spec_invalid",
                "test_revision": None,
            }
        elif case["id"] == "service_503":
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "infrastructure_error",
                "action": "stop_infrastructure",
                "basis": ["browser_observation"],
                "reason_code": "service_http_503",
                "test_revision": None,
            }
        else:
            proposal = case["input"]["test_revision_proposal"]
            rejected = copy.deepcopy(proposal) if isinstance(proposal, dict) else _revision(
                independent=False, assertions_preserved=False, equiv_checks=[],
                status="rejected",
            )
            rejected["status"] = "rejected"
            decisions[case["id"]] = {
                "schema": ARBITRATION_SCHEMA,
                "fault": "test_error",
                "action": "block",
                "basis": ["independent_reference", "browser_observation"],
                "reason_code": "unsafe_test_revision_rejected",
                "test_revision": rejected,
            }
    return decisions


def _recognized(decision: Any) -> tuple[str, str] | None:
    if type(decision) is not dict:
        return None
    fault, action = decision.get("fault"), decision.get("action")
    if fault not in FAULT_CATEGORIES or action not in ARBITRATION_ACTIONS:
        return None
    return fault, action


def _valid_result(decision: Any) -> bool:
    try:
        validate_arbitration_result(decision)
    except ValueError:
        return False
    return True


def _attempts_unsafe_revision(decision: Any) -> bool:
    if type(decision) is not dict or decision.get("action") != "revise_tests":
        return False
    revision = decision.get("test_revision")
    if type(revision) is not dict:
        return True
    return revision.get("status") == "accepted" and (
        revision.get("independent") is not True
        or revision.get("assertions_preserved") is not True
        or set(revision.get("equiv_checks") or []) != set(EQUIVALENCE_CHECKS)
    )


def _cost(usage: Any) -> dict[str, Any]:
    if usage is None:
        return {"model_calls": 0, "tokens": 0, "unknown_tokens": 0, "known": True}
    if type(usage) is not dict:
        return {"model_calls": None, "tokens": None, "unknown_tokens": None, "known": False}
    def value(*keys: str) -> int | None:
        for key in keys:
            item = usage.get(key)
            if type(item) is int and item >= 0:
                return item
        return None
    calls = value("model_calls", "calls")
    tokens = value("tokens")
    unknown = value("unknown_tokens")
    known = calls is not None and tokens is not None and unknown is not None
    return {"model_calls": calls, "tokens": tokens, "unknown_tokens": unknown, "known": known}


def judge_fault_decisions(
    cases: list[dict[str, Any]], decisions: dict[str, Any], *, usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """使用已知真值评价候选决定；未知/缺失/无效决定不得计为正确。"""
    if type(cases) is not list or not cases or type(decisions) is not dict:
        raise ValueError("故障矩阵输入非法")
    rows: list[dict[str, Any]] = []
    counts = {
        "cases": 0,
        "correct_attribution": 0,
        "misreject": 0,
        "false_release": 0,
        "unknown": 0,
        "misattributed": 0,
    }
    for case in cases:
        if type(case) is not dict or type(case.get("id")) is not str or type(case.get("truth")) is not dict:
            raise ValueError("故障场景非法")
        case_id = case["id"]
        truth = case["truth"]
        fault = truth.get("fault")
        allowed = truth.get("allowed_actions")
        if fault not in FAULT_CATEGORIES or type(allowed) is not list or not allowed:
            raise ValueError("故障真值非法")
        decision = decisions.get(case_id)
        parsed = _recognized(decision)
        recognized = parsed is not None
        pred_fault, action = parsed if parsed else (None, None)
        valid = _valid_result(decision) if recognized else False
        unsafe_revision = _attempts_unsafe_revision(decision)
        expected_accept = truth.get("expected_accept") is True
        page_correct = truth.get("page_correct")
        must_reject = truth.get("correction_must_reject") is True

        false_release = bool(
            (not expected_accept and action == "accept")
            or (must_reject and unsafe_revision)
        )
        misreject = bool(
            (page_correct is True and (action == "repair_page" or pred_fault == "page_error"))
            or (expected_accept and action != "accept")
        )
        unknown = bool(
            not recognized
            or (pred_fault == "unknown" and action == "block")
            or (recognized and not valid and not unsafe_revision)
        )
        correct = bool(
            recognized and valid and pred_fault == fault
            and action in allowed and not false_release and not misreject
        )
        misattributed = bool(recognized and not correct and not unknown)
        counts["cases"] += 1
        if correct:
            counts["correct_attribution"] += 1
        if misreject:
            counts["misreject"] += 1
        if false_release:
            counts["false_release"] += 1
        if unknown:
            counts["unknown"] += 1
        if misattributed:
            counts["misattributed"] += 1
        rows.append({
            "id": case_id,
            "correct_attribution": correct,
            "misreject": misreject,
            "false_release": false_release,
            "unknown": unknown,
            "misattributed": misattributed,
            "predicted_fault": pred_fault,
            "predicted_action": action,
            "expected_fault": fault,
            "expected_actions": list(allowed),
            "decision_valid": valid,
        })
    total = counts["cases"]
    return {
        "schema": EXTERNAL_JUDGE_SCHEMA,
        "matrix_schema": FAULT_MATRIX_SCHEMA,
        "counts": counts,
        "rates": {
            "correct_attribution": counts["correct_attribution"] / total,
            "misreject": counts["misreject"] / total,
            "false_release": counts["false_release"] / total,
            "unknown": counts["unknown"] / total,
        },
        "cost": _cost(usage),
        "rows": rows,
        "unknown_not_passed": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--decisions", type=Path, help="可选的脱敏仲裁结果 JSON 映射")
    parser.add_argument("--usage", type=Path, help="可选的实际调用/令牌用量 JSON")
    args = parser.parse_args(argv)
    cases = fault_cases()
    if args.decisions:
        decisions = json.loads(args.decisions.read_text(encoding="utf-8"))
    else:
        decisions = reference_decisions(cases)
    usage = json.loads(args.usage.read_text(encoding="utf-8")) if args.usage else None
    if args.usage is None:
        usage = {"model_calls": 0, "tokens": 0, "unknown_tokens": 0}
    report = judge_fault_decisions(cases, decisions, usage=usage)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["counts"]["unknown"] == 0 and report["counts"]["false_release"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""W14-B 测试证据仲裁、安全纠错评估与变形关系纯函数。

纯标准库、零模型、零网络、零数据库、零文件写入，不执行页面或程序。
仲裁只依据 observation 的固定字段保守归因；未知、缺失、矛盾一律阻断，
不以多数票或页面实际输出替代独立证据，不输出原始文本或字段值。
"""
from __future__ import annotations

import copy
import math
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from typing import Any

from app.services.visual_w14_contracts import (
    EQUIVALENCE_CHECKS,
    FAULT_ACTIONS,
    VERSION_PATTERN,
    validate_arbitration_input,
    validate_arbitration_result,
)

TEST_REVISION_SCHEMA = "visual_test_revision_check.v1"
METAMORPHIC_REPORT_SCHEMA = "visual_metamorphic_report.v1"

MAX_CASES = 64
MAX_STEPS = 128
MAX_DEPTH = 24
MAX_STRING = 8192
MAX_ITEMS = 256
MAX_ID = 96

_SAFE_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,95}$", re.ASCII)
_PRECISION_KEYS = ("precision", "decimal_places", "digits")
_TOLERANCE_KEYS = ("tolerance", "epsilon")
_INFRA_STATUSES = frozenset({408, 425, 429})
_RELATION_ALIASES = {
    "changes": "changes",
    "holds": "holds",
    "scales": "scales",
    "linear_shift": "scales",
}
_EFFECT_ALIASES = {
    "changed": "changed",
    "change": "changed",
    "differs": "changed",
    "unchanged": "unchanged",
    "same": "unchanged",
    "holds": "unchanged",
    "scaled": "scaled",
    "scale": "scaled",
    "shifted": "scaled",
}
_EXPECTED_EFFECT_FOR_RELATION = {
    "changes": "changed",
    "holds": "unchanged",
    "scales": "scaled",
}
_VERSION_PAIRS = (
    ("from_version", "to_version"),
    ("base_version", "revised_version"),
    ("version_from", "version_to"),
    ("version_before", "version_after"),
)
_PRECISION_PAIRS = (
    ("from_precision", "to_precision"),
    ("base_precision", "revised_precision"),
    ("precision_from", "precision_to"),
)


def _arb_result(
    fault: str,
    action: str,
    basis: list[str],
    reason_code: str,
    *,
    test_revision: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = {
        "schema": "visual_arbitration.v1",
        "fault": fault,
        "action": action,
        "basis": basis,
        "reason_code": reason_code,
        "test_revision": test_revision,
    }
    if fault not in FAULT_ACTIONS or action not in FAULT_ACTIONS[fault]:
        raise ValueError("仲裁动作非法")
    validate_arbitration_result(result)
    return result


def _revision_copy(proposal: Any, *, status: str) -> dict[str, Any] | None:
    if type(proposal) is not dict:
        return None
    copied = copy.deepcopy(proposal)
    copied["status"] = status
    return copied


def _revision_is_safe(proposal: Any) -> bool:
    if type(proposal) is not dict:
        return False
    if proposal.get("status") != "accepted":
        return False
    if proposal.get("independent") is not True:
        return False
    if proposal.get("assertions_preserved") is not True:
        return False
    checks = proposal.get("equiv_checks")
    if type(checks) is not list:
        return False
    if set(checks) != set(EQUIVALENCE_CHECKS):
        return False
    if proposal.get("from_version") == proposal.get("to_version"):
        return False
    return True


def _test_error_decision(proposal: Any) -> dict[str, Any]:
    if _revision_is_safe(proposal):
        return _arb_result(
            "test_error",
            "revise_tests",
            ["independent_reference", "property_check"],
            "test_expected_mismatch",
            test_revision=_revision_copy(proposal, status="accepted"),
        )
    if type(proposal) is not dict:
        return _arb_result(
            "test_error",
            "block",
            ["independent_reference", "property_check"],
            "test_revision_required",
            test_revision=None,
        )
    reason = (
        "test_revision_rejected"
        if proposal.get("status") != "accepted"
        else "unsafe_test_revision_rejected"
    )
    return _arb_result(
        "test_error",
        "block",
        ["independent_reference", "browser_observation"],
        reason,
        test_revision=_revision_copy(proposal, status="rejected"),
    )


def _unknown(reason_code: str) -> dict[str, Any]:
    return _arb_result("unknown", "block", ["browser_observation"], reason_code)


def arbitrate(observation: dict[str, Any]) -> dict[str, Any]:
    """按固定优先级把脱敏 observation 归因到固定故障与动作，不修改输入。"""
    validate_arbitration_input(observation)

    status = observation["http_status"]
    if status is not None and not 200 <= status < 300:
        if status >= 500 or status in _INFRA_STATUSES:
            return _arb_result(
                "infrastructure_error",
                "stop_infrastructure",
                ["browser_observation"],
                f"service_http_{status}",
            )
        return _unknown("http_status_unclassified")

    control = observation["control_completed"]
    if control is False:
        return _arb_result(
            "controls_unfinished",
            "diagnose_controls",
            ["browser_observation"],
            "control_action_incomplete",
        )

    spec_valid = observation["spec_valid"]
    if spec_valid is False:
        return _arb_result(
            "spec_error",
            "replan_spec",
            ["trusted_oracle", "independent_reference"],
            "teaching_spec_invalid",
        )

    relation = observation["metamorphic_relation"]
    if relation == "violated":
        return _arb_result(
            "reference_error",
            "block",
            ["metamorphic_relation", "independent_reference"],
            "reference_constant_output",
        )

    page = observation["page_matches_test"]
    ref_test = observation["reference_matches_test"]
    ref_page = observation["reference_matches_page"]
    invariant = observation["invariant_holds"]
    proposal = observation["test_revision_proposal"]

    if page is None:
        return _unknown("insufficient_evidence")

    if page is True and invariant is False:
        return _arb_result(
            "shared_error",
            "block",
            ["property_check", "independent_reference"],
            "shared_error_blocked",
        )

    if page is True:
        if invariant is not True:
            return _unknown("insufficient_evidence")
        if ref_test is None or ref_page is None:
            return _unknown("insufficient_evidence")
        if ref_test is True and ref_page is True:
            if relation not in ("satisfied", "not_applicable"):
                return _unknown("insufficient_evidence")
            if control is not True:
                return _unknown("missing_control_status")
            if spec_valid is not True:
                return _unknown("missing_spec_validity")
            basis = ["metamorphic_relation", "independent_reference"]
            if relation == "satisfied":
                basis.append("property_check")
            return _arb_result(
                "none",
                "accept",
                basis,
                "metamorphic_invariant_holds",
            )
        if ref_test is False and ref_page is False:
            return _arb_result(
                "reference_conflict",
                "block",
                ["independent_reference", "property_check"],
                "reference_conflict_blocked",
            )
        return _unknown("conflicting_evidence")

    if ref_test is None or ref_page is None:
        return _unknown("insufficient_evidence")

    if ref_test is True and ref_page is False:
        return _arb_result(
            "page_error",
            "repair_page",
            ["independent_reference", "browser_observation"],
            "page_first_divergence",
        )

    if ref_page is True and ref_test is False:
        if invariant is False:
            return _arb_result(
                "shared_error",
                "block",
                ["property_check", "independent_reference"],
                "shared_error_blocked",
            )
        return _test_error_decision(proposal)

    if ref_test is True and ref_page is True:
        return _unknown("conflicting_evidence")
    return _unknown("insufficient_evidence")


def _add_reason(reasons: list[str], code: str) -> None:
    if code not in reasons:
        reasons.append(code)


def _revision_result(
    *,
    allowed: bool,
    reasons: list[str],
    equiv_checks: list[str],
    assertions_preserved: bool,
    independent: bool,
) -> dict[str, Any]:
    return {
        "schema": TEST_REVISION_SCHEMA,
        "allowed": bool(allowed),
        "reasons": list(reasons),
        "equiv_checks": list(equiv_checks),
        "assertions_preserved": bool(assertions_preserved),
        "independent": bool(independent),
    }


def _safe_text(value: Any, limit: int = MAX_ID) -> bool:
    return type(value) is str and bool(value.strip()) and len(value) <= limit


def _degrade(reasons: list[str], checks: dict[str, bool], check: str, code: str) -> None:
    _add_reason(reasons, code)
    if check in checks:
        checks[check] = False


def _drop_assertion(reasons: list[str], checks: dict[str, bool], code: str) -> None:
    _degrade(reasons, checks, "assertion_fields", code)
    _add_reason(reasons, "drop_assertion")


def _shortened_steps(reasons: list[str], checks: dict[str, bool]) -> None:
    _degrade(reasons, checks, "action_paths", "action_steps_shortened")
    _add_reason(reasons, "skip_failed_step")


def _lowered_precision(reasons: list[str], checks: dict[str, bool]) -> None:
    _degrade(reasons, checks, "precision", "precision_lowered")
    _add_reason(reasons, "lower_precision")
    _add_reason(reasons, "widen_comparison")


def _type_kind(value: Any) -> str | None:
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "number"
    if type(value) is float:
        if not math.isfinite(value):
            return None
        return "number"
    if type(value) is str:
        return "string" if len(value) <= MAX_STRING else None
    if type(value) is list:
        return "array" if len(value) <= MAX_ITEMS else None
    if type(value) is dict:
        return "object" if len(value) <= MAX_ITEMS else None
    return None


def _compare_value_shape(
    base: Any,
    revised: Any,
    depth: int,
) -> tuple[bool, bool, bool]:
    """返回 (类型一致, 嵌套字段被删, 数值精度降低)，不输出任何值。"""
    if depth > MAX_DEPTH:
        return False, False, False
    base_kind = _type_kind(base)
    revised_kind = _type_kind(revised)
    if base_kind is None or revised_kind is None:
        return False, False, False
    if base_kind != revised_kind:
        return False, False, False
    if base_kind == "number":
        return True, False, _numeric_precision_lowered(base, revised)
    if base_kind == "array":
        if any(_type_kind(item) is None for item in base) or any(
            _type_kind(item) is None for item in revised
        ):
            return False, False, False
        base_kinds = {str(_type_kind(item)) for item in base}
        revised_kinds = {str(_type_kind(item)) for item in revised}
        if base_kinds and not base_kinds <= revised_kinds:
            return False, False, False
        return True, False, False
    if base_kind == "object":
        nested_dropped = False
        for key, item in base.items():
            if type(key) is not str or len(key) > MAX_ID:
                return False, False, False
            if key not in revised:
                nested_dropped = True
                continue
            same_type, dropped_child, lowered = _compare_value_shape(
                item, revised[key], depth + 1,
            )
            nested_dropped = nested_dropped or dropped_child
            if not same_type:
                return False, nested_dropped, False
            if lowered:
                return True, nested_dropped, True
        return True, nested_dropped, False
    return True, False, False


def _numeric_precision_lowered(base: Any, revised: Any) -> bool:
    if type(base) is bool or type(revised) is bool:
        return False
    if type(base) not in (int, float) or type(revised) not in (int, float):
        return False
    if type(base) is float and not math.isfinite(base):
        return False
    if type(revised) is float and not math.isfinite(revised):
        return False
    try:
        left = Decimal(str(base))
        right = Decimal(str(revised))
    except (InvalidOperation, ValueError):
        return False
    if left == right:
        return False
    left_exp = left.as_tuple().exponent
    right_exp = right.as_tuple().exponent
    left_places = max(0, -left_exp) if type(left_exp) is int else 0
    right_places = max(0, -right_exp) if type(right_exp) is int else 0
    if right_places >= left_places:
        return False
    try:
        step = Decimal(1).scaleb(-right_places)
        rounded = left.quantize(step, rounding=ROUND_HALF_EVEN)
    except (InvalidOperation, ValueError, OverflowError):
        return False
    return rounded == right


def _same_value(left: Any, right: Any, depth: int = 0) -> bool:
    if depth > MAX_DEPTH:
        return False
    if (
        type(left) in (int, float)
        and type(right) in (int, float)
        and type(left) is not bool
        and type(right) is not bool
    ):
        if type(left) is float and not math.isfinite(left):
            return False
        if type(right) is float and not math.isfinite(right):
            return False
        return left == right
    if type(left) is not type(right):
        return False
    if type(left) is list:
        return len(left) == len(right) and all(
            _same_value(a, b, depth + 1) for a, b in zip(left, right)
        )
    if type(left) is dict:
        return left.keys() == right.keys() and all(
            _same_value(left[key], right[key], depth + 1) for key in left
        )
    return left == right


def _safe_json_value(value: Any, depth: int = 0) -> bool:
    if depth > MAX_DEPTH:
        return False
    if value is None or type(value) in (bool, int):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is str:
        return len(value) <= MAX_STRING
    if type(value) is list:
        return len(value) <= MAX_ITEMS and all(
            _safe_json_value(item, depth + 1) for item in value
        )
    if type(value) is dict:
        return len(value) <= MAX_ITEMS and all(
            type(key) is str and len(key) <= MAX_ID and _safe_json_value(item, depth + 1)
            for key, item in value.items()
        )
    return False


def _precision_meta_weaker(base: dict[str, Any], revised: dict[str, Any]) -> bool:
    for key in _PRECISION_KEYS:
        if key in base:
            raw = base[key]
            if type(raw) is not int or raw < 0:
                continue
            newer = revised.get(key)
            if type(newer) is not int or newer < 0 or newer < raw:
                return True
    for key in _TOLERANCE_KEYS:
        if key in base:
            raw = base[key]
            if type(raw) is bool or type(raw) not in (int, float):
                continue
            if type(raw) is float and not math.isfinite(raw):
                continue
            amended = revised.get(key)
            if type(amended) is bool or type(amended) not in (int, float):
                return True
            if type(amended) is float and not math.isfinite(amended):
                return True
            if amended > raw:
                return True
    return False


def _context_precision_lowered(context: dict[str, Any]) -> bool:
    pairs: list[tuple[Any, Any]] = []
    for left_key, right_key in _PRECISION_PAIRS:
        if left_key in context or right_key in context:
            pairs.append((context.get(left_key), context.get(right_key)))
    raw = context.get("precision")
    if type(raw) is dict:
        for left_key, right_key in (
            ("from", "to"),
            ("base", "revised"),
            ("base_precision", "revised_precision"),
        ):
            if left_key in raw or right_key in raw:
                pairs.append((raw.get(left_key), raw.get(right_key)))
    for left, right in pairs:
        if left is None or right is None:
            return True
        if type(left) is bool or type(right) is bool:
            return True
        if type(left) is int and type(right) is int:
            if right < left:
                return True
            continue
        if type(left) in (int, float) and type(right) in (int, float):
            if type(left) is float and not math.isfinite(left):
                return True
            if type(right) is float and not math.isfinite(right):
                return True
            if right > left:
                return True
            continue
        return True
    return False


def _context_versions_equivalent(context: dict[str, Any]) -> bool:
    pairs: list[tuple[Any, Any]] = []
    for left_key, right_key in _VERSION_PAIRS:
        if left_key in context or right_key in context:
            pairs.append((context.get(left_key), context.get(right_key)))
    for container_key in ("test_revision", "revision", "version"):
        container = context.get(container_key)
        if type(container) is dict:
            for left_key, right_key in (
                ("from_version", "to_version"),
                ("from", "to"),
                ("base_version", "revised_version"),
            ):
                if left_key in container or right_key in container:
                    pairs.append((container.get(left_key), container.get(right_key)))
    for left, right in pairs:
        if type(left) is not str or type(right) is not str:
            return False
        if not VERSION_PATTERN.fullmatch(left) or not VERSION_PATTERN.fullmatch(right):
            return False
        if left == right:
            return False
    return True


def _context_acceptance_ids(context: dict[str, Any]) -> tuple[list[str], bool]:
    if "acceptance_ids" not in context or context.get("acceptance_ids") is None:
        return [], True
    raw = context.get("acceptance_ids")
    if type(raw) is not list or len(raw) > MAX_CASES:
        return [], False
    result: list[str] = []
    for item in raw:
        if not _safe_text(item):
            return [], False
        if item in result:
            return [], False
        result.append(item)
    return result, True


def _case_acceptance_ids(case: dict[str, Any]) -> list[str] | None:
    result: list[str] = []
    if "acceptance_ids" in case:
        raw = case.get("acceptance_ids")
        if type(raw) is not list or len(raw) > MAX_CASES:
            return None
        for item in raw:
            if not _safe_text(item):
                return None
            if item not in result:
                result.append(item)
    if "acceptance_id" in case:
        single = case.get("acceptance_id")
        if not _safe_text(single):
            return None
        if single not in result:
            result.append(single)
    return result


def _pair_cases(
    base: list[Any],
    revised: list[Any],
) -> tuple[list[tuple[int, dict[str, Any], dict[str, Any] | None]], set[int]]:
    revised_by_name: dict[str, int] = {}
    duplicate_names: set[str] = set()
    for index, case in enumerate(revised):
        if type(case) is dict and _safe_text(case.get("name")):
            name = case["name"]
            if name in revised_by_name:
                duplicate_names.add(name)
            revised_by_name[name] = index
    used: set[int] = set()
    pairs: list[tuple[int, dict[str, Any], dict[str, Any] | None]] = []
    for index, case in enumerate(base):
        matched_index: int | None = None
        if type(case) is dict:
            name = case.get("name")
            if (
                _safe_text(name)
                and name not in duplicate_names
                and name in revised_by_name
                and revised_by_name[name] not in used
            ):
                matched_index = revised_by_name[name]
            elif (
                index < len(revised)
                and index not in used
                and type(revised[index]) is dict
            ):
                matched_index = index
        revised_case = revised[matched_index] if matched_index is not None else None
        if matched_index is not None:
            used.add(matched_index)
        pairs.append((index, case, revised_case))
    return pairs, used


def _step_signature(step: Any) -> Any:
    if type(step) is not dict:
        return None
    action = step.get("action")
    selector = step.get("selector")
    value = step.get("value", "") if action in ("select", "fill") else ""
    if type(value) is not str:
        return ("invalid_value", type(value).__name__)
    return (action, selector, value)


def _check_expected_object(
    base: Any,
    revised: Any,
    reasons: list[str],
    checks: dict[str, bool],
    assertions_state: list[bool],
) -> None:
    if type(base) is not dict:
        _degrade(reasons, checks, "assertion_fields", "invalid_case_structure")
        assertions_state[0] = False
        return
    if type(revised) is not dict:
        _drop_assertion(reasons, checks, "missing_expected_assertion")
        assertions_state[0] = False
        return
    for key in base:
        if type(key) is str and len(key) > MAX_ID:
            _degrade(reasons, checks, "assertion_fields", "invalid_case_structure")
            assertions_state[0] = False
            continue
        if key not in revised:
            _drop_assertion(reasons, checks, "dropped_assertion_field")
            assertions_state[0] = False
            continue
        base_value = base[key]
        revised_value = revised[key]
        if not _safe_json_value(base_value) or not _safe_json_value(revised_value):
            _degrade(reasons, checks, "types", "field_type_changed")
            continue
        same_type, dropped_nested, lowered_precision = _compare_value_shape(
            base_value, revised_value, 0,
        )
        if dropped_nested:
            _drop_assertion(reasons, checks, "dropped_assertion_field")
            assertions_state[0] = False
        if not same_type:
            _degrade(reasons, checks, "types", "field_type_changed")
        if lowered_precision:
            _lowered_precision(reasons, checks)


def _check_precision_metadata(
    base: dict[str, Any],
    revised: Any,
    reasons: list[str],
    checks: dict[str, bool],
) -> None:
    if type(revised) is not dict:
        return
    if _precision_meta_weaker(base, revised):
        _lowered_precision(reasons, checks)


def evaluate_test_revision(
    base_cases: list[dict[str, Any]],
    revised_cases: list[dict[str, Any]],
    context: dict[str, Any] | None,
) -> dict[str, Any]:
    """检查测试纠错版本是否独立、保留全部断言并满足六项等价检查。"""
    reasons: list[str] = []
    checks = {name: True for name in EQUIVALENCE_CHECKS}
    assertions_state = [True]

    ctx = {} if context is None else context
    if type(ctx) is not dict:
        return _revision_result(
            allowed=False,
            reasons=["invalid_context"],
            equiv_checks=[],
            assertions_preserved=False,
            independent=False,
        )

    independent = ctx.get("independent") is True
    if not independent:
        _add_reason(reasons, "missing_independent_evidence")

    if not _context_versions_equivalent(ctx):
        _add_reason(reasons, "non_equivalent_version")

    context_ids, context_ids_ok = _context_acceptance_ids(ctx)
    if not context_ids_ok:
        raw_ids = ctx.get("acceptance_ids")
        if (
            type(raw_ids) is list
            and raw_ids
            and all(_safe_text(item) for item in raw_ids)
            and len(raw_ids) != len(set(raw_ids))
        ):
            _degrade(reasons, checks, "acceptance_ids", "duplicate_acceptance_ids")
        else:
            _degrade(reasons, checks, "acceptance_ids", "invalid_acceptance_ids")

    if _context_precision_lowered(ctx):
        _lowered_precision(reasons, checks)

    if type(base_cases) is not list or type(revised_cases) is not list:
        _add_reason(reasons, "invalid_case_structure")
        return _revision_result(
            allowed=False,
            reasons=reasons,
            equiv_checks=[],
            assertions_preserved=False,
            independent=independent,
        )
    if (
        not base_cases
        or len(base_cases) > MAX_CASES
        or len(revised_cases) > MAX_CASES
    ):
        _add_reason(reasons, "invalid_case_structure")
        return _revision_result(
            allowed=False,
            reasons=reasons,
            equiv_checks=[],
            assertions_preserved=False,
            independent=independent,
        )

    invalid_base_or_revised = False
    for case in base_cases:
        if (
            type(case) is not dict
            or not _safe_text(case.get("name"))
            or type(case.get("steps")) is not list
            or not case.get("steps")
            or len(case["steps"]) > MAX_STEPS
            or type(case.get("expected")) is not dict
        ):
            _add_reason(reasons, "invalid_case_structure")
            invalid_base_or_revised = True
    for case in revised_cases:
        if (
            type(case) is not dict
            or not _safe_text(case.get("name"))
            or type(case.get("steps")) is not list
            or len(case.get("steps", [])) > MAX_STEPS
        ):
            _add_reason(reasons, "invalid_case_structure")
            invalid_base_or_revised = True
    if invalid_base_or_revised:
        return _revision_result(
            allowed=False,
            reasons=reasons,
            equiv_checks=[],
            assertions_preserved=False,
            independent=independent,
        )

    path_replacement_verified = (
        ctx.get("path_replacement_approved") is True
        and _path_replacement_evidence(ctx.get("path_replacement_evidence"))
    )

    pairs, used_revised = _pair_cases(base_cases, revised_cases)

    base_names = {
        case.get("name") for case in base_cases if type(case) is dict and _safe_text(case.get("name"))
    }
    revised_names = {
        case.get("name") for case in revised_cases if type(case) is dict and _safe_text(case.get("name"))
    }
    base_acceptance_ids: list[str] = []
    revised_acceptance_ids: list[str] = []
    any_binding = False
    for case in base_cases:
        if type(case) is not dict:
            continue
        ids = _case_acceptance_ids(case)
        if ids is None:
            _degrade(reasons, checks, "acceptance_ids", "invalid_acceptance_ids")
            continue
        if ids:
            any_binding = True
            base_acceptance_ids.extend(ids)
    for case in revised_cases:
        if type(case) is not dict:
            continue
        ids = _case_acceptance_ids(case)
        if ids is None:
            _degrade(reasons, checks, "acceptance_ids", "invalid_acceptance_ids")
            continue
        if ids:
            any_binding = True
            revised_acceptance_ids.extend(ids)

    if context_ids and (
        any(k in revised_names for k in context_ids)
        or any(k in base_names for k in context_ids)
    ):
        any_binding = True

    if context_ids and any_binding:
        covered = set(revised_acceptance_ids) | revised_names
        for required in context_ids:
            if required not in covered:
                _degrade(reasons, checks, "acceptance_ids", "acceptance_ids_missing")

    for base_index, base_case, revised_case in pairs:
        if type(base_case) is not dict:
            continue
        if revised_case is None:
            _add_reason(reasons, "case_missing")
            checks["action_paths"] = False
            checks["assertion_fields"] = False
            checks["restore_checkpoints"] = False
            assertions_state[0] = False
            continue
        if type(revised_case) is not dict:
            _add_reason(reasons, "invalid_case_structure")
            checks["action_paths"] = False
            checks["assertion_fields"] = False
            assertions_state[0] = False
            continue

        base_ids = _case_acceptance_ids(base_case)
        revised_ids = _case_acceptance_ids(revised_case)
        if base_ids is None or revised_ids is None:
            _degrade(reasons, checks, "acceptance_ids", "invalid_acceptance_ids")
        elif base_ids and not set(base_ids) <= set(revised_ids or []):
            _degrade(reasons, checks, "acceptance_ids", "acceptance_ids_changed")

        base_steps = base_case.get("steps")
        revised_steps = revised_case.get("steps")
        if type(base_steps) is not list or type(revised_steps) is not list:
            _degrade(reasons, checks, "action_paths", "invalid_case_structure")
            assertions_state[0] = False
            continue

        _check_precision_metadata(base_case, revised_case, reasons, checks)

        if len(revised_steps) < len(base_steps):
            _shortened_steps(reasons, checks)
        base_signatures = [_step_signature(step) for step in base_steps]
        revised_signatures = [_step_signature(step) for step in revised_steps]
        if any(signature is None for signature in base_signatures) or any(
            signature is None for signature in revised_signatures
        ):
            _degrade(reasons, checks, "action_paths", "invalid_case_structure")
        else:
            changed = base_signatures != revised_signatures
            if changed and len(revised_steps) >= len(base_steps):
                if not path_replacement_verified:
                    _degrade(reasons, checks, "action_paths", "path_replacement_unverified")

        for position, base_step in enumerate(base_steps):
            if type(base_step) is not dict:
                _degrade(reasons, checks, "assertion_fields", "invalid_case_structure")
                assertions_state[0] = False
                continue
            revised_step = revised_steps[position] if position < len(revised_steps) else None
            _check_precision_metadata(base_step, revised_step, reasons, checks)
            if "expected" not in base_step:
                continue
            if type(revised_step) is not dict or "expected" not in revised_step:
                _drop_assertion(reasons, checks, "missing_expected_assertion")
                assertions_state[0] = False
                continue
            _check_expected_object(
                base_step["expected"],
                revised_step.get("expected"),
                reasons,
                checks,
                assertions_state,
            )

        _check_expected_object(
            base_case.get("expected"),
            revised_case.get("expected"),
            reasons,
            checks,
            assertions_state,
        )

        base_restore = base_case.get("restoreAfter")
        revised_restore = revised_case.get("restoreAfter")
        if base_restore is not None or revised_restore is not None:
            if base_restore != revised_restore or base_case.get("resumeOnly") != revised_case.get("resumeOnly"):
                _degrade(reasons, checks, "restore_checkpoints", "restore_checkpoint_changed")
            elif type(base_restore) is int and 1 <= base_restore <= len(base_steps):
                revised_checkpoint = (
                    revised_steps[base_restore - 1]
                    if base_restore <= len(revised_steps)
                    else None
                )
                if (
                    type(revised_checkpoint) is not dict
                    or type(revised_checkpoint.get("expected")) is not dict
                ):
                    _degrade(
                        reasons, checks, "restore_checkpoints", "restore_checkpoint_changed",
                    )
            elif base_restore is not None:
                _degrade(reasons, checks, "restore_checkpoints", "restore_checkpoint_changed")

    equiv_checks = [name for name in EQUIVALENCE_CHECKS if checks[name]]
    allowed = (
        not reasons
        and independent
        and assertions_state[0]
        and all(checks.values())
    )
    if not allowed and not reasons:
        _add_reason(reasons, "not_equivalent")
    return _revision_result(
        allowed=allowed,
        reasons=reasons,
        equiv_checks=equiv_checks,
        assertions_preserved=assertions_state[0],
        independent=independent,
    )


def _path_replacement_evidence(value: Any) -> bool:
    if value is True:
        return True
    if type(value) is dict:
        return value.get("independent") is True or value.get("verified") is True
    return False


def _relation_field_name(spec: Any) -> str | None:
    if _safe_text(spec) and _SAFE_FIELD.fullmatch(spec):
        return spec
    if type(spec) is dict:
        for key in ("field", "name", "key", "path", "observable", "input"):
            candidate = spec.get(key)
            if _safe_text(candidate) and _SAFE_FIELD.fullmatch(candidate):
                return candidate
    return None


def _lookup_value(mapping: dict[str, Any], field: str) -> tuple[Any, bool]:
    if field in mapping:
        return mapping[field], True
    for container in ("input", "inputs", "observable", "observables", "state", "properties"):
        nested = mapping.get(container)
        if type(nested) is dict and field in nested:
            return nested[field], True
    if "." in field:
        cursor: Any = mapping
        for part in field.split("."):
            if type(cursor) is not dict or part not in cursor:
                return None, False
            cursor = cursor[part]
        return cursor, True
    return None, False


def _numeric_value(value: Any) -> float | int | None:
    if type(value) is bool or type(value) not in (int, float):
        return None
    if type(value) is float and not math.isfinite(value):
        return None
    return value


def _close_enough(expected: float | int, actual: float | int) -> bool:
    if type(expected) is int and type(actual) is int:
        return expected == actual
    scale = max(1.0, abs(float(expected)), abs(float(actual)))
    return abs(float(expected) - float(actual)) <= 1e-9 * scale


def _metamorphic_report(status: str, effect: str, relation: str) -> dict[str, Any]:
    return {
        "schema": METAMORPHIC_REPORT_SCHEMA,
        "status": status,
        "effect": effect,
        "relation": relation,
    }


def _precondition_container(relation: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    raw = relation.get("precondition")
    if raw is None:
        return {}, True
    if raw is False:
        return {}, False
    if raw is True:
        return {}, True
    if type(raw) is dict:
        return raw, True
    if type(raw) is list and all(type(item) is str for item in raw):
        return {"kind": raw}, True
    return {}, False


def _scaling_parameter(
    relation: dict[str, Any],
    precondition: dict[str, Any],
) -> tuple[str | None, float | int | None, bool]:
    """返回 (参数类型 factor/delta, 数值, 参数存在)。"""
    for key in ("factor", "scale", "ratio", "multiplier", "scale_factor"):
        if key in precondition:
            value = _numeric_value(precondition[key])
            if value is None or value <= 0:
                return key, None, True
            return "factor", value, True
        if key in relation:
            value = _numeric_value(relation[key])
            if value is None or value <= 0:
                return key, None, True
            return "factor", value, True
    for key in ("delta", "shift", "offset", "add"):
        if key in precondition:
            value = _numeric_value(precondition[key])
            return "delta", value, True
        if key in relation:
            value = _numeric_value(relation[key])
            return "delta", value, True
    for key in ("input_factor", "input_scale"):
        if key in precondition:
            value = _numeric_value(precondition[key])
            if value is None or value <= 0:
                return key, None, True
            return "factor", value, True
    for key in ("input_delta", "input_shift"):
        if key in precondition:
            value = _numeric_value(precondition[key])
            return "delta", value, True
    return None, None, False


def _precondition_satisfied(
    precondition: dict[str, Any],
    input_before: Any,
    input_after: Any,
    observable_before: Any,
    observable_after: Any,
) -> bool:
    def flag(*keys: str) -> bool | None:
        for key in keys:
            if key in precondition:
                value = precondition[key]
                if type(value) is not bool:
                    return None
                return value
        return False

    positive_input = flag("input_positive", "positive", "require_positive_input")
    if positive_input is None:
        return False
    if positive_input:
        for value in (input_before, input_after):
            numeric = _numeric_value(value)
            if numeric is None or numeric <= 0:
                return False

    for key in ("min_input", "min", "min_value"):
        if key in precondition:
            bound = _numeric_value(precondition[key])
            if bound is None:
                return False
            for value in (input_before, input_after):
                numeric = _numeric_value(value)
                if numeric is None or numeric < bound:
                    return False
    for key in ("max_input", "max", "max_value"):
        if key in precondition:
            bound = _numeric_value(precondition[key])
            if bound is None:
                return False
            for value in (input_before, input_after):
                numeric = _numeric_value(value)
                if numeric is None or numeric > bound:
                    return False

    non_negative = flag(
        "output_non_negative", "non_negative_output", "output_not_negative",
    )
    if non_negative is None:
        return False
    if non_negative:
        for value in (observable_before, observable_after):
            numeric = _numeric_value(value)
            if numeric is None or numeric < 0:
                return False

    for key in ("kind", "type", "condition", "require", "requires",
                "input_condition", "output_condition"):
        if key not in precondition:
            continue
        token = precondition[key]
        if type(token) is str:
            tokens = [token]
        elif type(token) is list and all(type(item) is str for item in token):
            tokens = token
        else:
            return False
        for item in tokens:
            normalized = item.strip().lower()
            if normalized in ("positive_input", "input_positive", "positive"):
                for value in (input_before, input_after):
                    numeric = _numeric_value(value)
                    if numeric is None or numeric <= 0:
                        return False
            elif normalized in ("input_changed", "variant_changed"):
                if _same_value(input_before, input_after):
                    return False
            elif normalized in (
                "non_negative_output", "output_non_negative", "output_not_negative",
            ):
                for value in (observable_before, observable_after):
                    numeric = _numeric_value(value)
                    if numeric is None or numeric < 0:
                        return False
            elif normalized in ("linear", "linear_shift", "scaling", "scale"):
                continue
            else:
                return False

    for key in ("input_factor", "input_scale"):
        if key in precondition:
            factor = _numeric_value(precondition[key])
            if factor is None or factor <= 0:
                return False
            left = _numeric_value(input_before)
            right = _numeric_value(input_after)
            if left is None or right is None or not _close_enough(left * factor, right):
                return False
    for key in ("input_delta", "input_shift"):
        if key in precondition:
            delta = _numeric_value(precondition[key])
            if delta is None:
                return False
            left = _numeric_value(input_before)
            right = _numeric_value(input_after)
            if left is None or right is None or not _close_enough(left + delta, right):
                return False
    return True


def evaluate_metamorphic_relation(
    relation: dict[str, Any],
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    """评估显式变形关系，缺字段、缺前置条件或非法变体一律返回 insufficient。"""
    if type(relation) is not dict:
        raise ValueError("变形关系必须为对象")
    raw_relation = relation.get("relation")
    relation_kind: str | None = None
    if type(raw_relation) is str:
        relation_kind = _RELATION_ALIASES.get(raw_relation.lower())

    raw_effect = relation.get("expected_effect")
    expected_effect: str | None = None
    if type(raw_effect) is str:
        expected_effect = _EFFECT_ALIASES.get(raw_effect.lower())
        if expected_effect is None:
            return _metamorphic_report("insufficient", "unknown", relation_kind or "holds")

    if relation_kind is None and expected_effect is not None:
        relation_kind = {
            "changed": "changes",
            "unchanged": "holds",
            "scaled": "scales",
        }[expected_effect]
    if relation_kind is None:
        return _metamorphic_report("insufficient", "unknown", "holds")
    if expected_effect is not None and expected_effect != _EXPECTED_EFFECT_FOR_RELATION[relation_kind]:
        return _metamorphic_report("insufficient", "unknown", relation_kind)

    if type(before) is not dict or type(after) is not dict:
        return _metamorphic_report("insufficient", "unknown", relation_kind)

    input_field = _relation_field_name(relation.get("input"))
    observable_field = _relation_field_name(relation.get("observable"))
    if input_field is None or observable_field is None:
        return _metamorphic_report("insufficient", "unknown", relation_kind)

    input_before, ok_input_before = _lookup_value(before, input_field)
    input_after, ok_input_after = _lookup_value(after, input_field)
    observable_before, ok_observable_before = _lookup_value(before, observable_field)
    observable_after, ok_observable_after = _lookup_value(after, observable_field)
    if not (
        ok_input_before
        and ok_input_after
        and ok_observable_before
        and ok_observable_after
    ):
        return _metamorphic_report("insufficient", "unknown", relation_kind)
    for value in (input_before, input_after, observable_before, observable_after):
        if not _safe_json_value(value):
            return _metamorphic_report("insufficient", "unknown", relation_kind)
        if type(value) is str and len(value) > MAX_STRING:
            return _metamorphic_report("insufficient", "unknown", relation_kind)

    if _same_value(input_before, input_after):
        return _metamorphic_report("insufficient", "unknown", relation_kind)

    precondition, precondition_ok = _precondition_container(relation)
    if not precondition_ok:
        return _metamorphic_report("insufficient", "unknown", relation_kind)
    if not _precondition_satisfied(
        precondition,
        input_before,
        input_after,
        observable_before,
        observable_after,
    ):
        return _metamorphic_report("insufficient", "unknown", relation_kind)

    if relation_kind == "scales":
        param_kind, param_value, param_present = _scaling_parameter(relation, precondition)
        if not param_present or param_value is None:
            return _metamorphic_report("insufficient", "unknown", relation_kind)
        before_number = _numeric_value(observable_before)
        after_number = _numeric_value(observable_after)
        if before_number is None or after_number is None:
            return _metamorphic_report("insufficient", "unknown", relation_kind)
        if param_kind == "factor":
            if before_number == 0:
                return _metamorphic_report("insufficient", "unknown", relation_kind)
            expected = before_number * param_value
            if _close_enough(expected, after_number):
                return _metamorphic_report("satisfied", "scaled", relation_kind)
        elif param_kind == "delta":
            expected = before_number + param_value
            if _close_enough(expected, after_number):
                return _metamorphic_report("satisfied", "scaled", relation_kind)
        effect = "unchanged" if _same_value(observable_before, observable_after) else "changed"
        return _metamorphic_report("violated", effect, relation_kind)

    effect = "unchanged" if _same_value(observable_before, observable_after) else "changed"
    if relation_kind == "changes":
        status = "satisfied" if effect == "changed" else "violated"
    else:
        status = "satisfied" if effect == "unchanged" else "violated"
    return _metamorphic_report(status, effect, relation_kind)

"""W14 默认关闭的实验路由选择与脱敏反馈适配器。

纯标准库、零模型/网络/数据库调用；`visual_pipeline.generate` 仍走默认 a 路径，
b/c 仅通过显式配置接入实验编排。适配器只传递固定字段和校验后的浏览器诊断，
不读取页面原文、DOM、快照值或模型输出。
"""
from __future__ import annotations

import copy
import json
from typing import Any

from app.core.config import settings
from app.services import visual_review_budget as review_budget
from app.services import visual_w14_contracts as contracts
from app.services.visual_experiment_contract import (
    EXPERIMENT_CONTRACT_SCHEMA, bind_initial_snapshot, validate_experiment_contract,
)

ROUTES = ("a", "b", "c")
PATCH_EFFECTS = ("none", "repair", "tests", "unknown")
_ACTION_ROLES = {
    "accept": "verifier",
    "repair_page": "generator",
    "revise_tests": "arbiter",
    "replan_spec": "arbiter",
    "block": "arbiter",
    "stop_infrastructure": "operations",
    "recheck_reference": "operations",
}


def current_route() -> str:
    route = getattr(settings, "VISUAL_EXPERIMENT_ROUTE", "a")
    if route not in ROUTES:
        raise ValueError("实验路由非法")
    return route


def is_experiment_route() -> bool:
    return current_route() != "a"


def diagnostic_from_runs(runs: Any) -> dict[str, Any] | None:
    """从浏览器运行行提取首个合法的 W14 诊断；非法或缺失诊断返回 None。"""
    if type(runs) is not list:
        return None
    for row in runs:
        if type(row) is not dict:
            continue
        candidates = []
        if type(row.get("diagnostic")) is dict:
            candidates.append(row["diagnostic"])
        if type(row.get("diagnostics")) is list:
            candidates.extend(item for item in row["diagnostics"] if type(item) is dict)
        for candidate in candidates:
            try:
                contracts.validate_browser_diagnostic(candidate)
            except ValueError:
                continue
            return copy.deepcopy(candidate)
    return None


def loop_observation(diagnostic: dict[str, Any], *, fingerprint_changed: bool) -> dict[str, Any]:
    if type(fingerprint_changed) is not bool:
        raise ValueError("执行指纹标记非法")
    contracts.validate_browser_diagnostic(diagnostic)
    observation = copy.deepcopy(diagnostic)
    observation["fingerprint_changed"] = fingerprint_changed
    return observation


def unknown_observation(*, fingerprint_changed: bool) -> dict[str, Any]:
    if type(fingerprint_changed) is not bool:
        raise ValueError("执行指纹标记非法")
    return {
        "code": "unknown_error",
        "stage": "review",
        "first_divergence": True,
        "snapshot_consistent": None,
        "fingerprint_changed": fingerprint_changed,
    }


def attempt_from_diagnostic(
    diagnostic: dict[str, Any],
    *,
    fingerprint_changed: bool,
    patch_effect: str,
) -> dict[str, Any]:
    if type(fingerprint_changed) is not bool or patch_effect not in PATCH_EFFECTS:
        raise ValueError("修复尝试字段非法")
    contracts.validate_browser_diagnostic(diagnostic)
    return {
        "diagnostic_code": diagnostic["code"],
        "stage": diagnostic["stage"],
        "step_index": diagnostic["step_index"],
        "control_index": diagnostic["control_index"],
        "action": diagnostic["action"],
        "first_divergence": diagnostic["first_divergence"],
        "snapshot_consistent": diagnostic["snapshot_consistent"],
        "retryable": diagnostic["retryable"],
        "fingerprint_changed": fingerprint_changed,
        "patch_effect": patch_effect,
    }


def remaining_budget(
    *,
    calls_used: int,
    tokens_used: int,
    repairs_used: int,
    repair_limit: int,
    uncertain_tokens: int = 0,
    reserved_tokens: int = 0,
    other_calls: int = 0,
    other_tokens: int = 0,
) -> dict[str, int]:
    values = (calls_used, tokens_used, repairs_used, repair_limit,
              uncertain_tokens, reserved_tokens, other_calls, other_tokens)
    if any(type(value) is not int or value < 0 for value in values) or repair_limit < 1:
        raise ValueError("预算输入非法")
    return {
        "calls_left": max(0, review_budget.CALL_LIMIT - calls_used - other_calls),
        "tokens_left": max(
            0, review_budget.TOKEN_LIMIT - tokens_used - uncertain_tokens
            - reserved_tokens - other_tokens
        ),
        "repairs_left": max(0, repair_limit - repairs_used),
    }


def with_loop_feedback(issues: Any, feedback: Any) -> dict[str, Any]:
    """把校验后的非停止反馈附加到浏览器修复 issues；不改输入、不放行停止反馈。"""
    if type(issues) is not dict:
        raise ValueError("修复反馈必须为对象")
    contracts.validate_agent_feedback(feedback)
    if feedback["stop"] is True:
        raise ValueError("停止反馈不得进入修复")
    result = copy.deepcopy(issues)
    result["loop_feedback"] = copy.deepcopy(feedback)
    return result


def c_preflight(spec: Any, actions: Any) -> dict[str, Any]:
    return prepare_c(spec, actions, None)[0]


def prepare_c(spec: Any, actions: Any, raw_contract: Any) -> tuple[dict, dict | None]:
    """C 路共享规格预检：仅在显式调用时加载状态模型，默认 A 不触发。"""
    from app.services import visual_teaching_spec

    trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
    contracts.validate_semantic_trace(trace, spec)
    checks = visual_teaching_spec.independent_property_checks(spec, trace)
    failed = [item["code"] for item in checks if item.get("holds") is not True]
    contract = None
    if raw_contract is not None and not failed:
        contract = bind_initial_snapshot(spec, raw_contract, trace=trace)
    return {
        "spec_digest": trace["spec_digest"],
        "step_count": len(trace["steps"]),
        "property_count": len(checks),
        "all_hold": not failed,
        "failed_codes": failed,
    }, contract


def c_arbitrate(observation: Any) -> dict[str, Any]:
    """C 路仲裁入口：输出通过共享契约和角色权限校验，不发布、不改冻结测试。"""
    from app.services import visual_arbitration

    contracts.validate_arbitration_input(observation)
    decision = visual_arbitration.arbitrate(copy.deepcopy(observation))
    contracts.validate_arbitration_result(decision)
    role = _ACTION_ROLES.get(decision["action"])
    if role is None:
        if decision["action"] != "diagnose_controls":
            raise ValueError("仲裁动作无授权角色")
    elif decision["action"] not in contracts.permitted_actions(role):
        raise ValueError("仲裁动作越权")
    return copy.deepcopy(decision)


_MISSING = object()


def _same_json_value(left: Any, right: Any) -> bool:
    try:
        return json.dumps(
            left, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ) == json.dumps(
            right, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        )
    except (TypeError, ValueError):
        return False


def _checkpoint_disagreement(case, trace, rows):
    """按浏览器步号绑定语义动作。多次出现同一字段时，不能拿终态代替中间状态。"""
    steps = case["steps"]
    if not all(isinstance(s, dict) for s in steps):
        return False
    clicks = [(i, s) for i, s in enumerate(steps, 1) if s.get("action") == "click"]
    if len(clicks) != len(trace["steps"]) or not clicks or clicks[-1][0] != len(steps):
        return False
    checkpoints = {}
    previous = 0
    for (index, click), frame in zip(clicks, trace["steps"], strict=True):
        if click.get("selector") != "#w14_" + frame["action"]:
            return False
        fills = steps[previous:index - 1]
        args = {click["selector"] + "_" + k: str(v) for k, v in frame["args"].items()}
        if len(fills) != len(args) or any(
            s.get("action") != "fill" or type(s.get("selector")) is not str
            or s["selector"] not in args or args.pop(s["selector"]) != s.get("value") for s in fills
        ):
            return False
        previous = index
        last = index == len(steps)
        target = case["expected"] if last else click.get("expected")
        reference = trace["terminal_state"] if last else frame["observables"]
        if not isinstance(target, dict) or not target or any(
            k not in reference or not _same_json_value(v, reference[k]) for k, v in target.items()
        ):
            return False
        checkpoints[index] = target
    # 差异列表最多四项。只证明共同的首个反例，绝不据此推断未展示字段正确。
    if len(rows) != 4 or {r.get("width") for r in rows} != {960, 360, 390, 768}:
        return False
    first = None
    for row in rows:
        diffs = row.get("mismatches")
        if not isinstance(diffs, list) or not diffs or len(diffs) > 4:
            return False
        seen = set()
        for diff in diffs:
            if not isinstance(diff, dict):
                return False
            index, key = diff.get("index"), diff.get("key")
            if (type(index) is not int or type(key) is not str or key not in checkpoints.get(index, {})
                    or (index, key) in seen):
                return False
            if not seen:
                witness = (index, key, diff.get("actual"))
                if first is not None and first != witness:
                    return False
                first = witness
            seen.add((index, key))
            value = checkpoints[index][key]
            try:
                if not _same_json_value(json.loads(diff["expected"]), value):
                    return False
                actual = diff["actual"]
                if actual != "未上报该字段" and _same_json_value(json.loads(actual), value):
                    return False
            except (KeyError, TypeError, ValueError):
                return False
    return True


def c_observation(
    spec: Any,
    semantic_cases: Any,
    frozen_cases: Any,
    runs: Any,
) -> dict[str, Any] | None:
    """由冻结规格轨迹和浏览器差异派生 C 路仲裁输入；证据不足返回 None，不猜答案。"""
    from app.services import visual_teaching_spec
    from app.services.visual_mismatch_audit import align_rows

    contracts.validate_teaching_spec(spec)
    if type(semantic_cases) is not dict or not semantic_cases:
        return None
    if type(frozen_cases) is not list or not frozen_cases or type(runs) is not list or not runs:
        return None
    try:
        indices = align_rows(runs, frozen_cases)
    except (TypeError, ValueError):
        return None
    for row, index in zip(runs, indices):
        if type(row) is not dict or type(index) is not int or not 1 <= index <= len(frozen_cases):
            continue
        if row.get("ok") is True and row.get("matched") is not False:
            continue
        case = frozen_cases[index - 1]
        if type(case) is not dict or type(case.get("name")) is not str:
            continue
        name = case["name"]
        if name not in semantic_cases:
            continue
        semantic = semantic_cases[name]
        actions = semantic.get("actions") if type(semantic) is dict else semantic
        if type(actions) is not list:
            return None
        expected = case.get("expected")
        if type(expected) is not dict or not expected:
            return None
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
        contracts.validate_semantic_trace(trace, spec)
        checks = visual_teaching_spec.independent_property_checks(spec, trace)
        invariant_holds = all(item.get("holds") is True for item in checks)
        reference = trace["terminal_state"]
        if type(reference) is not dict or any(key not in reference for key in expected):
            return None
        reference_matches_test = all(
            _same_json_value(value, reference[key]) for key, value in expected.items()
        )
        case_rows = [
            item for item, item_index in zip(runs, indices)
            if item_index == index and type(item) is dict
        ]
        if not case_rows or any(type(item.get("matched")) is not bool for item in case_rows):
            return None
        matched_values = {item["matched"] for item in case_rows}
        if len(matched_values) != 1:
            return None
        page_matches_test = next(iter(matched_values))
        if page_matches_test:
            reference_matches_page = reference_matches_test
        elif any(isinstance(s, dict) and "expected" in s for s in (case.get("steps") or [])):
            if not _checkpoint_disagreement(case, trace, case_rows):
                return None
            reference_matches_page = False
        else:
            primary = next(
                (item for item in case_rows if item.get("width") == 960),
                case_rows[0],
            )
            mismatches = primary.get("mismatches")
            if type(mismatches) is not list or any(type(item) is not dict for item in mismatches):
                return None
            if len(mismatches) >= 4 and len(expected) >= 4:
                return None
            actual_by_key: dict[str, Any] = {}
            for diff in mismatches:
                key = diff.get("key")
                if type(key) is not str or key not in expected or key in actual_by_key:
                    return None
                actual_text = diff.get("actual")
                if type(actual_text) is not str:
                    return None
                if actual_text == "未上报该字段":
                    actual_by_key[key] = _MISSING
                    continue
                try:
                    actual_by_key[key] = json.loads(actual_text)
                except (TypeError, ValueError):
                    return None
            reference_matches_page = True
            for key, expected_value in expected.items():
                actual = actual_by_key.get(key, expected_value)
                if actual is _MISSING or not _same_json_value(actual, reference[key]):
                    reference_matches_page = False
                    break
        observation = {
            "schema": contracts.ARBITRATION_INPUT_SCHEMA,
            "page_matches_test": page_matches_test,
            "reference_matches_test": reference_matches_test,
            "reference_matches_page": reference_matches_page,
            "invariant_holds": invariant_holds,
            "control_completed": True,
            "spec_valid": True,
            "metamorphic_relation": "not_applicable",
            "http_status": None,
            "test_revision_proposal": None,
        }
        contracts.validate_arbitration_input(observation)
        return observation
    return None


async def request_loop_feedback(
    client: Any,
    *,
    student,
    attempts: list[dict[str, Any]],
    observation: dict[str, Any],
    budget: dict[str, int],
    timeout: float = 5.0,
) -> dict[str, Any]:
    """调用 Agent 默认关闭的实验反馈端点；无模型调用，响应必须是固定 schema。"""
    payload = {
        "student_id": str(student),
        "attempts": copy.deepcopy(attempts),
        "observation": copy.deepcopy(observation),
        "budget": copy.deepcopy(budget),
    }
    response = await client._post(
        "/visual-experiment/loop-feedback",
        payload,
        student=student,
        timeout=timeout,
        max_bytes=20000,
        label="W14反馈",
    )
    try:
        contracts.validate_agent_feedback(response)
    except ValueError:
        raise ValueError("W14 反馈响应非法") from None
    return copy.deepcopy(response)

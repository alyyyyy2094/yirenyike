"""W05-B 失败诊断与下一步决策纯函数。

决策严格按以下优先级执行，组合信号不按错误文本关键词猜测：
1. HTTP 状态或明确环境/取消/限流类错误直接 stop，保留具体根因；未知错误同样 stop。
2. reference_execution、reference_fields、reference_count 仅允许首次 recheck_reference；
   reference_value、oracle_conflict 直接 stop 并要求独立裁决，禁止依据应用观测修改预期。
3. 明确错误分类映射 replan、regenerate、recheck_tests 或 repair。运行记录只有出现
   明确失败细节（布局溢出/遮挡、匹配失败或差异列表）且不存在冲突证据时才判为
   artifact_invalid；ok=false 但无失败细节视为证据不足。503 不推断代码截断。
4. browser 非空运行全部通过且无失败细节时才进入 review。review 仅在 expected_ids
   非空且唯一、checks 一一覆盖、verdict 与各检查一致、非空 runs 全部 ok 且无冲突证据
   时才 accept（仅表示本阶段通过）。无 fail 且 verdict/检查为 unknown 时允许一次
   supplement；明确 fail 且失败检查均带非空理由时才允许 repair；缺项、重复、矛盾、
   空运行和缺失理由直接 stop。
5. 除 stop/accept 外均先检查同根因重复次数：recheck_reference 与 supplement 在已有
   同根因记录（same_failure_count>=1）时立即 stop，其余动作达到 2 时 stop。随后检查
   预算：一般动作 calls_left>=2，review 仅需 calls_left>=1；tokens_left 与
   seconds_left 必须分别覆盖 next 加 reserve（等于边界允许）；repair/regenerate 与
   supplement 还分别需要修复机会和补测机会。预算不足 stop 并保留根因。
"""
from __future__ import annotations

import re
from typing import Any

PHASES = ("plan", "compose", "tests", "reference", "browser", "review", "repair")
ACTIONS = (
    "stop",
    "accept",
    "recheck_reference",
    "replan",
    "regenerate",
    "recheck_tests",
    "repair",
    "supplement",
    "review",
)
CHECK_STATUSES = ("pass", "fail", "unknown")
VERDICTS = ("pass", "fail", "unknown")

BUDGET_FIELDS = (
    "calls_left",
    "tokens_left",
    "seconds_left",
    "repairs_left",
    "supplements_left",
    "next_tokens",
    "reserve_tokens",
    "next_seconds",
    "reserve_seconds",
)

STOP_ERROR_CATEGORIES = {
    "cancelled": "cancelled",
    "deadline": "deadline",
    "budget_exhausted": "budget_exhausted",
    "verification_unavailable": "verification_unavailable",
    "rate_limited": "rate_limited",
    "environment_error": "environment_error",
    "environment_unavailable": "environment_unavailable",
    "environment_failure": "environment_failure",
    "browser_unavailable": "browser_unavailable",
    "browser_error": "browser_error",
    "network_error": "network_error",
    "service_unavailable": "service_unavailable",
    "timeout": "timeout",
    "http_401": "http_401",
    "http_403": "http_403",
    "http_429": "rate_limited",
    "401": "http_401",
    "403": "http_403",
    "429": "rate_limited",
}
REFERENCE_RECHECK_ERRORS = (
    "reference_execution",
    "reference_fields",
    "reference_count",
)
REFERENCE_STOP_ERRORS = ("reference_value", "oracle_conflict")
EXPLICIT_ACTION_ERRORS = {
    "plan_invalid": "replan",
    "compose_truncated": "regenerate",
    "tests_invalid": "recheck_tests",
    "artifact_invalid": "repair",
}
RUN_FAILURE_CATEGORIES = (
    "layout_overflow",
    "layout_obscured",
    "interaction_unchanged",
    "interaction_failed",
    "snapshot_mismatch",
    "invalid_report",
)
LIMIT_CATEGORIES = ("budget_insufficient", "repeat_limit_reached")
MAX_FAILURE_ENTRIES = 64
STOP_REASONS = frozenset({
    "cancelled",
    "deadline",
    "budget_exhausted",
    "verification_unavailable",
    "rate_limited",
    "environment_error",
    "environment_unavailable",
    "environment_failure",
    "browser_unavailable",
    "browser_error",
    "network_error",
    "service_unavailable",
    "timeout",
    "http_401",
    "http_403",
    "http_unavailable",
    "http_error",
    "requires_independent_arbitration",
    "unknown_error",
    "conflicting_run_evidence",
    "run_failure_without_detail",
    "missing_expected_ids",
    "duplicate_expected_ids",
    "missing_checks",
    "duplicate_check_ids",
    "check_coverage_mismatch",
    "missing_verdict",
    "verdict_check_mismatch",
    "missing_failure_reason",
    "missing_runs",
    "missing_evidence",
    "repeat_limit_reached",
    "budget_insufficient",
    "supplement_exhausted",
})
_SLUG = re.compile(r"[a-z][a-z0-9_]*")


def _fail(message: str) -> None:
    raise ValueError(message)


def _parse_observation(observation: Any) -> dict[str, Any]:
    if type(observation) is not dict:
        _fail("observation 必须是对象")
    if "phase" not in observation:
        _fail("observation.phase 缺失")
    phase = observation["phase"]
    if type(phase) is not str or phase not in PHASES:
        _fail("observation.phase 非法")

    error = observation.get("error")
    if error is not None and type(error) is not str:
        _fail("observation.error 类型非法")

    http_status = observation.get("http_status")
    if http_status is not None:
        if type(http_status) is not int or not 100 <= http_status <= 599:
            _fail("observation.http_status 非法")

    checks_raw = observation.get("checks", [])
    if type(checks_raw) is not list:
        _fail("observation.checks 必须是数组")
    checks = []
    for item in checks_raw:
        if type(item) is not dict:
            _fail("observation.checks 项必须是对象")
        for key in ("id", "status", "reason"):
            if key not in item:
                _fail("observation.checks 项缺少必要字段")
        check_id = item["id"]
        if type(check_id) is not str or not check_id.strip():
            _fail("observation.checks.id 非法")
        status = item["status"]
        if type(status) is not str or status not in CHECK_STATUSES:
            _fail("observation.checks.status 非法")
        reason = item["reason"]
        if type(reason) is not str:
            _fail("observation.checks.reason 必须为字符串")
        checks.append({"id": check_id, "status": status, "reason": reason})

    verdict = observation.get("verdict")
    if verdict is not None and (
        type(verdict) is not str or verdict not in VERDICTS
    ):
        _fail("observation.verdict 非法")

    expected_raw = observation.get("expected_ids", [])
    if type(expected_raw) is not list:
        _fail("observation.expected_ids 必须是数组")
    expected_ids = []
    for item in expected_raw:
        if type(item) is not str or not item.strip():
            _fail("observation.expected_ids 项非法")
        expected_ids.append(item)

    runs_raw = observation.get("runs", [])
    if type(runs_raw) is not list:
        _fail("observation.runs 必须是数组")
    runs = []
    for item in runs_raw:
        if type(item) is not dict:
            _fail("observation.runs 项必须是对象")
        if "ok" not in item or type(item["ok"]) is not bool:
            _fail("observation.runs.ok 必须为布尔值")
        if "matched" in item:
            matched = item["matched"]
            if type(matched) is not bool:
                _fail("observation.runs.matched 必须为布尔值")
        else:
            matched = None
        if "layout" in item:
            layout = item["layout"]
            if type(layout) is not dict:
                _fail("observation.runs.layout 必须是对象")
            if "overflow" in layout and type(layout["overflow"]) is not bool:
                _fail("observation.runs.layout.overflow 必须为布尔值")
            if "obscured" in layout:
                obscured = layout["obscured"]
                if type(obscured) is not list or any(
                    type(value) is not str for value in obscured
                ):
                    _fail("observation.runs.layout.obscured 必须是字符串数组")
            else:
                obscured = []
            overflow = layout.get("overflow", False)
        else:
            overflow = False
            obscured = []
        if "mismatches" in item:
            mismatches = item["mismatches"]
            if type(mismatches) is not list:
                _fail("observation.runs.mismatches 必须是数组")
        else:
            mismatches = []
        runs.append(
            {
                "ok": item["ok"],
                "matched": matched,
                "unchanged": item.get("unchanged_viewport") is True,
                "overflow": overflow,
                "obscured": obscured,
                "mismatches": mismatches,
            }
        )

    same_failure_count = observation.get("same_failure_count", 0)
    if type(same_failure_count) is not int or same_failure_count < 0:
        _fail("observation.same_failure_count 必须是非负整数")

    return {
        "phase": phase,
        "error": error,
        "http_status": http_status,
        "checks": checks,
        "verdict": verdict,
        "expected_ids": expected_ids,
        "runs": runs,
        "same_failure_count": same_failure_count,
    }


def _parse_budget(budget: Any) -> dict[str, int]:
    if type(budget) is not dict:
        _fail("budget 必须是对象")
    values = {}
    for key in BUDGET_FIELDS:
        if key not in budget:
            _fail("budget 缺少必要字段")
        value = budget[key]
        if type(value) is not int or value < 0:
            _fail("budget 字段必须是非负整数")
        values[key] = value
    return values


def _decision(category: str, action: str, reason: str) -> dict[str, Any]:
    return {
        "category": category,
        "action": action,
        "reason": reason,
        "retryable": action not in ("stop", "accept"),
    }


def _status_stop(http_status: int) -> dict[str, Any] | None:
    if 200 <= http_status < 300:
        return None
    if http_status == 401:
        return _decision("http_401", "stop", "http_401")
    if http_status == 403:
        return _decision("http_403", "stop", "http_403")
    if http_status == 429:
        return _decision("rate_limited", "stop", "rate_limited")
    if http_status >= 500 or http_status in (408, 425):
        return _decision("environment_error", "stop", "http_unavailable")
    return _decision("http_error", "stop", "http_error")


def _analyze_runs(runs: list[dict[str, Any]]) -> dict[str, Any]:
    if not runs:
        return {"state": "empty"}
    conflict = False
    layout_failure = False
    assertion_failure = False
    action_failure = False
    unchanged = False
    failed_without_detail = False
    all_ok = True
    for run in runs:
        layout_fail = bool(run["overflow"]) or bool(run["obscured"])
        mismatch_fail = bool(run["mismatches"])
        matched_fail = run["matched"] is False
        has_detail = layout_fail or mismatch_fail or matched_fail or run["unchanged"]
        unchanged = unchanged or run["unchanged"]
        if run["ok"]:
            if has_detail:
                conflict = True
        else:
            all_ok = False
            if has_detail:
                layout_failure = layout_failure or layout_fail
                assertion_failure = assertion_failure or mismatch_fail
                action_failure = action_failure or matched_fail
            else:
                failed_without_detail = True
    if conflict:
        return {"state": "conflict"}
    if layout_failure:
        return {"state": "failure", "reason": "layout_failure"}
    if assertion_failure:
        return {"state": "failure", "reason": "assertion_failure"}
    if action_failure:
        return {"state": "failure", "reason": "action_failure"}
    if unchanged and not failed_without_detail:
        return {"state": "failure", "reason": "unchanged_viewport"}
    if failed_without_detail or not all_ok:
        return {"state": "incomplete"}
    return {"state": "pass"}


def _finalize(
    category: str,
    action: str,
    reason: str,
    observation: dict[str, Any],
    budget: dict[str, int],
) -> dict[str, Any]:
    if action in ("stop", "accept"):
        return _decision(category, action, reason)

    same_failure_count = observation["same_failure_count"]
    if action in ("recheck_reference", "supplement"):
        if same_failure_count >= 1:
            return _decision(category, "stop", "repeat_limit_reached")
    elif same_failure_count >= 2:
        return _decision(category, "stop", "repeat_limit_reached")

    minimum_calls = 1 if action == "review" else 2
    if budget["calls_left"] < minimum_calls:
        return _decision(category, "stop", "budget_insufficient")
    if budget["tokens_left"] < budget["next_tokens"] + budget["reserve_tokens"]:
        return _decision(category, "stop", "budget_insufficient")
    if budget["seconds_left"] < budget["next_seconds"] + budget["reserve_seconds"]:
        return _decision(category, "stop", "budget_insufficient")
    if action in ("repair", "regenerate") and budget["repairs_left"] < 1:
        return _decision(category, "stop", "budget_insufficient")
    if action == "supplement" and budget["supplements_left"] < 1:
        return _decision(category, "stop", "budget_insufficient")
    return _decision(category, action, reason)


def _review_decision(
    observation: dict[str, Any], budget: dict[str, int]
) -> dict[str, Any]:
    expected_ids = observation["expected_ids"]
    if not expected_ids:
        return _decision("insufficient_evidence", "stop", "missing_expected_ids")
    if len(set(expected_ids)) != len(expected_ids):
        return _decision("review_invalid", "stop", "duplicate_expected_ids")

    checks = observation["checks"]
    if not checks:
        return _decision("insufficient_evidence", "stop", "missing_checks")
    check_ids = [item["id"] for item in checks]
    if len(set(check_ids)) != len(check_ids):
        return _decision("review_invalid", "stop", "duplicate_check_ids")
    if set(check_ids) != set(expected_ids):
        return _decision("review_invalid", "stop", "check_coverage_mismatch")

    verdict = observation["verdict"]
    if verdict is None:
        return _decision("insufficient_evidence", "stop", "missing_verdict")

    statuses = [item["status"] for item in checks]
    has_fail = "fail" in statuses
    all_pass = all(status == "pass" for status in statuses)

    if verdict == "pass":
        if not all_pass:
            return _decision("review_inconsistent", "stop", "verdict_check_mismatch")
        if not observation["runs"]:
            return _decision("insufficient_evidence", "stop", "missing_runs")
        return _finalize("review_passed", "accept", "review_stage_passed", observation, budget)

    if verdict == "fail":
        if not has_fail:
            return _decision("review_inconsistent", "stop", "verdict_check_mismatch")
        failed_checks = [item for item in checks if item["status"] == "fail"]
        if any(not item["reason"].strip() for item in failed_checks):
            return _decision("insufficient_evidence", "stop", "missing_failure_reason")
        return _finalize(
            "artifact_invalid",
            "repair",
            "review_failed_with_reason",
            observation,
            budget,
        )

    if has_fail or all_pass:
        return _decision("review_inconsistent", "stop", "verdict_check_mismatch")
    if not observation["runs"]:
        return _decision("insufficient_evidence", "stop", "missing_runs")
    return _finalize(
        "review_unknown",
        "supplement",
        "review_unknown_supplement",
        observation,
        budget,
    )


def run_failure_categories(row: Any) -> list[str]:
    """从单条运行记录提取固定失败类别，不保留页面正文、标识符或任意文本。"""
    if type(row) is not dict:
        return ["invalid_report"]
    found: set[str] = set()
    layout = row.get("layout")
    layout = layout if type(layout) is dict else {}
    if layout.get("overflow") is True:
        found.add("layout_overflow")
    obscured = layout.get("obscured")
    if type(obscured) is list and obscured:
        found.add("layout_obscured")
    mismatches = row.get("mismatches")
    mismatches = mismatches if type(mismatches) is list else []
    for diff in mismatches:
        if type(diff) is not dict:
            found.add("invalid_report")
            continue
        error = diff.get("error")
        if type(error) is str and error:
            if error == "控件被遮挡":
                found.add("layout_obscured")
            elif error == "交互缺少真实变化":
                found.add("interaction_unchanged")
            elif error == "快照缺失或不符合宿主协议":
                found.add("snapshot_mismatch")
            else:
                found.add("interaction_failed")
        elif any(key in diff for key in ("key", "expected", "actual")):
            found.add("snapshot_mismatch")
        else:
            found.add("invalid_report")
    if row.get("unchanged_viewport") is True:
        found.add("interaction_unchanged")
    if not found:
        found.add("invalid_report")
    return [category for category in RUN_FAILURE_CATEGORIES if category in found]


def failure_summary(
    runs: Any,
    cases: Any,
    *,
    stop: Any = None,
    stop_reason: str | None = None,
    invalid: bool = False,
) -> dict[str, Any]:
    """生成可写入 on_evidence 的脱敏摘要，仅含固定分类、宽度、用例序号和停止原因。"""
    rows = runs if type(runs) is list else []
    case_count = len(cases) if type(cases) is list else 0
    entries: list[dict[str, Any]] = []
    failed = 0
    truncated = False
    for index, row in enumerate(rows):
        if type(row) is dict and row.get("ok") is True:
            continue
        failed += 1
        categories = run_failure_categories(row)
        width = row.get("width") if type(row) is dict and type(row.get("width")) is int else None
        case_index = index % case_count + 1 if case_count else None
        for category in categories:
            if len(entries) >= MAX_FAILURE_ENTRIES:
                truncated = True
                break
            entries.append({"category": category, "width": width, "case_index": case_index})
    actions_stop = type(stop) is dict and stop.get("action") == "stop"
    reason = None
    if type(stop_reason) is str and stop_reason in STOP_REASONS and _SLUG.fullmatch(stop_reason):
        reason = stop_reason
    elif actions_stop:
        value = stop.get("reason")
        if type(value) is str and value in STOP_REASONS and _SLUG.fullmatch(value):
            reason = value
    categories = []
    for entry in entries:
        if entry["category"] not in categories:
            categories.append(entry["category"])
    if reason in LIMIT_CATEGORIES and reason not in categories:
        categories.append(reason)
    primary = entries[0]["category"] if entries else None
    if primary is None:
        if reason in LIMIT_CATEGORIES:
            primary = reason
        elif invalid or actions_stop:
            primary = "invalid_report"
    if invalid and "invalid_report" not in categories:
        categories.append("invalid_report")
    if primary and primary not in categories:
        categories.append(primary)
    return {
        "category": primary,
        "categories": categories,
        "width": entries[0]["width"] if entries else None,
        "case_index": entries[0]["case_index"] if entries else None,
        "stop_reason": reason,
        "failed": failed,
        "runs": len(rows),
        "failures": entries,
        "truncated": truncated,
    }


def diagnose(observation: Any, budget: Any) -> dict[str, Any]:
    """根据脱敏观测与剩余预算返回唯一的下一次动作。"""
    obs = _parse_observation(observation)
    funds = _parse_budget(budget)

    error = obs["error"]
    if error is not None and error in STOP_ERROR_CATEGORIES:
        category = STOP_ERROR_CATEGORIES[error]
        return _decision(category, "stop", category)

    http_status = obs["http_status"]
    if http_status is not None:
        stopped = _status_stop(http_status)
        if stopped is not None:
            return stopped

    if error is not None:
        if error in REFERENCE_RECHECK_ERRORS:
            return _finalize(
                error,
                "recheck_reference",
                "reference_retry_once",
                obs,
                funds,
            )
        if error in REFERENCE_STOP_ERRORS:
            return _decision(
                error,
                "stop",
                "requires_independent_arbitration",
            )
        if error in EXPLICIT_ACTION_ERRORS:
            return _finalize(
                error,
                EXPLICIT_ACTION_ERRORS[error],
                f"explicit_{error}",
                obs,
                funds,
            )
        return _decision("unknown_error", "stop", "unknown_error")

    run_state = _analyze_runs(obs["runs"])
    if run_state["state"] == "conflict":
        return _decision(
            "conflicting_evidence",
            "stop",
            "conflicting_run_evidence",
        )
    if run_state["state"] == "failure":
        return _finalize(
            "artifact_invalid",
            "repair",
            run_state["reason"],
            obs,
            funds,
        )
    if run_state["state"] == "incomplete":
        return _decision(
            "insufficient_evidence",
            "stop",
            "run_failure_without_detail",
        )

    phase = obs["phase"]
    if phase == "browser":
        if not obs["runs"]:
            return _decision("insufficient_evidence", "stop", "missing_runs")
        return _finalize(
            "browser_passed",
            "review",
            "browser_all_passed",
            obs,
            funds,
        )
    if phase == "review":
        return _review_decision(obs, funds)
    return _decision("insufficient_evidence", "stop", "missing_evidence")

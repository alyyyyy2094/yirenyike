import copy
import json
import re

import pytest

from app.services.visual_diagnosis import ACTIONS, diagnose


def make_budget(**overrides):
    budget = {
        "calls_left": 4,
        "tokens_left": 1000,
        "seconds_left": 500,
        "repairs_left": 2,
        "supplements_left": 2,
        "next_tokens": 100,
        "reserve_tokens": 50,
        "next_seconds": 20,
        "reserve_seconds": 10,
    }
    budget.update(overrides)
    return budget


def make_check(check_id="c1", status="pass", reason="已验证"):
    return {"id": check_id, "status": status, "reason": reason}


def make_run(
    *,
    ok=True,
    matched=True,
    overflow=False,
    obscured=None,
    mismatches=None,
    include_layout=True,
):
    run = {"ok": ok}
    if matched is not None:
        run["matched"] = matched
    if mismatches is not None:
        run["mismatches"] = mismatches
    if include_layout:
        run["layout"] = {
            "overflow": overflow,
            "obscured": [] if obscured is None else obscured,
        }
    return run


def make_review(
    *,
    expected_ids=None,
    checks=None,
    verdict="pass",
    runs=None,
    **extra
):
    observation = {
        "phase": "review",
        "expected_ids": ["c1"] if expected_ids is None else expected_ids,
        "checks": [make_check()] if checks is None else checks,
        "verdict": verdict,
        "runs": [make_run()] if runs is None else runs,
    }
    observation.update(extra)
    return observation


def assert_decision(result, category=None, action=None, reason=None):
    assert set(result) == {"category", "action", "reason", "retryable"}
    assert type(result["category"]) is str
    assert type(result["action"]) is str
    assert type(result["reason"]) is str
    assert type(result["retryable"]) is bool
    assert re.fullmatch(r"[a-z][a-z0-9_]*", result["category"])
    assert re.fullmatch(r"[a-z][a-z0-9_]*", result["reason"])
    assert result["action"] in ACTIONS
    assert result["retryable"] is (result["action"] not in ("stop", "accept"))
    if category is not None:
        assert result["category"] == category
    if action is not None:
        assert result["action"] == action
    if reason is not None:
        assert result["reason"] == reason


def test_review_complete_pass_accepts_without_release_or_budget_use():
    observation = make_review(
        expected_ids=["c1", "c2"],
        checks=[
            make_check("c1", "pass", "证据充分"),
            make_check("c2", "pass", "证据充分"),
        ],
        verdict="pass",
        runs=[
            make_run(
                overflow=False,
                obscured=[],
                mismatches=[],
                matched=True,
            )
        ],
    )
    zero_budget = make_budget(
        calls_left=0,
        tokens_left=0,
        seconds_left=0,
        repairs_left=0,
        supplements_left=0,
        next_tokens=0,
        reserve_tokens=0,
        next_seconds=0,
        reserve_seconds=0,
    )
    result = diagnose(observation, zero_budget)
    assert_decision(
        result,
        category="review_passed",
        action="accept",
        reason="review_stage_passed",
    )
    assert result["retryable"] is False

    minimal = make_review(
        expected_ids=["c1"],
        checks=[make_check("c1", "pass", "ok")],
        verdict="pass",
        runs=[{"ok": True}],
    )
    assert_decision(
        diagnose(minimal, zero_budget),
        category="review_passed",
        action="accept",
    )


def test_three_incidents_unknown_review_reference_conflict_and_rate_limit():
    unknown = make_review(
        expected_ids=["c1"],
        checks=[make_check("c1", "unknown", "缺少运行证据")],
        verdict="unknown",
        runs=[make_run()],
    )
    first = diagnose(unknown, make_budget())
    assert_decision(
        first,
        category="review_unknown",
        action="supplement",
        reason="review_unknown_supplement",
    )
    assert first["action"] != "repair"

    repeat = diagnose({**unknown, "same_failure_count": 1}, make_budget())
    assert_decision(
        repeat,
        category="review_unknown",
        action="stop",
        reason="repeat_limit_reached",
    )
    assert repeat["action"] not in ("repair", "supplement")

    limited = diagnose({**unknown, "http_status": 429}, make_budget())
    assert_decision(
        limited,
        category="rate_limited",
        action="stop",
        reason="rate_limited",
    )
    assert limited["action"] not in ("repair", "supplement", "review")

    reference = diagnose(
        {"phase": "reference", "error": "reference_value"},
        make_budget(),
    )
    assert_decision(
        reference,
        category="reference_value",
        action="stop",
        reason="requires_independent_arbitration",
    )

    conflict = diagnose(
        {"phase": "reference", "error": "oracle_conflict"},
        make_budget(),
    )
    assert_decision(
        conflict,
        category="oracle_conflict",
        action="stop",
        reason="requires_independent_arbitration",
    )


@pytest.mark.parametrize(
    "error",
    ["reference_execution", "reference_fields", "reference_count"],
)
def test_reference_recheck_only_once_per_same_failure(error):
    observation = {"phase": "reference", "error": error}
    first = diagnose(observation, make_budget())
    assert_decision(
        first,
        category=error,
        action="recheck_reference",
        reason="reference_retry_once",
    )
    repeated = diagnose(
        {**observation, "same_failure_count": 1},
        make_budget(),
    )
    assert_decision(
        repeated,
        category=error,
        action="stop",
        reason="repeat_limit_reached",
    )


@pytest.mark.parametrize(
    "error,action,phase",
    [
        ("plan_invalid", "replan", "plan"),
        ("compose_truncated", "regenerate", "compose"),
        ("tests_invalid", "recheck_tests", "tests"),
        ("artifact_invalid", "repair", "repair"),
    ],
)
def test_explicit_error_action_mapping(error, action, phase):
    result = diagnose({"phase": phase, "error": error}, make_budget())
    assert_decision(
        result,
        category=error,
        action=action,
        reason=f"explicit_{error}",
    )
    assert result["retryable"] is True


def test_unknown_503_never_infers_truncation_or_uses_message_keywords():
    stop = diagnose({"phase": "compose", "http_status": 503}, make_budget())
    assert_decision(
        stop,
        category="environment_error",
        action="stop",
        reason="http_unavailable",
    )
    assert stop["action"] != "regenerate"

    missing = diagnose({"phase": "compose"}, make_budget())
    assert_decision(
        missing,
        category="insufficient_evidence",
        action="stop",
        reason="missing_evidence",
    )

    numeric = diagnose({"phase": "compose", "error": "503"}, make_budget())
    assert_decision(
        numeric,
        category="unknown_error",
        action="stop",
        reason="unknown_error",
    )

    keyword_text = diagnose(
        {
            "phase": "compose",
            "error": "代码截断 429 timeout reference_value",
        },
        make_budget(),
    )
    assert_decision(
        keyword_text,
        category="unknown_error",
        action="stop",
        reason="unknown_error",
    )


@pytest.mark.parametrize(
    "error,category",
    [
        ("cancelled", "cancelled"),
        ("deadline", "deadline"),
        ("budget_exhausted", "budget_exhausted"),
        ("verification_unavailable", "verification_unavailable"),
        ("rate_limited", "rate_limited"),
        ("environment_error", "environment_error"),
        ("environment_unavailable", "environment_unavailable"),
        ("browser_unavailable", "browser_unavailable"),
        ("network_error", "network_error"),
        ("timeout", "timeout"),
    ],
)
def test_cancellation_environment_and_rate_limit_errors_stop(error, category):
    result = diagnose({"phase": "review", "error": error}, make_budget())
    assert_decision(
        result,
        category=category,
        action="stop",
        reason=category,
    )
    assert result["retryable"] is False


@pytest.mark.parametrize(
    "status,category,reason",
    [
        (401, "http_401", "http_401"),
        (403, "http_403", "http_403"),
        (429, "rate_limited", "rate_limited"),
        (503, "environment_error", "http_unavailable"),
        (408, "environment_error", "http_unavailable"),
        (400, "http_error", "http_error"),
        (302, "http_error", "http_error"),
    ],
)
def test_http_status_mapping(status, category, reason):
    result = diagnose({"phase": "compose", "http_status": status}, make_budget())
    assert_decision(result, category=category, action="stop", reason=reason)


def test_2xx_http_status_does_not_override_normal_decision():
    result = diagnose(
        {"phase": "compose", "http_status": 200, "error": "compose_truncated"},
        make_budget(),
    )
    assert_decision(
        result,
        category="compose_truncated",
        action="regenerate",
        reason="explicit_compose_truncated",
    )


def test_mixed_signal_priority_order():
    complete = make_review()
    result = diagnose({**complete, "http_status": 429}, make_budget())
    assert_decision(result, category="rate_limited", action="stop")

    result = diagnose(
        {**complete, "http_status": 503, "error": "compose_truncated"},
        make_budget(),
    )
    assert_decision(result, category="environment_error", action="stop")

    result = diagnose(
        {**complete, "error": "reference_value"},
        make_budget(),
    )
    assert_decision(
        result,
        category="reference_value",
        action="stop",
        reason="requires_independent_arbitration",
    )

    result = diagnose(
        {**complete, "error": "plan_invalid"},
        make_budget(),
    )
    assert_decision(
        result,
        category="plan_invalid",
        action="replan",
        reason="explicit_plan_invalid",
    )

    unknown = make_review(
        checks=[make_check("c1", "unknown", "证据不足")],
        verdict="unknown",
    )
    result = diagnose({**unknown, "error": "artifact_invalid"}, make_budget())
    assert_decision(
        result,
        category="artifact_invalid",
        action="repair",
        reason="explicit_artifact_invalid",
    )

    result = diagnose({**complete, "error": "未识别的中文错误"}, make_budget())
    assert_decision(result, category="unknown_error", action="stop")

    result = diagnose(
        {**complete, "error": "cancelled", "http_status": 429},
        make_budget(),
    )
    assert_decision(result, category="cancelled", action="stop")


def test_run_evidence_failure_conflict_and_incomplete_cases():
    failure = diagnose(
        {
            "phase": "browser",
            "runs": [make_run(ok=False, overflow=True, obscured=[])],
        },
        make_budget(),
    )
    assert_decision(
        failure,
        category="artifact_invalid",
        action="repair",
        reason="layout_failure",
    )

    obscured = diagnose(
        {
            "phase": "browser",
            "runs": [
                make_run(ok=False, overflow=False, obscured=["button-a"]),
            ],
        },
        make_budget(),
    )
    assert_decision(
        obscured,
        category="artifact_invalid",
        action="repair",
        reason="layout_failure",
    )

    matched = diagnose(
        {
            "phase": "browser",
            "runs": [make_run(ok=False, matched=False, mismatches=[])],
        },
        make_budget(),
    )
    assert_decision(
        matched,
        category="artifact_invalid",
        action="repair",
        reason="action_failure",
    )

    mismatches = diagnose(
        {
            "phase": "browser",
            "runs": [
                make_run(
                    ok=False,
                    matched=False,
                    mismatches=[{"key": "x"}],
                )
            ],
        },
        make_budget(),
    )
    assert_decision(
        mismatches,
        category="artifact_invalid",
        action="repair",
        reason="assertion_failure",
    )

    incomplete = diagnose(
        {
            "phase": "browser",
            "runs": [make_run(ok=False, matched=None)],
        },
        make_budget(),
    )
    assert_decision(
        incomplete,
        category="insufficient_evidence",
        action="stop",
        reason="run_failure_without_detail",
    )

    conflict = diagnose(
        {
            "phase": "browser",
            "runs": [
                make_run(ok=True, overflow=True),
            ],
        },
        make_budget(),
    )
    assert_decision(
        conflict,
        category="conflicting_evidence",
        action="stop",
        reason="conflicting_run_evidence",
    )

    conflict_matched = diagnose(
        {
            "phase": "review",
            "expected_ids": ["c1"],
            "checks": [make_check("c1", "pass", "ok")],
            "verdict": "pass",
            "runs": [make_run(ok=True, matched=False, mismatches=[])],
        },
        make_budget(),
    )
    assert_decision(
        conflict_matched,
        category="conflicting_evidence",
        action="stop",
        reason="conflicting_run_evidence",
    )

    partial_failure = diagnose(
        {
            "phase": "browser",
            "runs": [
                make_run(ok=True, matched=None),
                make_run(ok=False, overflow=True),
            ],
        },
        make_budget(),
    )
    assert_decision(
        partial_failure,
        category="artifact_invalid",
        action="repair",
        reason="layout_failure",
    )


def test_review_failure_with_run_evidence_repairs_instead_of_accepting():
    observation = make_review(
        verdict="pass",
        runs=[make_run(ok=False, overflow=True)],
    )
    result = diagnose(observation, make_budget())
    assert_decision(
        result,
        category="artifact_invalid",
        action="repair",
        reason="layout_failure",
    )


@pytest.mark.parametrize(
    "observation,reason",
    [
        (make_review(expected_ids=[]), "missing_expected_ids"),
        (
            make_review(
                expected_ids=["c1", "c1"],
                checks=[make_check("c1", "pass", "ok")],
            ),
            "duplicate_expected_ids",
        ),
        (make_review(expected_ids=["c1"], checks=[]), "missing_checks"),
        (
            make_review(
                expected_ids=["c1"],
                checks=[
                    make_check("c1", "pass", "a"),
                    make_check("c1", "pass", "b"),
                ],
            ),
            "duplicate_check_ids",
        ),
        (
            make_review(
                expected_ids=["c1", "c2"],
                checks=[make_check("c1", "pass", "ok")],
            ),
            "check_coverage_mismatch",
        ),
        (
            make_review(
                expected_ids=["c1"],
                checks=[
                    make_check("c1", "pass", "ok"),
                    make_check("c2", "pass", "ok"),
                ],
            ),
            "check_coverage_mismatch",
        ),
        (make_review(verdict=None), "missing_verdict"),
        (
            make_review(
                checks=[make_check("c1", "fail", "失败")],
                verdict="pass",
            ),
            "verdict_check_mismatch",
        ),
        (
            make_review(
                checks=[make_check("c1", "unknown", "缺证据")],
                verdict="pass",
            ),
            "verdict_check_mismatch",
        ),
        (
            make_review(
                checks=[make_check("c1", "pass", "ok")],
                verdict="fail",
            ),
            "verdict_check_mismatch",
        ),
        (
            make_review(
                checks=[make_check("c1", "unknown", "缺证据")],
                verdict="fail",
            ),
            "verdict_check_mismatch",
        ),
        (
            make_review(
                checks=[make_check("c1", "fail", "失败")],
                verdict="unknown",
            ),
            "verdict_check_mismatch",
        ),
        (
            make_review(
                checks=[make_check("c1", "pass", "ok")],
                verdict="unknown",
            ),
            "verdict_check_mismatch",
        ),
        (
            make_review(
                checks=[make_check("c1", "fail", "")],
                verdict="fail",
            ),
            "missing_failure_reason",
        ),
        (
            make_review(
                checks=[make_check("c1", "fail", "   ")],
                verdict="fail",
            ),
            "missing_failure_reason",
        ),
        (make_review(verdict="pass", runs=[]), "missing_runs"),
        (
            make_review(
                checks=[make_check("c1", "unknown", "缺证据")],
                verdict="unknown",
                runs=[],
            ),
            "missing_runs",
        ),
        (
            {"phase": "browser", "runs": []},
            "missing_runs",
        ),
    ],
)
def test_review_partial_duplicate_and_contradictory_evidence_stops(
    observation, reason
):
    result = diagnose(observation, make_budget())
    assert_decision(result, action="stop", reason=reason)
    assert result["retryable"] is False


def test_review_fail_repair_requires_nonempty_reason_and_supports_empty_runs():
    fail_ok = make_review(
        checks=[make_check("c1", "fail", "算法结果不一致")],
        verdict="fail",
        runs=[],
    )
    result = diagnose(fail_ok, make_budget())
    assert_decision(
        result,
        category="artifact_invalid",
        action="repair",
        reason="review_failed_with_reason",
    )

    mixed_fail = make_review(
        expected_ids=["c1", "c2"],
        checks=[
            make_check("c1", "fail", "核心条件失败"),
            make_check("c2", "unknown", "缺少证据"),
        ],
        verdict="fail",
        runs=[],
    )
    result = diagnose(mixed_fail, make_budget())
    assert_decision(
        result,
        category="artifact_invalid",
        action="repair",
        reason="review_failed_with_reason",
    )


def test_review_unknown_supplement_once_and_mixed_pass_unknown():
    observation = make_review(
        expected_ids=["c1", "c2"],
        checks=[
            make_check("c1", "pass", "已覆盖"),
            make_check("c2", "unknown", "缺少动作证据"),
        ],
        verdict="unknown",
        runs=[make_run()],
    )
    result = diagnose(observation, make_budget())
    assert_decision(
        result,
        category="review_unknown",
        action="supplement",
        reason="review_unknown_supplement",
    )
    assert result["retryable"] is True

    repeat = diagnose({**observation, "same_failure_count": 1}, make_budget())
    assert_decision(
        repeat,
        category="review_unknown",
        action="stop",
        reason="repeat_limit_reached",
    )


def test_browser_all_pass_only_enters_review_with_call_boundary():
    observation = {"phase": "browser", "runs": [make_run()]}
    exact = make_budget(
        calls_left=1,
        tokens_left=150,
        seconds_left=30,
        repairs_left=0,
        supplements_left=0,
        next_tokens=100,
        reserve_tokens=50,
        next_seconds=20,
        reserve_seconds=10,
    )
    result = diagnose(observation, exact)
    assert_decision(
        result,
        category="browser_passed",
        action="review",
        reason="browser_all_passed",
    )
    assert result["retryable"] is True

    short_calls = diagnose(observation, {**exact, "calls_left": 0})
    assert_decision(
        short_calls,
        category="browser_passed",
        action="stop",
        reason="budget_insufficient",
    )


def action_observations():
    return {
        "replan": {"phase": "plan", "error": "plan_invalid"},
        "regenerate": {"phase": "compose", "error": "compose_truncated"},
        "recheck_tests": {"phase": "tests", "error": "tests_invalid"},
        "repair": {"phase": "repair", "error": "artifact_invalid"},
        "recheck_reference": {
            "phase": "reference",
            "error": "reference_execution",
        },
        "supplement": make_review(
            checks=[make_check("c1", "unknown", "缺证据")],
            verdict="unknown",
            runs=[make_run()],
        ),
        "review": {"phase": "browser", "runs": [make_run()]},
    }


@pytest.mark.parametrize(
    "action",
    [
        "replan",
        "regenerate",
        "recheck_tests",
        "repair",
        "recheck_reference",
        "supplement",
        "review",
    ],
)
def test_budget_exact_boundary_and_one_less_stop(action):
    observation = action_observations()[action]
    min_calls = 1 if action == "review" else 2
    exact = make_budget(
        calls_left=min_calls,
        tokens_left=150,
        seconds_left=30,
        repairs_left=1,
        supplements_left=1,
        next_tokens=100,
        reserve_tokens=50,
        next_seconds=20,
        reserve_seconds=10,
    )
    allowed = diagnose(observation, exact)
    assert_decision(allowed, action=action)
    assert allowed["retryable"] is True
    category = allowed["category"]

    for key, value in (
        ("calls_left", min_calls - 1),
        ("tokens_left", 149),
        ("seconds_left", 29),
    ):
        stopped = diagnose(observation, {**exact, key: value})
        assert_decision(
            stopped,
            category=category,
            action="stop",
            reason="budget_insufficient",
        )

    if action in ("repair", "regenerate"):
        stopped = diagnose(observation, {**exact, "repairs_left": 0})
        assert_decision(
            stopped,
            category=category,
            action="stop",
            reason="budget_insufficient",
        )
        still_allowed = diagnose(
            observation,
            {**exact, "supplements_left": 0},
        )
        assert_decision(still_allowed, action=action)
    elif action == "supplement":
        stopped = diagnose(observation, {**exact, "supplements_left": 0})
        assert_decision(
            stopped,
            category=category,
            action="stop",
            reason="budget_insufficient",
        )
        still_allowed = diagnose(
            observation,
            {**exact, "repairs_left": 0},
        )
        assert_decision(still_allowed, action=action)
    else:
        still_allowed = diagnose(
            observation,
            {**exact, "repairs_left": 0, "supplements_left": 0},
        )
        assert_decision(still_allowed, action=action)


@pytest.mark.parametrize(
    "action",
    [
        "replan",
        "regenerate",
        "recheck_tests",
        "repair",
        "recheck_reference",
        "supplement",
        "review",
    ],
)
def test_same_failure_repeat_limits(action):
    observation = action_observations()[action]
    budget = make_budget()
    first = diagnose(observation, budget)
    assert_decision(first, action=action)
    category = first["category"]

    once = diagnose({**observation, "same_failure_count": 1}, budget)
    if action in ("recheck_reference", "supplement"):
        assert_decision(
            once,
            category=category,
            action="stop",
            reason="repeat_limit_reached",
        )
    else:
        assert_decision(once, action=action)

    twice = diagnose({**observation, "same_failure_count": 2}, budget)
    if action in ("recheck_reference", "supplement"):
        assert_decision(
            twice,
            category=category,
            action="stop",
            reason="repeat_limit_reached",
        )
    else:
        assert_decision(
            twice,
            category=category,
            action="stop",
            reason="repeat_limit_reached",
        )


def test_accept_and_stop_are_not_blocked_by_repeat_or_budget():
    complete = make_review()
    result = diagnose(
        {**complete, "same_failure_count": 10},
        make_budget(
            calls_left=0,
            tokens_left=0,
            seconds_left=0,
            repairs_left=0,
            supplements_left=0,
        ),
    )
    assert_decision(result, category="review_passed", action="accept")

    stopped = diagnose({"phase": "plan", "same_failure_count": 10}, make_budget())
    assert_decision(stopped, action="stop")


def test_phase_without_evidence_and_unknown_error_stop():
    for phase in ("plan", "compose", "tests", "reference", "repair"):
        result = diagnose({"phase": phase}, make_budget())
        assert_decision(
            result,
            category="insufficient_evidence",
            action="stop",
            reason="missing_evidence",
        )
        assert result["retryable"] is False

    result = diagnose({"phase": "plan", "http_status": 200}, make_budget())
    assert_decision(
        result,
        category="insufficient_evidence",
        action="stop",
        reason="missing_evidence",
    )

    result = diagnose({"phase": "plan", "error": "other_unknown"}, make_budget())
    assert_decision(
        result,
        category="unknown_error",
        action="stop",
        reason="unknown_error",
    )


@pytest.mark.parametrize(
    "observation",
    [
        None,
        [],
        "x",
        {},
        {"phase": None},
        {"phase": 1},
        {"phase": "unknown"},
        {"phase": "plan", "error": 1},
        {"phase": "plan", "error": True},
        {"phase": "plan", "error": []},
        {"phase": "plan", "http_status": True},
        {"phase": "plan", "http_status": False},
        {"phase": "plan", "http_status": 429.0},
        {"phase": "plan", "http_status": "429"},
        {"phase": "plan", "http_status": 99},
        {"phase": "plan", "http_status": 600},
        {"phase": "review", "checks": "x"},
        {"phase": "review", "checks": [None]},
        {"phase": "review", "checks": [{"id": "c1", "status": "pass"}]},
        {"phase": "review", "checks": [{"id": "c1", "status": "pass", "reason": 1}]},
        {"phase": "review", "checks": [{"id": 1, "status": "pass", "reason": "x"}]},
        {"phase": "review", "checks": [{"id": " ", "status": "pass", "reason": "x"}]},
        {"phase": "review", "checks": [{"id": "c1", "status": "ok", "reason": "x"}]},
        {"phase": "review", "verdict": 1},
        {"phase": "review", "verdict": "ok"},
        {"phase": "review", "expected_ids": "c1"},
        {"phase": "review", "expected_ids": [1]},
        {"phase": "review", "expected_ids": [" "]},
        {"phase": "review", "runs": "x"},
        {"phase": "browser", "runs": [None]},
        {"phase": "browser", "runs": [{}]},
        {"phase": "browser", "runs": [{"ok": 1}]},
        {"phase": "browser", "runs": [{"ok": True, "matched": 1}]},
        {"phase": "browser", "runs": [{"ok": True, "layout": []}]},
        {"phase": "browser", "runs": [{"ok": True, "layout": {"overflow": 1}}]},
        {"phase": "browser", "runs": [{"ok": True, "layout": {"obscured": True}}]},
        {"phase": "browser", "runs": [{"ok": True, "layout": {"obscured": [1]}}]},
        {"phase": "browser", "runs": [{"ok": True, "layout": {"obscured": "x"}}]},
        {"phase": "browser", "runs": [{"ok": True, "mismatches": "x"}]},
        {"phase": "browser", "runs": [{"ok": True}], "same_failure_count": -1},
        {"phase": "browser", "runs": [{"ok": True}], "same_failure_count": True},
        {"phase": "browser", "runs": [{"ok": True}], "same_failure_count": 1.0},
        {"phase": "browser", "runs": [{"ok": True}], "same_failure_count": "0"},
        {"phase": "browser", "runs": [{"ok": True}], "same_failure_count": None},
    ],
)
def test_observation_invalid_types_raise_value_error_without_leaking(observation):
    secret = "隐私输入内容"
    if isinstance(observation, dict):
        if "checks" in observation and isinstance(observation["checks"], list):
            for item in observation["checks"]:
                if isinstance(item, dict) and item.get("status") == "ok":
                    item["reason"] = secret
    with pytest.raises(ValueError) as caught:
        diagnose(observation, make_budget())
    assert secret not in str(caught.value)


def test_budget_invalid_types_negative_and_missing_raise_value_error():
    observation = {"phase": "browser", "runs": [make_run()]}
    for field in make_budget():
        missing = make_budget()
        missing.pop(field)
        with pytest.raises(ValueError):
            diagnose(observation, missing)
        for invalid in (True, False, -1, 1.5, "1", None):
            with pytest.raises(ValueError):
                diagnose(observation, {**make_budget(), field: invalid})
    with pytest.raises(ValueError):
        diagnose(observation, None)
    with pytest.raises(ValueError):
        diagnose(observation, [])


def test_extra_sensitive_input_never_echoed_and_inputs_not_mutated():
    secret = "学生私密文本-不应回显"
    observation = {
        "phase": "browser",
        "runs": [
            {
                "ok": False,
                "matched": False,
                "layout": {
                    "overflow": True,
                    "obscured": [secret],
                    "text": secret,
                },
                "mismatches": [{"expected": secret, "actual": secret}],
                "trace": [secret],
            }
        ],
        "untouched": {"text": secret},
        "same_failure_count": 0,
    }
    budget = make_budget(extra=secret)
    observation_before = copy.deepcopy(observation)
    budget_before = copy.deepcopy(budget)
    result = diagnose(observation, budget)
    assert observation == observation_before
    assert budget == budget_before
    assert_decision(
        result,
        category="artifact_invalid",
        action="repair",
        reason="layout_failure",
    )
    encoded = json.dumps(result, ensure_ascii=False)
    assert secret not in encoded
    assert "学生" not in encoded

    unknown = diagnose(
        {"phase": "review", "error": secret},
        make_budget(),
    )
    assert_decision(
        unknown,
        category="unknown_error",
        action="stop",
        reason="unknown_error",
    )
    assert secret not in json.dumps(unknown, ensure_ascii=False)

    complete = make_review(
        expected_ids=["c1"],
        checks=[make_check("c1", "pass", secret)],
        verdict="pass",
        runs=[make_run()],
    )
    complete_before = copy.deepcopy(complete)
    accepted = diagnose(complete, make_budget())
    assert complete == complete_before
    assert_decision(accepted, action="accept")
    assert secret not in json.dumps(accepted, ensure_ascii=False)


def test_error_value_with_secret_in_invalid_type_not_leaked():
    secret = "异常对象私密信息"
    with pytest.raises(ValueError) as caught:
        diagnose({"phase": "plan", "error": [secret]}, make_budget())
    assert secret not in str(caught.value)


def test_unchanged_viewport_only_repairs_supported_failure():
    run = dict(make_run(ok=False), unchanged_viewport=True)
    verdict = diagnose(dict(phase="browser", runs=[run]), make_budget())
    assert verdict["action"] == "repair" and verdict["reason"] == "unchanged_viewport"
    for rows in ([dict(run, ok=True)], [run, make_run(ok=False)]):
        assert diagnose(dict(phase="browser", runs=rows), make_budget())["action"] == "stop"

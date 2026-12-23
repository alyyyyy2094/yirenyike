"""W14-C 生成 Agent 有状态循环辅助：脱敏修复反馈与重复无效修复停止。

纯标准库、零模型、零网络、零数据库。只消费已脱敏的历史尝试、最新浏览器诊断与预算，
输出固定键、固定枚举的 ``visual_agent_feedback.v1``；不复制 HTML、DOM、快照值、
选择器、模型输出或任何原文，本模块也不发起模型调用、不改变 Agent 请求协议。
"""
from __future__ import annotations

FEEDBACK_SCHEMA = "visual_agent_feedback.v1"

DIAGNOSTIC_CODES = (
    "control_missing",
    "control_duplicate",
    "control_disabled",
    "control_obscured",
    "node_detached",
    "fill_failed",
    "option_missing",
    "action_timeout",
    "script_error",
    "state_missing",
    "observe_timeout",
    "restore_failed",
    "layout_overflow",
    "layout_obscured",
    "clipped",
    "no_visible_change",
    "unknown_error",
)
STAGES = ("discover", "action", "compare", "restore", "layout", "review")
ACTIONS = ("click", "fill", "select", "advance")
PATCH_EFFECTS = ("none", "repair", "tests", "unknown")
REASON_CODES = (
    "continue",
    "budget_exhausted",
    "unknown_evidence",
    "fingerprint_unchanged",
    "repeated_diagnostic",
    "repair_limit",
    "no_effective_change",
)
BUDGET_KEYS = ("calls_left", "tokens_left", "repairs_left")
MAX_ATTEMPTS = 16
MAX_HISTORY = 32
MAX_INT = 2**31 - 1

DEFAULT_STAGE = {
    "control_missing": "action",
    "control_duplicate": "action",
    "control_disabled": "action",
    "control_obscured": "action",
    "node_detached": "action",
    "fill_failed": "action",
    "option_missing": "action",
    "action_timeout": "action",
    "script_error": "action",
    "state_missing": "compare",
    "observe_timeout": "compare",
    "restore_failed": "restore",
    "layout_overflow": "layout",
    "layout_obscured": "layout",
    "clipped": "layout",
    "no_visible_change": "compare",
    "unknown_error": "review",
}

ATTEMPT_KEYS = frozenset({
    "fingerprint_changed",
    "diagnostic_code",
    "stage",
    "step_index",
    "control_index",
    "action",
    "first_divergence",
    "snapshot_consistent",
    "retryable",
    "patch_effect",
})
OBSERVATION_KEYS = frozenset({
    "schema",
    "code",
    "stage",
    "step_index",
    "control_index",
    "action",
    "first_divergence",
    "snapshot_consistent",
    "retryable",
    "fingerprint_changed",
})
HISTORY_KEYS = ATTEMPT_KEYS | frozenset({
    "schema",
    "code",
    "previous_fingerprint_changed",
    "repeated_diagnostic_count",
    "attempt_count",
    "remaining",
    "stop",
    "reason_code",
})
FEEDBACK_KEYS = frozenset({
    "schema",
    "step_index",
    "code",
    "stage",
    "first_divergence",
    "snapshot_consistent",
    "previous_fingerprint_changed",
    "fingerprint_changed",
    "repeated_diagnostic_count",
    "attempt_count",
    "remaining",
    "stop",
    "reason_code",
})


def _fail(message):
    raise ValueError(message)


def _mapping(value, label, allowed):
    if type(value) is not dict:
        _fail(f"{label}必须为对象")
    if set(value) - allowed:
        _fail(f"{label}包含未知字段")
    return value


def _optional_int(value, label):
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= MAX_INT:
        _fail(f"{label}非法")
    return value


def _optional_bool(value, label):
    if value is None:
        return None
    if type(value) is not bool:
        _fail(f"{label}非法")
    return value


def _optional_token(value, label, allowed):
    if value is None:
        return None
    if type(value) is not str or value not in allowed:
        _fail(f"{label}非法")
    return value


def _normalize_budget(budget):
    _mapping(budget, "预算", frozenset(BUDGET_KEYS))
    if set(budget) != set(BUDGET_KEYS):
        _fail("预算字段不完整")
    return {key: _optional_int(budget[key], "预算值") for key in BUDGET_KEYS}


def _normalize_remaining(value):
    _mapping(value, "剩余额度", frozenset({"calls", "tokens", "repairs"}))
    return {key: _optional_int(value[key], "剩余额度值")
            for key in ("calls", "tokens", "repairs") if key in value}


def _normalize_attempt(entry):
    return _normalize_history_entry(entry, label="尝试项")


def _normalize_history_entry(entry, label="历史尝试"):
    _mapping(entry, label, HISTORY_KEYS)
    result = {}
    if "schema" in entry and entry["schema"] != FEEDBACK_SCHEMA:
        _fail("反馈 schema 非法")
    for key in ("fingerprint_changed", "first_divergence", "snapshot_consistent",
                "retryable", "stop", "previous_fingerprint_changed"):
        if key in entry:
            result[key] = _optional_bool(entry[key], "历史字段")
    if "diagnostic_code" in entry:
        result["diagnostic_code"] = _optional_token(entry["diagnostic_code"], "历史错误码", DIAGNOSTIC_CODES)
    if "code" in entry:
        result["diagnostic_code"] = _optional_token(entry["code"], "历史错误码", DIAGNOSTIC_CODES)
    if "stage" in entry:
        result["stage"] = _optional_token(entry["stage"], "历史阶段", STAGES)
    if "action" in entry:
        result["action"] = _optional_token(entry["action"], "历史动作", ACTIONS)
    if "patch_effect" in entry:
        result["patch_effect"] = _optional_token(entry["patch_effect"], "历史补丁效果", PATCH_EFFECTS)
    for key in ("step_index", "control_index", "repeated_diagnostic_count", "attempt_count"):
        if key in entry:
            result[key] = _optional_int(entry[key], "历史步骤")
    if "remaining" in entry:
        result["remaining"] = _normalize_remaining(entry["remaining"])
    if "reason_code" in entry:
        result["reason_code"] = _optional_token(entry["reason_code"], "历史停止原因", REASON_CODES)
    return result


def _normalize_observation(observation):
    _mapping(observation, "观测", OBSERVATION_KEYS)
    if "schema" in observation and observation["schema"] not in (
            "visual_browser_diagnostic.v1", FEEDBACK_SCHEMA):
        _fail("观测 schema 非法")
    code = observation.get("code")
    if code is None:
        code = "unknown_error"
    elif type(code) is not str or code not in DIAGNOSTIC_CODES:
        _fail("观测错误码非法")
    stage = _optional_token(observation.get("stage"), "观测阶段", STAGES)
    action = _optional_token(observation.get("action"), "观测动作", ACTIONS)
    first_divergence = observation.get("first_divergence", True)
    if type(first_divergence) is not bool:
        _fail("观测首个分歧非法")
    return {
        "code": code,
        "stage": stage or DEFAULT_STAGE[code],
        "step_index": _optional_int(observation.get("step_index"), "观测步骤"),
        "control_index": _optional_int(observation.get("control_index"), "观测控件"),
        "action": action,
        "first_divergence": first_divergence,
        "snapshot_consistent": _optional_bool(observation.get("snapshot_consistent"), "观测快照一致性"),
        "retryable": _optional_bool(observation.get("retryable"), "观测可重试"),
        "fingerprint_changed": _optional_bool(observation.get("fingerprint_changed"), "观测执行指纹"),
    }


def _same_cause(left, right):
    if right is None:
        return False
    left_code = left.get("diagnostic_code")
    right_code = right.get("diagnostic_code")
    if left_code is None or right_code is None or left_code != right_code:
        return False
    return left.get("first_divergence", True) is right.get("first_divergence", True)


def _repeated_count(entries, code, first_divergence):
    count = 0
    for entry in reversed(entries):
        if entry.get("diagnostic_code") != code:
            break
        if entry.get("first_divergence", True) is not first_divergence:
            break
        count += 1
    return count


def should_stop_loop(history, budget):
    """只判断是否继续，不生成模型调用、不改变请求协议。

    返回 ``{"stop": bool, "reason_code": <固定英文码>}``；非法输入抛固定 ValueError。
    """
    if type(history) is not list:
        _fail("历史尝试必须为列表")
    if len(history) > MAX_HISTORY:
        _fail("历史尝试超过上限")
    entries = [_normalize_history_entry(item) for item in history]
    limits = _normalize_budget(budget)
    if any(limits[key] == 0 for key in BUDGET_KEYS):
        return {"stop": True, "reason_code": "budget_exhausted"}
    if not entries:
        return {"stop": False, "reason_code": "continue"}
    last = entries[-1]
    code = last.get("diagnostic_code")
    if code is None or code == "unknown_error":
        return {"stop": True, "reason_code": "unknown_evidence"}
    if last.get("fingerprint_changed") is False:
        return {"stop": True, "reason_code": "fingerprint_unchanged"}
    latest_patch = next(
        (entry.get("patch_effect") for entry in reversed(entries) if "patch_effect" in entry), None)
    if latest_patch == "none":
        return {"stop": True, "reason_code": "no_effective_change"}
    if _same_cause(last, entries[-2] if len(entries) > 1 else None):
        return {"stop": True, "reason_code": "repeated_diagnostic"}
    if sum(1 for entry in entries if entry.get("patch_effect") == "repair") >= 2:
        return {"stop": True, "reason_code": "repair_limit"}
    return {"stop": False, "reason_code": "continue"}


def validate_loop_feedback(feedback):
    """校验固定形状的脱敏修复反馈；输入非法只抛固定 ValueError。"""
    if type(feedback) is not dict or set(feedback) != FEEDBACK_KEYS:
        _fail("反馈字段非法")
    if feedback.get("schema") != FEEDBACK_SCHEMA:
        _fail("反馈 schema 非法")
    _optional_int(feedback.get("step_index"), "反馈步骤")
    if feedback.get("code") not in DIAGNOSTIC_CODES:
        _fail("反馈错误码非法")
    if feedback.get("stage") not in STAGES:
        _fail("反馈阶段非法")
    if type(feedback.get("first_divergence")) is not bool:
        _fail("反馈首分歧非法")
    for key in ("snapshot_consistent", "previous_fingerprint_changed", "fingerprint_changed"):
        _optional_bool(feedback.get(key), "反馈布尔字段")
    for key in ("repeated_diagnostic_count", "attempt_count"):
        value = _optional_int(feedback.get(key), "反馈计数")
        if value is None:
            _fail("反馈计数缺失")
    remaining = feedback.get("remaining")
    _mapping(remaining, "剩余额度", frozenset({"calls", "tokens", "repairs"}))
    if set(remaining) != {"calls", "tokens", "repairs"}:
        _fail("剩余额度字段不完整")
    for key in ("calls", "tokens", "repairs"):
        _optional_int(remaining.get(key), "剩余额度值")
    stop = feedback.get("stop")
    if type(stop) is not bool:
        _fail("反馈停止标记非法")
    reason = feedback.get("reason_code")
    if type(reason) is not str or reason not in REASON_CODES:
        _fail("反馈停止原因非法")
    if stop and reason == "continue":
        _fail("反馈停止状态与原因矛盾")
    if not stop and reason != "continue":
        _fail("反馈停止状态与原因矛盾")


def build_loop_feedback(attempts, observation, budget):
    """把最新诊断与历史尝试组织为固定、脱敏、最小的修复反馈；不修改输入。"""
    if type(attempts) is not list:
        _fail("尝试列表必须为列表")
    if len(attempts) > MAX_ATTEMPTS:
        _fail("尝试次数超过上限")
    history = [_normalize_attempt(item) for item in attempts]
    observed = _normalize_observation(observation)
    limits = _normalize_budget(budget)
    code = observed["code"]
    current = {
        "diagnostic_code": code,
        "stage": observed["stage"],
        "action": observed["action"],
        "step_index": observed["step_index"],
        "control_index": observed["control_index"],
        "first_divergence": observed["first_divergence"],
        "snapshot_consistent": observed["snapshot_consistent"],
        "retryable": observed["retryable"],
        "fingerprint_changed": observed["fingerprint_changed"],
    }
    decision = should_stop_loop(history + [current], limits)
    previous_fingerprint = None
    if history and isinstance(history[-1].get("fingerprint_changed"), bool):
        previous_fingerprint = history[-1]["fingerprint_changed"]
    feedback = {
        "schema": FEEDBACK_SCHEMA,
        "step_index": observed["step_index"],
        "code": code,
        "stage": observed["stage"],
        "first_divergence": observed["first_divergence"],
        "snapshot_consistent": observed["snapshot_consistent"],
        "previous_fingerprint_changed": previous_fingerprint,
        "fingerprint_changed": observed["fingerprint_changed"],
        "repeated_diagnostic_count": _repeated_count(history, code, observed["first_divergence"]),
        "attempt_count": len(history),
        "remaining": {
            "calls": limits["calls_left"],
            "tokens": limits["tokens_left"],
            "repairs": limits["repairs_left"],
        },
        "stop": decision["stop"],
        "reason_code": decision["reason_code"],
    }
    validate_loop_feedback(feedback)
    return feedback

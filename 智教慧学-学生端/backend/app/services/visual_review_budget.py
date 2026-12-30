"""生成式应用最终审查预留、预算预测与脱敏预算事件。

所有函数均为纯函数，不读取模型原文、快照、学生资料或密钥。
"""
from __future__ import annotations

import json
import math

CALL_LIMIT = 16
TOKEN_LIMIT = 100000
WORKSPACE_EXPERIMENT_TOKEN_LIMIT = 200000
EXPERIMENT_OUTPUT_LIMIT = 24576
REVIEW_HOLD_FLOOR = 9000
FOLLOWUP_MIN_SECONDS = 10
BASE_PHASE_TOKENS = 3000
COMPOSE_PHASE_TOKENS = 6000
MAX_EVENT_VALUE = 10_000_000
MAX_EVENT_SECONDS = 86_400

PHASES = (
    "plan",
    "plan_check",
    "compose",
    "tests",
    "reference",
    "recount",
    "browser",
    "review",
    "repair",
)
LIMIT_REASONS = (
    "calls_exhausted",
    "tokens_insufficient",
    "deadline_insufficient",
    "usage_exceeded",
    "unknown_usage",
    "repairs_insufficient",
    "supplements_insufficient",
    "budget_insufficient",
)


def _int(value, label, *, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} 必须是非负整数")
    return value


def _bound(value, limit):
    return max(0, min(int(value), limit))


def request_bytes(request):
    """与既有预算口径一致：使用默认空格的 JSON UTF-8 字节数。"""
    if type(request) is not dict:
        raise ValueError("请求必须是对象")
    return len(json.dumps(request, ensure_ascii=False).encode())


def estimate_for_bytes(phase, size):
    if type(phase) is not str or phase not in PHASES:
        raise ValueError("阶段非法")
    _int(size, "请求大小")
    extra = COMPOSE_PHASE_TOKENS if phase in {"compose", "repair"} else BASE_PHASE_TOKENS
    return size // 3 + extra


def experiment_reserve(size, predicted=0):
    """预留整次输出和请求字节对应的输入余量。Agent 另组提示，仍不能保证输入上界。"""
    return max(predicted, EXPERIMENT_OUTPUT_LIMIT + size)


def request_estimate(phase, request):
    return estimate_for_bytes(phase, request_bytes(request))


def calibrated_estimate(raw, ratio=None):
    """已有同阶段真实用量后只上调预测，不降低基础估算。"""
    _int(raw, "基础估算")
    if ratio is None:
        return raw
    if type(ratio) not in (int, float) or isinstance(ratio, bool) or not math.isfinite(ratio) or ratio <= 1:
        return raw
    return min(MAX_EVENT_VALUE, math.ceil(raw * ratio))


def reserve_for_raw(raw, ratio=None):
    return max(REVIEW_HOLD_FLOOR, calibrated_estimate(raw, ratio))


def projected_review_reserve(size, ratio=None, *, extra_bytes=0):
    """按即将发送的审查请求字节保守预留，并保持既有 9000 下限。"""
    _int(size, "审查请求大小")
    _int(extra_bytes, "补测增量")
    raw = size // 3 + BASE_PHASE_TOKENS + extra_bytes // 3
    return reserve_for_raw(raw, ratio)


def observed_ratio(previous, raw_estimate, prompt_tokens, completion_tokens):
    """仅在提示与补全都已知且总量大于零时校准，部分或未知用量保持原比例。"""
    _int(raw_estimate, "基础估算", minimum=1)
    current = 1.0 if previous is None else max(1.0, float(previous))
    if (type(prompt_tokens) is not int or prompt_tokens < 0
            or type(completion_tokens) is not int or completion_tokens < 0):
        return current
    total = prompt_tokens + completion_tokens
    if total <= 0:
        return current
    return min(MAX_EVENT_VALUE, max(current, total / raw_estimate))


def settlement_shortfall(raw_estimate, known):
    """缺失或部分用量按请求估算补足保守占额，仅用于后续预留，不改账本。"""
    _int(raw_estimate, "基础估算")
    if type(known) is not dict:
        raise ValueError("用量必须是对象")
    total = 0
    for key in ("prompt_tokens", "completion_tokens"):
        value = known.get(key)
        if type(value) is int and value >= 0:
            total += value
    if total <= 0:
        return raw_estimate
    return max(0, raw_estimate - total)


def growth_allowance(case_bytes, run_bytes, *, cases=2, widths=4):
    """按现有单例/单屏实测占用估算补测新增路径的字节上限。"""
    _int(case_bytes, "用例字节")
    _int(run_bytes, "运行记录字节")
    _int(cases, "补测用例数", minimum=1)
    _int(widths, "屏宽数", minimum=1)
    return cases * (case_bytes + widths * run_bytes)


def diagnose_limit_reason(action, budget):
    """与 visual_diagnosis 的停止顺序一致，区分具体预算限制。"""
    if type(action) is not str or action not in {
        "repair", "regenerate", "supplement", "recheck_reference", "review", "replan", "recheck_tests"
    }:
        raise ValueError("动作非法")
    fields = ("calls_left", "tokens_left", "seconds_left", "repairs_left", "supplements_left",
              "next_tokens", "reserve_tokens", "next_seconds", "reserve_seconds")
    if type(budget) is not dict:
        raise ValueError("预算必须是对象")
    values = {key: _int(budget.get(key), key) for key in fields if key in budget}
    if len(values) != len(fields):
        raise ValueError("预算字段不完整")
    minimum_calls = 1 if action == "review" else 2
    if values["calls_left"] < minimum_calls:
        return "calls_exhausted"
    if values["tokens_left"] < values["next_tokens"] + values["reserve_tokens"]:
        return "tokens_insufficient"
    if values["seconds_left"] < values["next_seconds"] + values["reserve_seconds"]:
        return "deadline_insufficient"
    if action in {"repair", "regenerate"} and values["repairs_left"] < 1:
        return "repairs_insufficient"
    if action == "supplement" and values["supplements_left"] < 1:
        return "supplements_insufficient"
    return "budget_insufficient"


def budget_event(
    phase,
    reason,
    *,
    calls_used,
    tokens_used,
    uncertain_tokens,
    reserved_tokens,
    estimate_tokens,
    reserve_tokens,
    calls_left,
    tokens_left,
    seconds_left,
):
    """只含固定阶段、限制原因和有界数值，不传原文、标识或槽位。"""
    if type(phase) is not str or phase not in PHASES:
        raise ValueError("阶段非法")
    if type(reason) is not str or reason not in LIMIT_REASONS:
        raise ValueError("限制原因非法")
    values = {
        "calls_used": _bound(_int(calls_used, "calls_used"), MAX_EVENT_VALUE),
        "tokens_used": _bound(_int(tokens_used, "tokens_used"), MAX_EVENT_VALUE),
        "uncertain_tokens": _bound(_int(uncertain_tokens, "uncertain_tokens"), MAX_EVENT_VALUE),
        "reserved_tokens": _bound(_int(reserved_tokens, "reserved_tokens"), MAX_EVENT_VALUE),
        "estimate_tokens": _bound(_int(estimate_tokens, "estimate_tokens"), MAX_EVENT_VALUE),
        "reserve_tokens": _bound(_int(reserve_tokens, "reserve_tokens"), MAX_EVENT_VALUE),
        "calls_left": _bound(_int(calls_left, "calls_left"), MAX_EVENT_VALUE),
        "tokens_left": _bound(_int(tokens_left, "tokens_left"), MAX_EVENT_VALUE),
        "seconds_left": _bound(_int(seconds_left, "seconds_left"), MAX_EVENT_SECONDS),
    }
    return {"phase": phase, "reason": reason, **values}

"""Agent 调用预留与 token 的只读汇总。

只读 ``learning_agent_calls`` 的审计投影，用于运维核对按日/按角色的调用量
和模型返回的 token；不换算美元费用，不改变预算、判分或学习账本。
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable


def _usage_numbers(record: Any) -> tuple[int, int | None, int | None]:
    """兼容 ``call_record.usage`` 与直接 usage 两种历史投影。

    返回 (model_requests, prompt_tokens, completion_tokens)。缺失 token 返回
    None，不用 0 冒充未知；model_requests 缺失或非法时按 0 计。
    """
    if not isinstance(record, dict):
        return 0, None, None
    nested = record.get("usage")
    usage = nested if isinstance(nested, dict) else record
    requests = usage.get("model_requests")
    requests = requests if type(requests) is int and requests >= 0 else 0
    prompt = usage.get("prompt_tokens")
    prompt = prompt if type(prompt) is int and prompt >= 0 else None
    completion = usage.get("completion_tokens")
    completion = completion if type(completion) is int and completion >= 0 else None
    return requests, prompt, completion


def _day(value: Any) -> str:
    if isinstance(value, datetime):
        aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return aware.astimezone(timezone.utc).date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return "unknown"


def summarize_usage(rows: Iterable[dict], *, days: int = 7,
                    now: datetime | None = None) -> dict:
    """按 UTC 日、角色和状态汇总调用行。

    ``rows`` 每项至少包含 ``started_at``/``role``/``status``/``usage``；
    ``usage`` 可以是 Agent call_record，也可以是其中的 usage 字典。
    """
    current = now or datetime.now(timezone.utc)
    since = current - timedelta(days=max(1, int(days)))
    totals = {
        "calls": 0, "model_requests": 0,
        "prompt_tokens": 0, "completion_tokens": 0,
        "unknown_token_calls": 0,
    }
    by_day: dict[str, dict] = defaultdict(lambda: {
        "calls": 0, "model_requests": 0,
        "prompt_tokens": 0, "completion_tokens": 0,
        "unknown_token_calls": 0,
    })
    by_role: dict[str, dict] = defaultdict(lambda: {
        "calls": 0, "model_requests": 0,
        "prompt_tokens": 0, "completion_tokens": 0,
        "unknown_token_calls": 0,
    })
    by_status: dict[str, int] = defaultdict(int)

    for row in rows:
        started_at = row.get("started_at")
        if isinstance(started_at, datetime):
            aware = started_at if started_at.tzinfo else started_at.replace(tzinfo=timezone.utc)
            if aware < since:
                continue
        requests, prompt, completion = _usage_numbers(row.get("usage"))
        day = _day(started_at)
        role = str(row.get("role") or "unknown")
        status = str(row.get("status") or "unknown")
        unknown = int(prompt is None or completion is None)
        for bucket in (totals, by_day[day], by_role[role]):
            bucket["calls"] += 1
            bucket["model_requests"] += requests
            bucket["prompt_tokens"] += prompt or 0
            bucket["completion_tokens"] += completion or 0
            bucket["unknown_token_calls"] += unknown
        by_status[status] += 1

    def ordered(source: dict[str, dict]) -> dict[str, dict]:
        return {key: source[key] for key in sorted(source)}

    return {
        "days": max(1, int(days)),
        "since": since.isoformat(),
        "totals": totals,
        "by_day": ordered(by_day),
        "by_role": ordered(by_role),
        "by_status": {key: by_status[key] for key in sorted(by_status)},
    }

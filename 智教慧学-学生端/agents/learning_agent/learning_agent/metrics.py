"""Agent 进程内指标：路由、规则命中和模型调用。

只做按实例计数，不做多实例聚合、Prometheus 抓取、面板或告警。
计数键均为固定短字符串；不记录学生原话、提示词或模型正文。
"""
from __future__ import annotations

from collections import Counter
from threading import Lock

_LOCK = Lock()
_CAPABILITY_ROUTES: Counter[str] = Counter()
_ROUTE_RULES: Counter[str] = Counter()
_MODEL_CALLS: Counter[tuple[str, str, str]] = Counter()
_MODEL_TOKENS: Counter[tuple[str, str]] = Counter()
_ROUTE_CACHE: Counter[str] = Counter()
_ROUTE_PATH: Counter[str] = Counter()


def _label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def record_route(capability: str, rule_ids: list[str]) -> None:
    with _LOCK:
        _CAPABILITY_ROUTES[str(capability)] += 1
        for rule_id in rule_ids:
            _ROUTE_RULES[str(rule_id)] += 1


def record_route_cache(hit: bool) -> None:
    with _LOCK:
        _ROUTE_CACHE["hit" if hit else "miss"] += 1


def record_route_path(path: str) -> None:
    """记录本次路由是否在模型前完成；只做固定短标签计数。"""
    label = path if path in {"deterministic", "cache", "model"} else "other"
    with _LOCK:
        _ROUTE_PATH[label] += 1


def record_model_call(
    role: str,
    budget_mode: str,
    status: str,
    *,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> None:
    with _LOCK:
        _MODEL_CALLS[(str(role), str(budget_mode), str(status))] += 1
        if prompt_tokens is not None:
            _MODEL_TOKENS[(str(role), "prompt")] += int(prompt_tokens)
        if completion_tokens is not None:
            _MODEL_TOKENS[(str(role), "completion")] += int(completion_tokens)


def render_metrics() -> list[str]:
    with _LOCK:
        lines = [
            f'learning_agent_capability_routes_total{{capability="{_label(capability)}"}} {count}'
            for capability, count in sorted(_CAPABILITY_ROUTES.items())
        ]
        lines.extend(
            f'learning_agent_route_rules_total{{rule_id="{_label(rule_id)}"}} {count}'
            for rule_id, count in sorted(_ROUTE_RULES.items())
        )
        lines.extend(
            f'learning_agent_model_calls_total{{role="{_label(role)}",budget_mode="{_label(mode)}",status="{_label(status)}"}} {count}'
            for (role, mode, status), count in sorted(_MODEL_CALLS.items())
        )
        lines.extend(
            f'learning_agent_model_tokens_total{{role="{_label(role)}",kind="{_label(kind)}"}} {count}'
            for (role, kind), count in sorted(_MODEL_TOKENS.items())
        )
        lines.extend(
            f'learning_agent_route_cache_total{{result="{_label(result)}"}} {count}'
            for result, count in sorted(_ROUTE_CACHE.items())
        )
        lines.extend(
            f'learning_agent_route_path_total{{path="{_label(path)}"}} {count}'
            for path, count in sorted(_ROUTE_PATH.items())
        )
        return lines


def reset_metrics() -> None:
    """测试或进程重启时清空；生产进程不应调用。"""
    with _LOCK:
        _CAPABILITY_ROUTES.clear()
        _ROUTE_RULES.clear()
        _MODEL_CALLS.clear()
        _MODEL_TOKENS.clear()
        _ROUTE_CACHE.clear()
        _ROUTE_PATH.clear()

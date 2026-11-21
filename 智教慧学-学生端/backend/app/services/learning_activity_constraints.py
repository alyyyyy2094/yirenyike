"""A504：任务活动组成、已开始前缀与冻结完成策略的统一约束。"""
from __future__ import annotations

from typing import Any, Iterable

from fastapi import HTTPException

from app.services.learning_topics import policy_for, required_checks

INDEPENDENT_CHECK = "independent_check"
# 旧专题任务没有 prefix_modes 时沿用原校验器的默认学习/练习前缀。
LEGACY_PREFIX_MODES = ("learn", "practice")


def expected_modes(policy: dict, checks: int, *,
                   default_prefix: tuple[str, ...] = LEGACY_PREFIX_MODES) -> list[str]:
    """按冻结策略和独立验证题数生成活动模式序列。"""
    prefix = list(policy.get("prefix_modes") or default_prefix)
    return prefix + [INDEPENDENT_CHECK] * max(0, int(checks))


def expected_modes_for_run(run: Any, *,
                           default_prefix: tuple[str, ...] = LEGACY_PREFIX_MODES) -> list[str]:
    """读取任务当前生效的完成策略，返回应有的活动模式序列。"""
    return expected_modes(policy_for(run), required_checks(run), default_prefix=default_prefix)


def validate_activity_sequence(steps: Iterable[dict], expected: list[str], *, message: str) -> None:
    """新任务的活动顺序、模式和数量必须与冻结策略完全一致。"""
    if [step.get("mode") for step in steps] != expected:
        raise HTTPException(409, message)


def validate_new_plan(run: Any, steps: Iterable[dict], *, message: str,
                      default_prefix: tuple[str, ...] = LEGACY_PREFIX_MODES) -> list[str]:
    """新任务统一入口：返回期望模式并校验提议中的活动组成。"""
    expected = expected_modes_for_run(run, default_prefix=default_prefix)
    validate_activity_sequence(steps, expected, message=message)
    return expected


def started_prefix(activities: Iterable[Any]) -> list[str]:
    """返回从 position=0 起连续已开始的活动模式；遇到首个 pending 停止。"""
    prefix: list[str] = []
    for activity in sorted(activities, key=lambda row: row.position):
        if activity.status == "pending":
            break
        prefix.append(activity.mode)
    return prefix


def frozen_completion_policy(run: Any) -> dict | None:
    """返回任务创建时冻结的完成策略；旧任务或未冻结任务返回 None。"""
    context = (run.planning_input or {}).get("context") or {}
    policy = context.get("completion_policy")
    return dict(policy) if isinstance(policy, dict) and policy else None


def policy_source(run: Any) -> str:
    """标明当前完成策略来自冻结上下文、旧版 v0.1 还是当前能力目录。"""
    if frozen_completion_policy(run) is not None:
        return "frozen"
    model_input = (run.planning_input or {}).get("model_input") or {}
    if model_input.get("schema_version") == "learning-planning-model.v0.1":
        return "legacy"
    return "catalog"

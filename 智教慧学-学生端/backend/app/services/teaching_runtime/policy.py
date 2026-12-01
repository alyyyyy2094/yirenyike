"""教学运行时统一动作策略。

只描述“某动作在当前上下文是否允许”，不执行动作、不读写业务账本。
旧工具注册表、P1 执行器和 P5 正式命令都从这里取策略，避免三套判断漂移。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.tool_specs import TOOL_SPECS


@dataclass(frozen=True)
class ActionPolicy:
    name: str
    read_only: bool
    allow_during_independent_check: bool
    requires_personalization: bool = False
    requires_course: bool = False
    requires_section: bool = False
    formal_write: bool = False
    note: str = ""


_READ_ONLY_POLICIES: dict[str, ActionPolicy] = {
    name: ActionPolicy(
        name=name, read_only=True,
        allow_during_independent_check=spec.allow_during_independent_check,
        requires_personalization=spec.requires_personalization,
        requires_course=spec.requires_course,
        requires_section=spec.requires_section,
        formal_write=False,
        note=spec.catalog_description,
    )
    for name, spec in TOOL_SPECS.items()
}

POLICIES: dict[str, ActionPolicy] = {
    **_READ_ONLY_POLICIES,
    "formal:start": ActionPolicy(
        "formal:start", False, True, False, True, False, True,
        "从已确认路线启动下一步；只创建本人任务，不跳过确认。",
    ),
    "formal:resume": ActionPolicy(
        "formal:resume", False, True, False, True, False, True,
        "只恢复本人已有任务，不创建新任务。",
    ),
    "formal:confirm": ActionPolicy(
        "formal:confirm", False, True, False, True, False, True,
        "只确认已有冻结建议。",
    ),
    "formal:pause": ActionPolicy(
        "formal:pause", False, True, False, True, False, True,
        "只暂停本人已有任务。",
    ),
    "formal:end": ActionPolicy(
        "formal:end", False, True, False, True, False, True,
        "只结束本人已有任务。",
    ),
    "formal:submit": ActionPolicy(
        "formal:submit", False, True, False, True, False, True,
        "提交本人当前作答，仍走原判分与回执。",
    ),
    "formal:help": ActionPolicy(
        "formal:help", False, False, False, True, False, True,
        "独立验证中必须先由学生确认求助，不能由模型代替确认。",
    ),
    "formal:replace": ActionPolicy(
        "formal:replace", False, False, False, True, False, True,
        "只对已求助的独立验证题换题。",
    ),
    "formal:retry_practice": ActionPolicy(
        "formal:retry_practice", False, True, False, True, False, True,
        "只重试本人错后补练。",
    ),
    "formal:confirm_goal": ActionPolicy(
        "formal:confirm_goal", False, True, False, False, False, True,
        "确认目标草案；版本使用 goal session turn。",
    ),
    # 直接 REST 与 P5 共用的规范化写入口；仍落到原服务原账本。
    "goal:confirm": ActionPolicy(
        "goal:confirm", False, True, False, True, False, True,
        "确认本人目标草案；版本使用 goal session turn。",
    ),
    "run:create": ActionPolicy(
        "run:create", False, True, False, True, False, True,
        "创建本人学习任务；正式路线和资源校验仍在原服务。",
    ),
    "run:control": ActionPolicy(
        "run:control", False, True, False, True, False, True,
        "暂停、恢复、结束或确认本人任务；仍校验版本与归属。",
    ),
    "run:enter": ActionPolicy(
        "run:enter", False, True, False, True, False, True,
        "进入本人当前活动；不跳过活动顺序。",
    ),
    "run:acknowledge": ActionPolicy(
        "run:acknowledge", False, True, False, True, False, True,
        "确认已读/已完成活动；仍走原任务状态机。",
    ),
    "run:submit": ActionPolicy(
        "run:submit", False, True, False, True, False, True,
        "提交本人任务作答；仍走原判分、掌握度和回执。",
    ),
    "run:help": ActionPolicy(
        "run:help", False, False, False, True, False, True,
        "独立验证中必须先由学生确认求助。",
    ),
    "run:replace": ActionPolicy(
        "run:replace", False, False, False, True, False, True,
        "只对已求助的独立验证题换题。",
    ),
    "run:retry_practice": ActionPolicy(
        "run:retry_practice", False, True, False, True, False, True,
        "只重试本人错后补练。",
    ),
    "run:warmup_check": ActionPolicy(
        "run:warmup_check", False, True, False, True, False, True,
        "核对本人练习前热身；答错时最多追加一次同目标练习。",
    ),
    "practice:submit": ActionPolicy(
        "practice:submit", False, True, False, False, False, True,
        "提交普通练习题；仍走原判分、回执和账本。",
    ),
}


def policy_for(name: str) -> ActionPolicy | None:
    return POLICIES.get(name)


def allows_during_independent_check(name: str) -> bool:
    policy = policy_for(name)
    return bool(policy and policy.allow_during_independent_check)


def is_read_only(name: str) -> bool:
    policy = policy_for(name)
    return bool(policy and policy.read_only)


def requires_personalization(name: str) -> bool:
    policy = policy_for(name)
    return bool(policy and policy.requires_personalization)

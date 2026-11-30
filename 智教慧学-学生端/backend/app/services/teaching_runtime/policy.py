"""教学运行时统一动作策略。

只描述“某动作在当前上下文是否允许”，不执行动作、不读写业务账本。
旧工具注册表、P1 执行器和 P5 正式命令都从这里取策略，避免三套判断漂移。
"""
from __future__ import annotations

from dataclasses import dataclass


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


POLICIES: dict[str, ActionPolicy] = {
    "read_learning_evidence": ActionPolicy(
        "read_learning_evidence", True, True, True, True, True, False,
        "只返回证据摘要，不含题面/选项/答案/解析。",
    ),
    "list_resumable_runs": ActionPolicy(
        "list_resumable_runs", True, True, True, True, False, False,
        "只返回可续接任务摘要。",
    ),
    "read_visible_source": ActionPolicy(
        "read_visible_source", True, True, False, True, True, False,
        "只返回本人可见教材摘录。",
    ),
    "read_learning_history": ActionPolicy(
        "read_learning_history", True, True, True, True, False, False,
        "只返回本人已授权会话摘要；不包含他人记录。",
    ),
    "read_review_due": ActionPolicy(
        "read_review_due", True, False, True, True, False, False,
        "独立验证期间不读取到期复习队列，避免夹带同类题。",
    ),
    "read_study_plan": ActionPolicy(
        "read_study_plan", True, True, True, True, False, False,
        "只读取本人学习路线草案/确认状态，不创建任务。",
    ),
    "compare_trace": ActionPolicy(
        "compare_trace", True, False, False, False, False, False,
        "独立验证期间可能直接核对当前题，默认拒绝。",
    ),
    "resolve_learning_target": ActionPolicy(
        "resolve_learning_target", True, False, False, True, False, False,
        "只核验已有资源与入口；独立验证期间不扩大可执行范围。",
    ),
    "find_reference": ActionPolicy(
        "find_reference", True, True, False, False, False, False,
        "只检索公开资料索引。",
    ),
    "read_fact_card": ActionPolicy(
        "read_fact_card", True, False, False, True, False, False,
        "事实卡含步骤和常见错误，独立验证期间可能泄露答案，默认拒绝。",
    ),
    "find_exercise": ActionPolicy(
        "find_exercise", True, False, False, False, False, False,
        "独立验证期间可能暴露同题或近似题，默认拒绝。",
    ),
    "simulate_example": ActionPolicy(
        "simulate_example", True, False, False, False, False, False,
        "独立验证期间可能直接算出当前题，默认拒绝。",
    ),
    "demonstrate_method": ActionPolicy(
        "demonstrate_method", True, False, False, False, False, False,
        "独立验证期间不展示可能相近的完整例题。",
    ),
    "demonstrate_process": ActionPolicy(
        "demonstrate_process", True, False, False, False, False, False,
        "生成的完整演示不用于独立验证。",
    ),
    "analyze_quantitative": ActionPolicy(
        "analyze_quantitative", True, False, False, False, False, False,
        "计算结果可直接给出数值，独立验证期间关闭。",
    ),
    "verify_material_quotes": ActionPolicy(
        "verify_material_quotes", True, False, False, False, False, False,
        "同会话本人材料取证，独立验证期间关闭。",
    ),
    "review_open_answer": ActionPolicy(
        "review_open_answer", True, False, False, False, False, False,
        "只给待复核反馈，独立验证期间关闭。",
    ),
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

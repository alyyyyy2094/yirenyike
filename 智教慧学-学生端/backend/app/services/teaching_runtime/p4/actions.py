"""由新的可验证作答驱动的教学动作切换。

提示阶梯只回答“要不要再加一点提示”；本模块回答“继续提示，还是换一种
教学动作”。规则只消费程序已核实的作答结果和已有策略尝试，不读模型自述，
也不把动作切换写成掌握度或正式成绩。

约束：
- 只有新的真实尝试才能推动动作变化；请求提示、重复发送或没有作答时保持原阶段。
- 独立验证期间只允许收束到独立作答，不升级为完整解。
- 动作只描述下一步怎么教，具体题面和判定仍由领域复算与等待快照负责。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.services.teaching_runtime.p4.state import TeachingState, TeachingStrategyAttempt

TeachingAction = Literal[
    "continue_hint",
    "check_orientation",
    "short_example",
    "contrast_rule",
    "prerequisite",
    "independent_transfer",
    "finish",
]

ACTION_LABELS: dict[str, str] = {
    "continue_hint": "继续加一点提示",
    "check_orientation": "核对记录方向",
    "short_example": "给一个更短的例子",
    "contrast_rule": "对照易混规则",
    "prerequisite": "补一个先修操作",
    "independent_transfer": "换新题独立作答",
    "finish": "收尾",
}

_INCORRECT = {"independent_incorrect", "assisted_incorrect"}
_CORRECT = {"independent_correct", "assisted_correct"}
_NO_NEW_ATTEMPT = {"hint_requested", "no_attempt"}


@dataclass(frozen=True)
class ActionDecision:
    action: TeachingAction
    reason: str
    consecutive_misses: int = 0

    @property
    def label(self) -> str:
        return ACTION_LABELS[self.action]


def consecutive_misses(attempts: list[TeachingStrategyAttempt], *, focus: str = "") -> int:
    """从最近一次尝试往前数连续的新错答；提示请求不打断，答对即清零。"""
    count = 0
    for item in reversed(attempts):
        if item.outcome in _CORRECT:
            break
        if item.outcome in _INCORRECT:
            if focus and item.evidence_ref and focus not in item.evidence_ref:
                break
            count += 1
        elif item.outcome in _NO_NEW_ATTEMPT:
            continue
    return count


def decide_action(state: TeachingState, *, outcome: str, focus: str = "",
                  independent_check: bool = False) -> ActionDecision:
    """按最近尝试和本轮结果选择下一步教学动作。

    `apply_outcome` 在写入本次尝试前调用本函数，因此这里把本轮新错答
    计入连续次数；读历史时用 `consecutive_misses` 即可。
    """
    misses = consecutive_misses(state.strategy_attempts, focus=focus)
    if outcome in _INCORRECT:
        misses += 1
    if independent_check:
        return ActionDecision("independent_transfer", "独立验证期间只收束到独立作答。", misses)
    if outcome in _NO_NEW_ATTEMPT:
        return ActionDecision("continue_hint", "没有新的可验证作答，保持原阶段。", misses)
    if outcome in _CORRECT:
        return ActionDecision("continue_hint", "本轮已接住帮助，回到最小提示。", misses)
    if misses <= 1:
        if focus == "orientation":
            return ActionDecision("check_orientation", "首次差异可能来自队列书写方向。", misses)
        return ActionDecision("continue_hint", "首次新错答先加一级最小提示。", misses)
    if misses == 2:
        if focus in {"scan", "hole", "pivot", "fifo", "discovery"}:
            return ActionDecision("short_example", "同一差异再次出现，换更短的例子。", misses)
        return ActionDecision("contrast_rule", "同一差异再次出现，对照易混规则。", misses)
    return ActionDecision("prerequisite", "同一差异连续出现，先补一个先修操作。", misses)


def next_pilot_action(*, stage: str, focus: str, correct: bool, direction_needed: bool,
                      probes: int) -> ActionDecision:
    """BFS/快排试点阶段转移；保持原有题序，只把动作和原因显式化。"""
    if stage in ("transfer", "recall"):
        return ActionDecision("finish", "独立题已完成，收束本轮。")
    if correct:
        return ActionDecision("independent_transfer", "当前检查点已核对，换新题独立作答。")
    if stage == "probe" and probes < 2 and direction_needed:
        return ActionDecision("check_orientation", "队列顺序可能有多种解释，先核对书写方向。")
    if stage == "probe":
        return ActionDecision("continue_hint", "首次差异已定位，先加一级最小提示。")
    if stage == "practice":
        action: TeachingAction = (
            "contrast_rule" if focus in {"fifo", "discovery", "orientation"} else "short_example"
        )
        return ActionDecision(action, "定向练习仍出现同一差异，换教法。")
    return ActionDecision("independent_transfer", "换教法后回到独立新题。")

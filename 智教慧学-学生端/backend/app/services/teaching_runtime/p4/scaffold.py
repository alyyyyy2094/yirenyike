"""提示阶梯：根据学生的新真实尝试升级、接住后淡出，并记录策略尝试。

规则只改教学状态，不判分、不写掌握度：
- 只有新的真实尝试（答错/提交）才允许升级；
- 学生接住帮助或独立做对后回到 rung 0；
- 独立验证期间封顶 rung 2，禁止完整解；
- 同一证据不重复记等级。
"""
from __future__ import annotations

from app.services.teaching_runtime.p4.actions import decide_action
from app.services.teaching_runtime.p4.state import TeachingState, TeachingStrategyAttempt

INDEPENDENT_MAX_RUNG = 2
MAX_RUNG = 5

_OUTCOMES = {
    "independent_correct",
    "independent_incorrect",
    "assisted_correct",
    "assisted_incorrect",
    "hint_requested",
    "no_attempt",
}


def apply_outcome(state: TeachingState, *, outcome: str, evidence_ref: str = "",
                  independent_check: bool = False, turn_id: str | None = None,
                  observed_rung: int | None = None, focus: str = "") -> TeachingStrategyAttempt | None:
    """更新提示阶梯并记录下一步动作；no_attempt 也记录为观察，不升级。"""
    if outcome not in _OUTCOMES:
        raise ValueError(f"未知的支架结果：{outcome}")
    evidence_ref = evidence_ref[:160]
    if any(item.outcome == outcome and item.evidence_ref == evidence_ref
           and item.started_turn_id == turn_id for item in state.strategy_attempts):
        return None
    decision = decide_action(state, outcome=outcome, focus=focus, independent_check=independent_check)
    attempt = TeachingStrategyAttempt(
        strategy=state.strategy.intent,
        scaffold_level=state.scaffold_level if observed_rung is None else observed_rung,
        hint_rung=state.hint_rung if observed_rung is None else observed_rung,
        outcome=outcome,
        evidence_ref=evidence_ref,
        started_turn_id=turn_id,
        action=decision.action,
    )
    state.strategy_attempts = [*state.strategy_attempts, attempt][-12:]
    if outcome == "hint_requested":
        state.last_take_up = False
        return attempt
    if outcome == "no_attempt":
        return attempt

    if outcome in {"independent_correct", "assisted_correct"}:
        state.hint_rung = 0
        state.scaffold_level = 0
        state.last_take_up = True
    else:
        # 只有新的真实尝试才升级；没有尝试的路径不会走到这里。
        state.hint_rung = min(MAX_RUNG, state.hint_rung + 1)
        state.scaffold_level = min(MAX_RUNG, state.scaffold_level + 1)
        state.last_take_up = False
    if independent_check:
        state.hint_rung = min(state.hint_rung, INDEPENDENT_MAX_RUNG)
        state.scaffold_level = min(state.scaffold_level, INDEPENDENT_MAX_RUNG)
    return attempt

"""提示阶梯：根据学生的新真实尝试升级、接住后淡出，并记录策略尝试。

规则只改教学状态，不判分、不写掌握度：
- 只有新的真实尝试（答错/提交）才允许升级；
- 学生接住帮助或独立做对后回到 rung 0；
- 独立验证期间封顶 rung 2，禁止完整解；
- 同一证据不重复记等级。
"""
from __future__ import annotations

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


def _append_attempt(state: TeachingState, *, outcome: str, evidence_ref: str,
                    turn_id: str | None) -> TeachingStrategyAttempt:
    attempt = TeachingStrategyAttempt(
        strategy=state.strategy.intent,
        scaffold_level=state.scaffold_level,
        hint_rung=state.hint_rung,
        outcome=outcome[:40],
        evidence_ref=evidence_ref[:160],
        started_turn_id=turn_id,
    )
    # 同一证据同一结果只记一次，避免重连/重试把历史刷满。
    if state.strategy_attempts:
        last = state.strategy_attempts[-1]
        if (last.outcome, last.evidence_ref) == (attempt.outcome, attempt.evidence_ref):
            return last
    state.strategy_attempts = [*state.strategy_attempts, attempt][-12:]
    return attempt


def apply_outcome(state: TeachingState, *, outcome: str, evidence_ref: str = "",
                  independent_check: bool = False, turn_id: str | None = None) -> TeachingStrategyAttempt | None:
    """更新提示阶梯；返回本次记录（no_attempt 也记录为观察，不升级）。"""
    if outcome not in _OUTCOMES:
        raise ValueError(f"未知的支架结果：{outcome}")
    if outcome == "hint_requested":
        state.last_take_up = False
        return _append_attempt(state, outcome=outcome, evidence_ref=evidence_ref, turn_id=turn_id)
    if outcome == "no_attempt":
        return _append_attempt(state, outcome=outcome, evidence_ref=evidence_ref, turn_id=turn_id)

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
    return _append_attempt(state, outcome=outcome, evidence_ref=evidence_ref, turn_id=turn_id)

"""P4 学生卡与支架记录方法组；由 P4TeachingRuntime 组合。"""
from __future__ import annotations

from typing import Any

from app.models.consolidation import UserPreference
from app.services.learning_strategy_attempts import LearningStrategyAttemptService
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
from app.services.teaching_runtime.p4.scaffold import apply_outcome
from app.services.teaching_runtime.p4.state import TeachingState, dump_state


class PersonalizationMixin:
    async def _personalization_enabled(self, student: int) -> bool:
        preference = await self.db.get(UserPreference, student)
        return not (preference is not None and preference.personalization is False)


    async def _personalization_context(self, state: RuntimeGraphState, enabled: bool) -> dict[str, Any] | None:
        """每回合只构建一次学生卡；失败降级为空，不阻断教学。"""
        if "personalization_context" in state:
            return state.get("personalization_context")
        if not enabled:
            state["personalization_context"] = None
            return None
        try:
            from app.services.learning_learner_state import (
                LearningLearnerStateService,
                compact_learner_state,
            )
            snapshot = await LearningLearnerStateService().build(
                self.db, int(state["student_id"]), int(state["course_id"]),
            )
            card = compact_learner_state(snapshot) if snapshot.personalization_enabled else None
        except Exception:
            card = None
        state["personalization_context"] = card
        return card


    async def _record_scaffold(self, turn, state: RuntimeGraphState, *, outcome: str,
                               evidence_ref: str = "", persist: bool = True, observed_rung: int | None = None,
                               focus: str = "") -> None:
        """记录一次提示阶梯结果；只改教学状态，不影响判分和账本。"""
        teaching = TeachingState.model_validate(state["teaching"])
        independent = await self._independent_check(int(state["student_id"]), int(state["course_id"]), state=state)
        attempt = apply_outcome(
            teaching, outcome=outcome, evidence_ref=evidence_ref,
            independent_check=independent, turn_id=turn.id, observed_rung=observed_rung, focus=focus,
        )
        state["teaching"] = dump_state(teaching)
        if persist:
            if attempt is not None:
                await LearningStrategyAttemptService().record(
                    self.db, int(state["student_id"]), int(state["course_id"]), teaching, attempt,
                )
            await self._save_teaching(turn, state, event={
                "kind": "scaffold_updated", "outcome": outcome,
                "hint_rung": teaching.hint_rung, "scaffold_level": teaching.scaffold_level,
                "last_take_up": teaching.last_take_up,
                "action": attempt.action if attempt is not None else "",
            })



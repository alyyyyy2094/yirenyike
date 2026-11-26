"""学习主线：任务/草案/路线/学情/复习的优先级与只读组合。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.schemas.learning_course_status import StudyPlanListResponse, StudyPlanStep
from app.schemas.learning_personalization import LearnerStateSnapshot
from app.services.learning_spine import (
    LearningSpineService,
    choose_primary_action,
    next_step,
)
from app.services.teaching_runtime.p4.coordinator import build_step_input
from app.services.teaching_runtime.p4.state import empty_state


def _step(*, action: str = "start", run_id: str | None = None,
          progress_status: str = "not_started") -> StudyPlanStep:
    return StudyPlanStep(
        id=11, position=2, chapter_uid="c6", chapter_name="第6章 图",
        section_uid="s63", section_name="6.3 图的遍历", capability_id="section.6.3",
        method="bfs", method_label="BFS", action=action, stage="new",
        reason_code="weak_evidence", reason_text="最近错题集中在这里。",
        estimated_minutes=20, status="observed_difficulty",
        flags={
            "verified": False, "in_progress": progress_status == "in_progress",
            "observed_difficulty": True, "pending_verification": False,
            "missing_records": False,
        },
        progress={
            "status": progress_status, "verification_status": "not_started",
            "run_id": run_id, "run_status": "active" if run_id else None,
            "completion_mode": None, "independent_passed": 0, "required_checks": 2,
        },
        run_id=run_id,
    )


def _state(**overrides) -> LearnerStateSnapshot:
    data = dict(
        course_id=10, course_name="数据结构",
        captured_at=datetime(2026, 11, 26, 12, 0),
        evidence_version="ev-1", personalization_enabled=True,
        review_due_total=0,
    )
    data.update(overrides)
    return LearnerStateSnapshot(**data)


class SpinePriorityTests(unittest.TestCase):
    def test_task_wins_over_plan(self):
        action = choose_primary_action(
            _state(), SimpleNamespace(message="草案", next_step=_step()), "draft",
            {"id": "run-1", "goal": "继续 BFS", "status": "active", "minutes": 20},
        )
        self.assertEqual(action.kind, "continue_task")
        self.assertEqual(action.run_id, "run-1")

    def test_draft_plan_wins_when_no_task(self):
        action = choose_primary_action(
            _state(), SimpleNamespace(message="草案待确认", next_step=_step()), "draft", None,
        )
        self.assertEqual(action.kind, "plan")
        self.assertEqual(action.section_uid, "s63")

    def test_active_plan_step(self):
        action = choose_primary_action(
            _state(), SimpleNamespace(message="", next_step=_step(action="review")), "active", None,
        )
        self.assertEqual(action.kind, "review")
        self.assertEqual(action.title, "6.3 图的遍历 · BFS")

    def test_state_next_action_and_review_fallback(self):
        state = _state(next_section_uid="s63", next_section_name="6.3 图的遍历",
                       next_action="verify", next_reason="先完成独立验证", next_minutes=20)
        action = choose_primary_action(state, None, "none", None)
        self.assertEqual(action.kind, "verify")
        self.assertEqual(action.section_uid, "s63")

        review = choose_primary_action(_state(review_due_total=3), None, "none", None)
        self.assertEqual(review.kind, "review")
        self.assertEqual(review.minutes, 10)

    def test_no_action(self):
        action = choose_primary_action(_state(), None, "none", None)
        self.assertEqual(action.kind, "none")


class SpineNextTests(unittest.TestCase):
    def test_plan_next_and_review_next(self):
        plan = SimpleNamespace(next_step=_step())
        self.assertEqual(next_step(SimpleNamespace(kind="plan"), plan, _state()).kind, "plan")
        self.assertEqual(next_step(SimpleNamespace(kind="review"), plan, _state()).kind, "verify")
        follow = next_step(SimpleNamespace(kind="start_task", section_uid="other"), plan, _state())
        self.assertEqual(follow.kind, "task")


class CoordinatorPayloadTests(unittest.TestCase):
    def test_build_step_input_carries_personalization_context(self):
        payload = build_step_input(
            state=empty_state(), message="继续 BFS", last_observation=None,
            student_id=101, course_id=10, section_uid="s63",
            independent_check=False,
            remaining={"model_calls": 2, "expert_calls": 1, "tool_calls": 2, "steps": 3},
            personalization_context={"weak_nodes": [{"node_name": "BFS"}]},
        )
        self.assertEqual(payload["personalization_context"]["weak_nodes"][0]["node_name"], "BFS")
        self.assertEqual(payload["teaching_policy"]["max_hint_rung"], 3)
        self.assertEqual(payload["teaching_policy"]["hint_rung"], 0)

    def test_independent_check_caps_hint_rung(self):
        payload = build_step_input(
            state=empty_state(), message="独立做一道", last_observation=None,
            student_id=101, course_id=10, section_uid="s63",
            independent_check=True,
            remaining={"model_calls": 2, "expert_calls": 1, "tool_calls": 2, "steps": 3},
        )
        self.assertEqual(payload["teaching_policy"]["max_hint_rung"], 2)
        self.assertEqual(payload["teaching_policy"]["answer_policy"], "hints_only")


class SpineServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_build_uses_state_action_without_plan_or_task(self):
        state = _state(next_section_uid="s63", next_section_name="6.3 图的遍历",
                       next_action="review", next_reason="复习到期", next_minutes=15)
        with patch("app.services.learning_spine.LearningLearnerStateService.build",
                   AsyncMock(return_value=state)), \
             patch("app.services.learning_spine.LearningStudyPlanService.current",
                   AsyncMock(return_value=StudyPlanListResponse(status="none"))), \
             patch("app.services.learning_spine.LearningRunService.list_runs",
                   AsyncMock(return_value=[])), \
             patch.object(LearningSpineService, "_contract", AsyncMock(return_value=None)):
            spine = await LearningSpineService().build(AsyncMock(), 101, 10)
        self.assertEqual(spine.primary_action.kind, "review")
        self.assertEqual(spine.plan.status, "none")
        self.assertTrue(spine.why)

    async def test_build_maps_resumable_task(self):
        state = _state()
        task = {
            "id": "run-1", "goal": "完成 BFS 入队标记", "status": "active",
            "current_activity_id": "act-1", "next_activity_mode": "practice",
            "independent_passed": 0, "minutes": 20,
        }
        with patch("app.services.learning_spine.LearningLearnerStateService.build",
                   AsyncMock(return_value=state)), \
             patch("app.services.learning_spine.LearningStudyPlanService.current",
                   AsyncMock(return_value=StudyPlanListResponse(status="none"))), \
             patch("app.services.learning_spine.LearningRunService.list_runs",
                   AsyncMock(return_value=[task])), \
             patch.object(LearningSpineService, "_contract", AsyncMock(return_value=None)):
            spine = await LearningSpineService().build(AsyncMock(), 101, 10)
        self.assertEqual(spine.primary_action.kind, "continue_task")
        self.assertEqual(spine.primary_action.run_id, "run-1")
        self.assertEqual(spine.task.run_id, "run-1")
        self.assertEqual(spine.task.minutes, 20)


if __name__ == "__main__":
    unittest.main()

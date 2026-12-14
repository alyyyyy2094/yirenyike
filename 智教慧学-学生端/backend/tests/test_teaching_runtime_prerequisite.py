"""P4 诊断回合接线：off/shadow/on 与 facts/hypotheses/unknowns。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.teaching_runtime.p4.roles import RolesMixin
from app.services.teaching_runtime.p4.state import TeachingState


def _report():
    return SimpleNamespace(model_dump=lambda mode="json": {
        "status": "resolved",
        "section_name": "6.3 图的遍历",
        "recent_errors": [],
        "stuck_points": [],
        "mistake_patterns": [],
    })


def _gap():
    return {
        "schema_version": "prerequisite-gap.v1",
        "status": "ok",
        "message": "",
        "gaps": [{
            "node_uid": "uid-fifo",
            "node_name": "队列：先进先出",
            "depth": 1,
            "mastery": {"degree": 1.2, "answered": 2, "status": "weak"},
            "evidence": {"text": "BFS 用队列保存待访问节点。"},
            "decision": {"recommended": "probe_prerequisite"},
        }],
        "decision": {"recommended": "probe_prerequisite"},
        "writes_mastery": False,
    }


def _state(node_uid="uid-bfs"):
    teaching = TeachingState()
    return {
        "teaching": teaching.model_dump(mode="json"),
        "student_id": 1,
        "course_id": 1,
        "task_context": {"section_uid": "uid-6.3", "node_uid": node_uid},
        "current_action": {"focus": "fifo"},
    }


class DummyRuntime(RolesMixin):
    def __init__(self):
        self.db = object()
        self.events = []

    async def _event(self, turn, kind, payload, commit=False):
        self.events.append((kind, payload))

    def _finish_with_artifact(self, state, text, artifact_type, data):
        return {"text": text, "artifact_type": artifact_type, "data": data, "state": state}


class DiagnosePrerequisiteTests(unittest.IsolatedAsyncioTestCase):
    async def test_on_adds_prerequisite_fact_and_hypothesis(self):
        runtime = DummyRuntime()
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build",
                   new=AsyncMock(return_value=_gap())), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="on")):
            result = await runtime._diagnose_turn(None, _state(), "诊断一下")
        self.assertIn("前置：队列：先进先出", result["text"])
        self.assertIn("可能与前置", result["text"])
        self.assertEqual(result["data"]["prerequisite_gap"]["status"], "ok")

    async def test_shadow_records_event_but_not_text(self):
        runtime = DummyRuntime()
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build",
                   new=AsyncMock(return_value=_gap())), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="shadow")):
            result = await runtime._diagnose_turn(None, _state(), "诊断一下")
        self.assertNotIn("前置：", result["text"])
        self.assertNotIn("prerequisite_gap", result["data"])
        self.assertEqual(runtime.events[0][0], "prerequisite_gap")

    async def test_off_does_not_call_gap_service(self):
        build = AsyncMock(return_value=_gap())
        runtime = DummyRuntime()
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build", new=build), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="off")):
            await runtime._diagnose_turn(None, _state(), "诊断一下")
        build.assert_not_awaited()

    async def test_missing_node_uid_does_not_call_gap_service(self):
        build = AsyncMock(return_value=_gap())
        runtime = DummyRuntime()
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build", new=build), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="on")):
            await runtime._diagnose_turn(None, _state(node_uid=""), "诊断一下")
        build.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()

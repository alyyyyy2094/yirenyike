"""P4 诊断回合接线：off/shadow/on、前置检查题与分流。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.teaching_runtime.p4 import course_checkpoints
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


def _gap(with_probe=False):
    top = {
        "node_uid": "uid-fifo",
        "node_name": "队列：先进先出",
        "depth": 1,
        "mastery": {"degree": 1.2, "answered": 2, "status": "weak"},
        "evidence": {"text": "BFS 用队列保存待访问节点。"},
        "why": {"available": True, "text": "BFS 用队列保存待访问节点。"},
        "where": {"available": False, "text": ""},
        "what_if_missing": {"available": True, "text": "只看入队顺序会出现 D 先出队。"},
        "relevance": "direct",
        "confidence": "high",
        "probe": {"available": True, "topic_key": "section:6.3", "section_code": "6.3",
                  "kind": "graph_traversal", "question_hint": "判断图的遍历序列。"}
        if with_probe else {"available": False},
    }
    return {
        "schema_version": "prerequisite-gap.v1",
        "status": "ok",
        "message": "",
        "current": {
            "node_uid": "uid-bfs", "node_name": "广度优先搜索",
            "section_uid": "uid-6.3", "focus": "discovery",
        },
        "gaps": [top],
        "decision": {
            "recommended": "probe_prerequisite" if with_probe else "review_prerequisite",
            "reason": "测试",
            "current_action": "keep_current",
            "fallback": "继续当前补练。",
        },
        "writes_mastery": False,
    }


def _state(node_uid="uid-bfs", focus="discovery"):
    teaching = TeachingState()
    return {
        "teaching": teaching.model_dump(mode="json"),
        "student_id": 1,
        "course_id": 1,
        "task_context": {"section_uid": "uid-6.3", "node_uid": node_uid},
        "current_action": {"focus": focus},
    }


class DummyRuntime(RolesMixin):
    def __init__(self):
        self.db = object()
        self.events = []
        self.wait_decision = None
        self.switched_to = None
        self.practice_section = None

    async def _event(self, turn, kind, payload, commit=False):
        self.events.append((kind, payload))

    def _finish_with_artifact(self, state, text, artifact_type, data):
        return {"text": text, "artifact_type": artifact_type, "data": data, "state": state}

    async def _wait_state(self, turn, state, wait_decision):
        self.wait_decision = wait_decision
        return {"wait": wait_decision, "state": state}

    async def _switch_capability(self, turn, state, capability):
        self.switched_to = capability
        return {**state, "capability": capability}

    async def _reviewed_practice(self, turn, state, section_code, *, method="", question_type=""):
        self.practice_section = section_code
        return {"practice_started": section_code, "state": state}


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

    async def test_on_issues_probe_when_decision_and_trigger(self):
        runtime = DummyRuntime()
        question = course_checkpoints.select_question("section:6.3", "", "probe", set())
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build",
                   new=AsyncMock(return_value=_gap(with_probe=True))), \
             patch("app.services.prerequisite_probe.select_probe",
                   new=lambda *args, **kwargs: question), \
             patch("app.services.learning_general_resources.exposed_rule_variants",
                   new=AsyncMock(return_value=set())), \
             patch("app.services.learning_preview_exposure.record_preview_exposure",
                   new=AsyncMock(return_value=object())), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="on")):
            result = await runtime._diagnose_turn(None, _state(), "帮我诊断 BFS 卡在哪")
        wait = result["wait"]
        payload = wait["wait_payload"]["prerequisite_probe"]
        self.assertEqual(payload["question"]["key"], question.key)
        self.assertFalse(payload["recorded_grade"])
        self.assertTrue(wait["binding"]["prerequisite_probe"])
        self.assertEqual(wait["prompt"], question.prompt())
        text = result["state"]["partial_replies"][0]
        self.assertIn("前置：队列：先进先出", text)
        self.assertIn("为什么", text)
        self.assertIn("不补会怎样", text)

    async def test_on_unseen_asks_without_judging_weak(self):
        runtime = DummyRuntime()
        gap = _gap(with_probe=False)
        gap["gaps"][0]["mastery"] = {"degree": 0.0, "answered": 0, "status": "unseen"}
        gap["decision"]["recommended"] = "explain_only"
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build",
                   new=AsyncMock(return_value=gap)), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="on")):
            result = await runtime._diagnose_turn(None, _state(), "帮我诊断 BFS 卡在哪")
        self.assertIn("未确认", result["text"])
        self.assertIn("不判薄弱", result["text"])
        self.assertIsNone(runtime.wait_decision)

    async def test_on_without_trigger_records_only(self):
        runtime = DummyRuntime()
        with patch("app.services.learning_section_service.LearningSectionService.diagnose",
                   new=AsyncMock(return_value=_report())), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService.build",
                   new=AsyncMock(return_value=_gap(with_probe=True))), \
             patch("app.services.teaching_runtime.p4.roles.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="on")):
            result = await runtime._diagnose_turn(None, _state(), "看看我最近学得怎么样")
        self.assertNotIn("前置：", result["text"])
        self.assertNotIn("prerequisite_gap", result["data"])
        self.assertTrue(any(kind == "prerequisite_gap" for kind, _ in runtime.events))

    def _probe_payload(self):
        question = course_checkpoints.select_question("section:6.3", "", "probe", set())
        payload = {
            "version": 1,
            "prerequisite": {"node_uid": "uid-traversal", "node_name": "图的遍历"},
            "current": {"node_uid": "uid-bfs", "node_name": "广度优先搜索"},
            "question": question.model_dump(mode="json"),
            "section_code": "6.3",
            "topic_key": "section:6.3",
            "recorded_grade": False,
        }
        return payload, question

    async def test_resume_correct_returns_to_current(self):
        runtime = DummyRuntime()
        probe, question = self._probe_payload()
        result = await runtime._resume_prerequisite_probe(
            None, _state(), {"selected_option": question.key}, probe,
        )
        self.assertEqual(result["artifact_type"], "practice_feedback")
        self.assertEqual(result["data"]["branch"], "return_to_current")
        self.assertFalse(result["data"]["recorded_grade"])
        self.assertIn("检查通过", result["text"])
        self.assertEqual(runtime.events[-1][0], "prerequisite_probe_observed")

    async def test_resume_wrong_routes_to_prerequisite_practice(self):
        runtime = DummyRuntime()
        probe, question = self._probe_payload()
        wrong = next(key for key in question.choices if key != question.key)
        result = await runtime._resume_prerequisite_probe(
            None, _state(), {"selected_option": wrong}, probe,
        )
        self.assertEqual(runtime.switched_to, "practice")
        self.assertEqual(runtime.practice_section, "6.3")
        self.assertEqual(result["practice_started"], "6.3")
        artifact = result["state"]["artifacts"][-1]
        self.assertEqual(artifact["data"]["branch"], "remediate_prerequisite")
        self.assertFalse(artifact["data"]["recorded_grade"])

    async def test_resume_invalid_answer_reprompts(self):
        runtime = DummyRuntime()
        probe, _question = self._probe_payload()
        result = await runtime._resume_prerequisite_probe(
            None, _state(), {"answer": "不是选项"}, probe,
        )
        self.assertIn("请按题面要求作答", runtime.wait_decision["prompt"])
        self.assertIsNotNone(result["wait"])


if __name__ == "__main__":
    unittest.main()

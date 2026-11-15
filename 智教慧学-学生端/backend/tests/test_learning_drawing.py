"""对话绘图：Agent 参数提取、确定性演算和独立验证门禁。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun
from app.schemas.learning_drawing import ResolveDrawing
from app.services.learning_drawing_service import LearningDrawingService, _target_index

EDGES = [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]]


class FakeDb:
    def __init__(self, run=None, activity=None, attempt=None):
        self.run = run
        self.activity = activity
        self.attempt = attempt

    async def get(self, model, key):
        if model is LearningRun:
            return self.run
        if model is LearningActivity:
            return self.activity
        return None

    async def scalar(self, statement):
        return self.attempt


def agent_result(draft):
    return {"success": True, "draft": draft, "error": None,
            "call_record": {"model": "fake", "trace_id": "drawing:trace", "model_requests": 1}}


class DrawingServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.service = LearningDrawingService()
        self.student = 101

    async def resolve(self, draft, *, data=None, db=None):
        with patch("app.services.learning_drawing_service.PlanningClient") as client:
            client.return_value.extract_drawing_intent = AsyncMock(return_value=agent_result(draft))
            return await self.service.resolve(db or FakeDb(), self.student,
                                              data or ResolveDrawing(message="A–B、A–C、B–D、C–D，从 A 开始"))

    async def test_success_returns_graph_and_steps(self):
        result = await self.resolve({"status": "intent", "edges": EDGES, "start": "A",
                                     "target": None, "question": ""})
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.graph["vertices"], ["A", "B", "C", "D"])
        self.assertEqual(len(result.steps), 5)
        self.assertIsNone(result.target_index)
        self.assertIn("A", result.reply)

    async def test_target_enqueue_stops_at_first_enqueue(self):
        result = await self.resolve({"status": "intent", "edges": EDGES, "start": "A",
                                     "target": {"vertex": "D", "event": "enqueue", "occurrence": 1},
                                     "question": ""})
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.target_index, 2)
        self.assertEqual(len(result.steps), 3)
        self.assertEqual(result.steps[-1]["queue"], ["C", "D"])
        self.assertIn("D 第 1 次入队", result.reply)

    async def test_missing_start_is_clarification(self):
        result = await self.resolve({"status": "clarify", "edges": [], "start": None,
                                     "target": None, "question": "从哪个顶点开始画？"})
        self.assertEqual(result.status, "clarify")
        self.assertEqual(result.clarification, "从哪个顶点开始画？")

    async def test_non_drawing_is_rejected(self):
        result = await self.resolve({"status": "reject", "edges": [], "start": None,
                                     "target": None, "question": ""})
        self.assertEqual(result.status, "rejected")
        self.assertIn("BFS", result.reply)

    async def test_invalid_graph_returns_422(self):
        with self.assertRaises(HTTPException) as caught:
            await self.resolve({"status": "intent", "edges": [["A", "A"]], "start": "A",
                                "target": None, "question": ""})
        self.assertEqual(caught.exception.status_code, 422)

    async def test_agent_failure_returns_503(self):
        with patch("app.services.learning_drawing_service.PlanningClient") as client:
            client.return_value.extract_drawing_intent = AsyncMock(return_value={
                "success": False, "error": {"code": "MODEL_DRAWING_INVALID", "message": "失败"}})
            with self.assertRaises(HTTPException) as caught:
                await self.service.resolve(FakeDb(), self.student, ResolveDrawing(message="A-B，从 A 开始画"))
        self.assertEqual(caught.exception.status_code, 503)

    async def test_independent_check_requires_confirmed_help(self):
        run = SimpleNamespace(id="run-1", stu_id=self.student)
        activity = SimpleNamespace(id="act-1", run_id="run-1", stu_id=self.student, mode="independent_check")
        attempt = SimpleNamespace(id="att-1", status="open", assisted=False)
        db = FakeDb(run, activity, attempt)
        with patch("app.services.learning_drawing_service.PlanningClient") as client:
            with self.assertRaises(HTTPException) as caught:
                await self.service.resolve(db, self.student, ResolveDrawing(
                    message="A–B，从 A 开始画", run_id="run-1", activity_id="act-1"))
        self.assertEqual(caught.exception.status_code, 409)
        client.return_value.extract_drawing_intent.assert_not_called()

    async def test_independent_check_after_help_is_allowed(self):
        run = SimpleNamespace(id="run-1", stu_id=self.student)
        activity = SimpleNamespace(id="act-1", run_id="run-1", stu_id=self.student, mode="independent_check")
        attempt = SimpleNamespace(id="att-1", status="open", assisted=True)
        db = FakeDb(run, activity, attempt)
        result = await self.resolve({"status": "intent", "edges": EDGES, "start": "A",
                                     "target": None, "question": ""}, data=ResolveDrawing(
            message="A–B、A–C、B–D、C–D，从 A 开始画", run_id="run-1", activity_id="act-1"), db=db)
        self.assertEqual(result.status, "ok")

    async def test_foreign_run_is_hidden(self):
        run = SimpleNamespace(id="run-1", stu_id=999)
        db = FakeDb(run, None, None)
        with self.assertRaises(HTTPException) as caught:
            await self.service.resolve(db, self.student, ResolveDrawing(message="A-B", run_id="run-1"))
        self.assertEqual(caught.exception.status_code, 404)


class TargetIndexTests(unittest.TestCase):
    def test_dequeue_uses_visit_order(self):
        steps = [
            {"queue": ["A"], "order": []},
            {"queue": ["B", "C"], "order": ["A"], "active": "A"},
            {"queue": ["C", "D"], "order": ["A", "B"], "active": "B"},
        ]
        self.assertEqual(_target_index(steps, {"vertex": "B", "event": "dequeue", "occurrence": 1}), 2)

    def test_missing_target_returns_none(self):
        steps = [{"queue": ["A"], "order": []}]
        self.assertIsNone(_target_index(steps, {"vertex": "Z", "event": "enqueue", "occurrence": 1}))

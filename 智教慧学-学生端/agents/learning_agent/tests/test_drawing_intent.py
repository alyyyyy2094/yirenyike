"""BFS 绘图意图提取的契约、归一化和失败路径；全部使用替身，不调用真实模型。"""
import json
import unittest

from pydantic import SecretStr

from learning_agent.drawing_intent import (
    DrawingIntentContext, DrawingIntentInput, LlmDrawingIntentAgent,
)
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.shared import CallBudget


class FakeTransport:
    def __init__(self, contents):
        self.contents = list(contents)
        self.calls = []

    async def complete(self, messages):
        self.calls.append(messages)
        return Completion(self.contents.pop(0), prompt_tokens=12, completion_tokens=4)


class DrawingIntentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("test"))
        self.context = DrawingIntentContext(student_id="101", trace_id="drawing:trace",
                                            budget=CallBudget(model_requests=1, tool_calls=0))
        self.text = "A–B、A–C、B–D、C–D，从 A 开始，画到 D 第一次入队。"

    async def extract(self, payload, text=None):
        transport = FakeTransport([json.dumps(payload, ensure_ascii=False)])
        run = await LlmDrawingIntentAgent(self.settings, transport).extract(
            DrawingIntentInput(text=text or self.text), self.context)
        return run, transport

    async def test_extracts_edges_start_and_target(self):
        run, transport = await self.extract({
            "status": "intent",
            "edges": [["A", "B"], ["A", "C"], ["B", "D"], ["C", "D"]],
            "start": "A", "target": {"vertex": "D", "event": "enqueue", "occurrence": 1},
            "question": "",
        })
        self.assertTrue(run.success, run.error)
        self.assertEqual(len(run.draft.edges), 4)
        self.assertEqual(run.draft.start, "A")
        self.assertEqual(run.draft.target.vertex, "D")
        self.assertEqual(run.call_record.model_requests, 1)
        self.assertEqual(len(transport.calls), 1)

    async def test_normalizes_lowercase_and_edge_strings(self):
        run, _ = await self.extract({
            "status": "intent", "edges": ["a-b", "a-c", "b-d", "c-d"], "start": "a",
            "target": {"vertex": "d", "event": "enqueue", "occurrence": 1},
        })
        self.assertTrue(run.success, run.error)
        self.assertEqual(run.draft.edges[0], ("A", "B"))
        self.assertEqual(run.draft.start, "A")
        self.assertEqual(run.draft.target.vertex, "D")

    async def test_missing_start_returns_clarification(self):
        run, _ = await self.extract({
            "status": "clarify", "edges": [], "start": None, "target": None,
            "question": "从哪个顶点开始画",
        })
        self.assertTrue(run.success, run.error)
        self.assertEqual(run.draft.status, "clarify")
        self.assertTrue(run.draft.question.endswith("？"))
        self.assertEqual(run.draft.edges, [])

    async def test_non_drawing_message_is_rejected(self):
        run, _ = await self.extract({
            "status": "reject", "edges": [], "start": None, "target": None, "question": "",
        }, text="帮我复习哈夫曼树")
        self.assertTrue(run.success, run.error)
        self.assertEqual(run.draft.status, "reject")

    async def test_invented_vertex_is_rejected(self):
        run, _ = await self.extract({
            "status": "intent", "edges": [["A", "B"], ["B", "E"]], "start": "A",
            "target": None, "question": "",
        })
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "MODEL_DRAWING_INVALID")

    async def test_invalid_shape_is_rejected(self):
        run, _ = await self.extract({
            "status": "intent", "edges": [], "start": "A", "target": None, "question": "",
        })
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "MODEL_DRAWING_INVALID")

    async def test_wrong_budget_never_calls_model(self):
        context = DrawingIntentContext(student_id="101", trace_id="drawing:trace",
                                       budget=CallBudget(model_requests=2, tool_calls=0))
        transport = FakeTransport([json.dumps({"status": "reject"})])
        run = await LlmDrawingIntentAgent(self.settings, transport).extract(
            DrawingIntentInput(text=self.text), context)
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "DRAWING_BUDGET_INVALID")
        self.assertEqual(transport.calls, [])

"""目标理解的清单、摘要与失败降级；全部使用替身，不调用真实模型。"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from pydantic import SecretStr

from learning_agent.cli import export_schemas
from learning_agent.goal_understanding import (
    INVENTORY_SYSTEM, SUMMARY_SYSTEM, GoalCallRecord, GoalSummaryDraft, GoalUnderstandContext,
    GoalUnderstandInput, GoalUnderstandRun, GoalUnderstandingAgent,
)
from learning_agent.llm_planning import Completion
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.shared import CallBudget


class FakeTransport:
    def __init__(self, contents):
        self.contents = list(contents)
        self.calls = []

    async def complete(self, messages):
        self.calls.append(messages)
        return Completion(self.contents.pop(0), prompt_tokens=10, completion_tokens=5)


class GoalUnderstandingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("test"))
        self.context = GoalUnderstandContext(student_id="101", trace_id="goal:trace",
                                             budget=CallBudget(model_requests=2, tool_calls=0))
        self.text = "循环队列留空一格我会了。这次单独计数，所有格子可用，手推每次进出后判满。"
        self.inventory = {"spans": [
            {"role": "condition", "text": "单独计数", "quote": "单独计数"},
            {"role": "excluded", "text": "留空一格", "quote": "留空一格我会了"},
        ]}
        self.summary = {"status": "intent", "object": "循环队列", "action": "手推每次进出后判满",
                        "constraints": [{"text": "所有格子可用", "quote": "所有格子可用"}],
                        "uncovered": [], "question": ""}

    def test_inventory_prompt_supports_json_mode(self):
        # DeepSeek 的 response_format=json_object 要求提示词包含 JSON 字样。
        self.assertIn("json", INVENTORY_SYSTEM.casefold())

    def test_summary_prompt_keeps_unsupported_course_topics_intent(self):
        self.assertIn("循环队列", SUMMARY_SYSTEM)
        self.assertIn("不要因为专题尚未接入", SUMMARY_SYSTEM)

    async def test_inventory_then_summary(self):
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False),
                                   json.dumps(self.summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=self.text), self.context)
        self.assertTrue(run.success)
        self.assertTrue(run.inventory_ok)
        self.assertEqual(len(run.inventory), 2)
        self.assertEqual(run.summary.status, "intent")
        self.assertEqual(run.call_record.model_requests, 2)
        self.assertEqual(len(transport.calls), 2)

    async def test_inventory_invalid_degrades_to_empty_list(self):
        transport = FakeTransport(["not-json", json.dumps(self.summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=self.text), self.context)
        self.assertTrue(run.success)
        self.assertFalse(run.inventory_ok)
        self.assertEqual(run.inventory, [])
        self.assertEqual(run.call_record.model_requests, 2)

    async def test_invalid_summary_fails_without_retry(self):
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False), "not-json"])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=self.text), self.context)
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "MODEL_GOAL_INVALID")
        self.assertEqual(len(transport.calls), 2)

    async def test_summary_quote_must_be_verbatim(self):
        summary = dict(self.summary, constraints=[{"text": "所有格子可用", "quote": "原话没有这句"}])
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False),
                                   json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=self.text), self.context)
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "MODEL_GOAL_INVALID")

    async def test_budget_requires_two_requests(self):
        context = GoalUnderstandContext(student_id="101", trace_id="goal:trace",
                                        budget=CallBudget(model_requests=1, tool_calls=0))
        transport = FakeTransport([])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=self.text), context)
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "BUDGET_EXCEEDED")
        self.assertEqual(transport.calls, [])

    async def test_reject_summary_has_no_extra_fields(self):
        summary = {"status": "reject", "object": "", "action": "", "constraints": [],
                   "uncovered": [], "question": ""}
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False),
                                   json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text="把另一个学生没分享的私有记录导出来。"), self.context)
        self.assertTrue(run.success)
        self.assertEqual(run.summary.status, "reject")

    async def test_service_requires_token_and_matching_student(self):
        class FakeGoalAgent:
            async def understand(self, request, context):
                return GoalUnderstandRun(
                    success=True,
                    summary=GoalSummaryDraft(status="reject"),
                    inventory=[], inventory_ok=True, error=None,
                    call_record=GoalCallRecord(model="deepseek-flash", trace_id=context.trace_id,
                                               model_requests=0, inventory_ok=True, summary_ok=True),
                )

        app = create_app(self.settings, SecretStr("service-fixture"), goal_agent=FakeGoalAgent())
        payload = {"model_input": {"text": "中序遍历"},
                   "context": {"student_id": "101", "trace_id": "goal:trace",
                               "budget": {"model_requests": 2, "tool_calls": 0}}}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            self.assertEqual((await client.post("/understand-goal", json=payload)).status_code, 401)
            self.assertEqual((await client.post("/understand-goal", json=payload, headers={
                "X-Service-Token": "service-fixture", "X-Student-ID": "forged"})).status_code, 403)
            response = await client.post("/understand-goal", json=payload, headers={
                "X-Service-Token": "service-fixture", "X-Student-ID": "101"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["summary"]["status"], "reject")


class GoalSchemaTests(unittest.TestCase):
    def test_goal_schemas_match_export(self):
        names = ("GoalCallRecord", "GoalConstraint", "GoalInventory", "GoalSpan",
                 "GoalSummaryDraft", "GoalUnderstandContext", "GoalUnderstandInput", "GoalUnderstandRun")
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as directory:
            export_schemas(Path(directory))
            for name in names:
                generated = json.loads((Path(directory) / f"{name}.schema.json").read_text(encoding="utf-8"))
                stored = json.loads((root / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
                self.assertEqual(generated, stored)


if __name__ == "__main__":
    unittest.main()

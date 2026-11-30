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
    async def test_more_than_five_short_clarifications_are_accepted_without_dropping_history(self):
        turns = [dict(question="本次补充什么？", answer=f"第 {i} 轮保留循环队列计数条件。") for i in range(25)]
        request = GoalUnderstandInput(text="学习循环队列", clarifications=turns)
        self.assertEqual(len(request.clarifications), 25)
        self.assertIn("第 0 轮", request.clarifications[0].answer)
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            GoalUnderstandInput(text="学习循环队列", clarifications=[dict(question="需要哪些补充？", answer="字" * 1000)] * 7)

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

    async def test_summary_accepts_search_terms_for_fuzzy_goal(self):
        summary = dict(self.summary, search_terms=["哈夫曼树", "带权路径长度"])
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False),
                                   json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=self.text), self.context)
        self.assertTrue(run.success)
        self.assertEqual(run.summary.search_terms, ["哈夫曼树", "带权路径长度"])

    async def test_clarify_clears_search_terms(self):
        summary = {"status": "clarify", "object": "排序", "question": "你想学哪一种排序？",
                   "search_terms": ["选择排序"]}
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False),
                                   json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text="排序里每次选最小的"), self.context)
        self.assertTrue(run.success)
        self.assertEqual(run.summary.status, "clarify")
        self.assertEqual(run.summary.search_terms, [])

    async def test_clarification_answer_can_supply_quotes(self):
        text = "学习栈"
        clarification = {"question": "你是要学习栈的定义，还是练习入栈出栈顺序？",
                         "answer": "学习 3.1 栈的定义和基本操作，先手推再做题。"}
        inventory = {"spans": [{"role": "condition", "text": "先手推再做题",
                                "quote": "先手推再做题。"}]}
        summary = {"status": "intent", "object": "栈结构", "action": "学习定义和基本操作",
                   "constraints": [{"text": "先手推再做题", "quote": "先手推再做题。"}],
                   "uncovered": [], "question": ""}
        transport = FakeTransport([json.dumps(inventory, ensure_ascii=False),
                                   json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text=text, clarifications=[clarification]), self.context)
        self.assertTrue(run.success)
        self.assertEqual(run.summary.status, "intent")
        payload = json.loads(transport.calls[1][1]["content"])
        self.assertEqual(payload["clarifications"][0]["answer"], clarification["answer"])

    async def test_clarification_quote_outside_answers_fails(self):
        summary = dict(self.summary, constraints=[{"text": "先手推再做题", "quote": "先手推再做题。"}])
        transport = FakeTransport([json.dumps(self.inventory, ensure_ascii=False),
                                   json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text="学习栈", clarifications=[
                {"question": "你是要学习栈的哪一部分？", "answer": "学习栈的定义和基本操作。"}]),
            self.context)
        self.assertFalse(run.success)
        self.assertEqual(run.error.code, "MODEL_GOAL_INVALID")

    async def test_clarify_normalizes_question_and_ignores_irrelevant_fields(self):
        summary = {"status": "clarify", "object": "栈", "action": "学习",
                   "constraints": [{"text": "先学定义", "quote": "先学定义"}],
                   "uncovered": ["先学定义"], "question": "你是要学定义还是练顺序。"}
        # “学习栈”是短且明确的课程目标，走快速路径，只调用一次摘要模型。
        transport = FakeTransport([json.dumps(summary, ensure_ascii=False)])
        run = await GoalUnderstandingAgent(self.settings, transport).understand(
            GoalUnderstandInput(text="学习栈"), self.context)
        self.assertTrue(run.success, run)
        self.assertEqual(run.call_record.model_requests, 1)
        self.assertEqual(run.summary.status, "clarify")
        self.assertTrue(run.summary.question.endswith("？"))
        self.assertNotIn("。？", run.summary.question)
        self.assertEqual((run.summary.action, run.summary.constraints, run.summary.uncovered), ("", [], []))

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
        names = ("GoalCallRecord", "GoalClarification", "GoalConstraint", "GoalInventory", "GoalSpan",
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

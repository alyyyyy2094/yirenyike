"""真实 Agent HTTP 契约，隔离模型传输；不把规则选择当成真实模型证据。"""
import json
import unittest

import httpx
from pydantic import SecretStr

from learning_agent.llm_planning import DeepSeekTransport
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.tool_decision import ToolDecisionAgent, ToolDecisionRequest


class ToolDecisionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests = []
        self.reply = dict(kind="tool", tool="read_learning_evidence", arguments=dict(course_id=10, section_uid="s63"))
        def handle(request):
            self.requests.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(self.reply)}}]})
        self.provider = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        self.addAsyncCleanup(self.provider.aclose)
        config = ModelSettings(api_key=SecretStr("synthetic-key"))
        tooler = ToolDecisionAgent(config, DeepSeekTransport(config, self.provider))
        app = create_app(config, SecretStr("synthetic-service"), tool_agent=tooler)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.payload = dict(context=dict(student_id="fixture:101", trace_id="trace:fixture", step=1),
            question="帮我补一下 BFS", binding=dict(course_id=10, section_uid="s63", node_uids=["bfs"]),
            tools=[dict(name="read_learning_evidence", inputSchema={})], observations=[], actions=[])
        self.headers = {"X-Service-Token": "synthetic-service", "X-Student-ID": "fixture:101"}

    async def test_step_returns_selection_without_sending_identity_or_key_to_model(self):
        response = await self.client.post("/choose-learning-tool", json=self.payload, headers=self.headers)
        self.assertTrue(response.json()["success"])
        messages = json.dumps(self.requests[0]["messages"], ensure_ascii=False)
        self.assertNotIn("fixture:101", messages)
        self.assertNotIn("synthetic-key", messages)
        self.assertEqual(len(self.requests), 1)

    async def test_wrong_service_or_student_never_calls_model(self):
        for headers in ({}, dict(self.headers, **{"X-Student-ID": "other"})):
            response = await self.client.post("/choose-learning-tool", json=self.payload, headers=headers)
            self.assertIn(response.status_code, (401, 403))
        self.assertEqual(self.requests, [])

    async def test_unknown_tool_or_action_fails_without_retry(self):
        for reply in (dict(kind="tool", tool="write_mastery", arguments={}),
                      dict(kind="finish", action_id="invented", summary="跳过验证")):
            self.reply = reply
            response = await self.client.post("/choose-learning-tool", json=self.payload, headers=self.headers)
            self.assertFalse(response.json()["success"])
        self.assertEqual(len(self.requests), 2)

    async def test_final_only_round_accepts_empty_tools_and_rejects_more_tools(self):
        payload = dict(self.payload, context=dict(self.payload["context"], step=4, finalize_only=True), tools=[],
                       actions=[dict(id="checked-probe", kind="probe")])
        response = await self.client.post("/choose-learning-tool", json=payload, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["error"]["code"], "FINALIZATION_REQUIRED")
        self.reply = dict(kind="finish", action_id="checked-probe", summary="先完成检查；正式资源仍待核验。")
        response = await self.client.post("/choose-learning-tool", json=payload, headers=self.headers)
        self.assertTrue(response.json()["success"])
        self.assertEqual(len(self.requests), 2)
        supplied = json.loads(self.requests[-1]["messages"][-1]["content"])
        self.assertTrue(supplied["finalize_only"])
        self.assertEqual(supplied["tools"], [])

    async def test_exported_contract_rejects_client_fields_and_excess_rounds(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            ToolDecisionRequest.model_validate(dict(self.payload, context=dict(self.payload["context"], step=5)))
        with self.assertRaises(ValidationError):
            ToolDecisionRequest.model_validate(dict(self.payload, jwt="not-accepted"))

    async def test_submitted_probe_uses_followup_instructions_without_new_quiz(self):
        payload = dict(self.payload, observations=[dict(tool="submitted_probe", arguments={}, result=dict(correct=False))])
        response = await self.client.post("/choose-learning-tool", json=payload, headers=self.headers)
        self.assertTrue(response.json()["success"])
        system = self.requests[-1]["messages"][0]["content"]
        self.assertIn("学生已提交不计分检查", system)
        self.assertNotIn("simulate_example", system)
        user = json.loads(self.requests[-1]["messages"][-1]["content"])
        self.assertIs(user["observations"][0]["result"]["correct"], False)

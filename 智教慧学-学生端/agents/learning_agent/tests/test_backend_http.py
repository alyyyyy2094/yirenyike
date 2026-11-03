"""事实读取的身份、预算与失败边界；不连接业务服务。"""
from dataclasses import replace
import unittest

import httpx
from pydantic import SecretStr

from learning_agent.adapters.backend_http import HttpBackendReadPort
from learning_agent.adapters.planning import PlanningInputAdapter
from learning_agent.execution import ExecutionBudget
from learning_agent.shared import CallBudget, RoleRejected
from test_input_adapter import fixture


class BackendHttpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.goal, self.context, rows = fixture()
        self.rows = rows.model_dump()
        self.rows.update(based_on=None, binding=None, metadata=[])
        self.rows["history"].update(coverage="submissions_only", help_history_complete=False)
        self.payload = dict(schema_version="learning-source.v0.1", adoption_ready=False, rows=self.rows)
        self.budget = ExecutionBudget(self.context)

    async def read(self, *, payload=None, status=200, error=None, context=None, token="test-only-jwt", base="http://127.0.0.1:8006"):
        self.requests = []
        def respond(request):
            self.requests.append(request)
            if error:
                raise error
            return httpx.Response(status, json=self.payload if payload is None else payload)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await HttpBackendReadPort(base, SecretStr(token), self.budget, client).read(context or self.context)

    async def test_jwt_identity_and_only_course_parameter(self):
        rows = await self.read()
        request = self.requests[0]
        self.assertEqual(dict(request.url.params), {"course_id": "10"})
        self.assertEqual(request.headers["authorization"], "Bearer test-only-jwt")
        self.assertEqual(request.url.path, "/api/learning/agent-facts")
        self.assertEqual(self.budget.usage.tool_calls, 1)
        result = PlanningInputAdapter().adapt(self.goal, self.context, rows)
        self.assertEqual(result.status, "blocked")
        self.assertIn("VERSIONS_UNAVAILABLE", {item.code for item in result.gaps})
        self.assertIsNone(result.planning_input)

    async def test_wrong_account_or_course_rejected(self):
        for field, value in (("student_id", 102), ("course_id", 99)):
            with self.subTest(field=field):
                self.budget = ExecutionBudget(self.context)
                self.rows["history"][field] = value
                with self.assertRaises(RoleRejected) as caught:
                    # 课程也必须与响应课程一致；适配器再核验完整历史范围。
                    if field == "course_id":
                        self.rows["course"]["course_id"] = value
                    await self.read()
                self.assertEqual(caught.exception.code, "SCOPE_DENIED")
                self.rows["history"][field] = 101 if field == "student_id" else 10

    async def test_failures_do_not_become_empty_history_or_retry(self):
        for status in (401, 403, 404, 500, 302):
            with self.subTest(status=status):
                self.budget = ExecutionBudget(self.context)
                with self.assertRaises(RoleRejected) as caught:
                    await self.read(status=status)
                self.assertEqual(caught.exception.code, "SOURCE_UNAVAILABLE")
                self.assertEqual(len(self.requests), 1)
                self.assertEqual(self.budget.usage.tool_calls, 1)
        with self.assertRaises(RoleRejected) as caught:
            self.budget = ExecutionBudget(self.context)
            await self.read(error=httpx.ConnectError("test-only-jwt must not leak"))
        self.assertNotIn("test-only-jwt", str(caught.exception))

    async def test_unversioned_endpoint_cannot_smuggle_adoption_metadata(self):
        for change in (dict(adoption_ready=True), dict(schema_version="foreign"), dict(rows={}),
                       dict(rows={**self.rows, "based_on": fixture()[2].based_on.model_dump()}),
                       dict(rows={**self.rows, "metadata": [fixture()[2].metadata[0].model_dump()]})):
            with self.subTest(change=list(change)):
                self.budget = ExecutionBudget(self.context)
                with self.assertRaises(RoleRejected):
                    await self.read(payload={**self.payload, **change})

    async def test_invalid_config_and_zero_budget_do_not_request(self):
        for options in (dict(token=""), dict(base="http://remote.invalid"), dict(base="https://user:secret@host.invalid")):
            with self.assertRaises(RoleRejected) as caught:
                await self.read(**options)
            self.assertEqual(caught.exception.code, "SOURCE_CONFIG_INVALID")
            self.assertEqual(self.requests, [])
        context = replace(self.context, budget=CallBudget(model_requests=1, tool_calls=0))
        self.budget = ExecutionBudget(context)
        with self.assertRaises(RoleRejected) as caught:
            await self.read(context=context)
        self.assertEqual(caught.exception.code, "BUDGET_EXCEEDED")
        self.assertEqual(self.requests, [])

    async def test_tool_budget_is_shared_and_context_bound(self):
        context = replace(self.context, budget=CallBudget(model_requests=1, tool_calls=1))
        self.budget = ExecutionBudget(context)
        await self.read(context=context)
        with self.assertRaises(RoleRejected) as caught:
            await self.read(context=context)
        self.assertEqual(caught.exception.code, "BUDGET_EXCEEDED")
        self.assertEqual(self.requests, [])
        with self.assertRaises(RoleRejected):
            await self.read(context=replace(context, trace_id="different-trace"))

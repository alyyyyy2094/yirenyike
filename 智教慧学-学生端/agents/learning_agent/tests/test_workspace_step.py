import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr, ValidationError

from learning_agent.llm_planning import Completion
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.workspace_step import WorkspaceStepInput, decide_workspace_step


class WorkspaceStepTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.payload = dict(student_id="101", role="tutoring", messages=["请核对 BFS"], tools=["trace"], observations=[])
        self.settings = ModelSettings(api_key=SecretStr("fixture-model"))

    async def test_model_has_no_account_identifier_and_cannot_return_business_action(self):
        inputs = WorkspaceStepInput.model_validate(self.payload)
        fake = AsyncMock()
        fake.complete.return_value = Completion('{"action":"clarify","reply":"请贴一处中间状态"}', 20, 6)
        result = await decide_workspace_step(self.settings, inputs, fake)
        self.assertEqual((result["decision"]["action"], result["completion_tokens"]), ("clarify", 6))
        self.assertNotIn("student_id", fake.complete.await_args.args[0][1]["content"])
        fake.complete.return_value = Completion('{"action":"submit","args":{"answer":"A"}}', 20, 7)
        with self.assertRaises(ValidationError):
            await decide_workspace_step(self.settings, inputs, fake)

    async def test_delegation_rejects_wrong_service_or_student_before_model(self):
        app = create_app(self.settings, SecretStr("fixture-service"))
        with patch("learning_agent.service.decide_workspace_step", new=AsyncMock(
            return_value={"decision": {"action": "clarify"}})) as delegate:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                for token, student, expected in (("wrong", "101", 401), ("fixture-service", "102", 403),
                                                 ("fixture-service", "101", 200)):
                    response = await client.post("/workspace/step", json=self.payload,
                        headers={"X-Service-Token": token, "X-Student-ID": student})
                    self.assertEqual(response.status_code, expected)
            self.assertEqual(delegate.await_count, 1)

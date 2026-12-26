"""教学应用异常响应：仅在收到模型响应后透传已证实用量，非法值省略。"""
import json
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.visual_apps import InvalidVisualResponse


MAX_TOKENS = 2**53 - 1


class VisualInvalidUsageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = ModelSettings(api_key=SecretStr("test"))
        app = create_app(settings, SecretStr("secret"))
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Service-Token": "secret", "X-Student-ID": "42"},
        )
        self.addAsyncCleanup(self.client.aclose)
        self.body = dict(student_id="42", instruction="共享栈演示")

    async def invalid_plan(self, content="{}", prompt_tokens=17, completion_tokens=9):
        completion = SimpleNamespace(
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete", return_value=completion):
            return await self.client.post("/visual-apps/plan", json=self.body)

    async def test_invalid_output_exposes_known_usage_headers(self):
        response = await self.invalid_plan(
            content=json.dumps({"raw": "模型原文哨兵-不得外泄"}),
            prompt_tokens=17,
            completion_tokens=9,
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
        self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), "17")
        self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), "9")
        self.assertEqual(response.json()["detail"], "教学应用模型输出不符合协议")
        self.assertNotIn("模型原文哨兵-不得外泄", response.text)
        self.assertNotIn("模型原文哨兵-不得外泄", str(response.headers))

    async def test_invalid_output_headers_are_independent_and_strict(self):
        cases = [
            ((None, 20), (None, "20")),
            ((12, None), ("12", None)),
            ((0, 0), ("0", "0")),
            ((True, 5), (None, "5")),
            ((-1, 5), (None, "5")),
            ((1.5, 5), (None, "5")),
            (("12", 5), (None, "5")),
            ((MAX_TOKENS + 1, 5), (None, "5")),
            ((MAX_TOKENS, MAX_TOKENS), (str(MAX_TOKENS), str(MAX_TOKENS))),
        ]
        for (prompt, completion), (prompt_header, completion_header) in cases:
            with self.subTest(prompt=prompt, completion=completion):
                response = await self.invalid_plan(
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                )
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
                self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), prompt_header)
                self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), completion_header)

    async def test_transport_error_does_not_expose_usage_headers(self):
        with patch(
            "learning_agent.visual_apps.DeepSeekTransport.complete",
            side_effect=ValueError("上游连接哨兵"),
        ):
            response = await self.client.post("/visual-apps/plan", json=self.body)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("X-Visual-Error", response.headers)
        self.assertNotIn("X-Visual-Prompt-Tokens", response.headers)
        self.assertNotIn("X-Visual-Completion-Tokens", response.headers)
        self.assertNotIn("上游连接哨兵", response.text)

    async def test_model_failures_keep_only_verified_counts(self):
        sentinel = "上游私密正文"
        cases = [
            (httpx.ReadTimeout(sentinel), "MODEL_TIMEOUT", None, None),
            (httpx.ConnectError(sentinel), "MODEL_UNAVAILABLE", None, None),
            (httpx.Response(429, json={"error": sentinel, "usage": {"prompt_tokens": 6}}),
             "MODEL_HTTP_429", None, None),
            (httpx.Response(200, json={"choices": [{"finish_reason": "length"}],
                                       "usage": {"prompt_tokens": 17, "completion_tokens": 9}}),
             "MODEL_INCOMPLETE", "17", "9"),
            (httpx.Response(200, json={"choices": [], "usage": {"prompt_tokens": True,
                                                                  "completion_tokens": 0}}),
             "MODEL_RESPONSE_INVALID", None, "0"),
            (httpx.Response(200, json={"choices": [{"finish_reason": "stop",
                                                    "message": {"content": ""}}],
                                       "usage": {"prompt_tokens": MAX_TOKENS + 1}}),
             "MODEL_EMPTY_OUTPUT", None, None),
        ]
        for outcome, category, prompt, completion in cases:
            def handle(request):
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as upstream:
                with self.subTest(category=category), self.assertLogs(level="WARNING") as logs, patch(
                    "learning_agent.llm_planning.SharedModelClient.get", return_value=upstream
                ):
                    response = await self.client.post("/visual-apps/plan", json=self.body)
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.headers.get("X-Visual-Failure"), category)
                    self.assertEqual(response.headers.get("X-Visual-Timeout-Stage"),
                                     "read" if isinstance(outcome, httpx.ReadTimeout) else None)
                    self.assertNotIn("X-Visual-Error", response.headers)
                    self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), prompt)
                    self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), completion)
                    self.assertNotIn(sentinel, str(logs.output) + response.text + str(response.headers))

    async def test_untrusted_error_code_is_redacted(self):
        from learning_agent.shared import RoleRejected
        with self.assertLogs(level="WARNING") as logs, patch(
            "learning_agent.visual_apps.DeepSeekTransport.complete",
            side_effect=RoleRejected("MODEL_HTTP_401-private", "private"),
        ):
            response = await self.client.post("/visual-apps/plan", json=self.body)
        self.assertEqual(response.headers.get("X-Visual-Failure"), "UNCLASSIFIED")
        self.assertNotIn("private", str(logs.output) + response.text + str(response.headers))

    async def test_success_does_not_expose_usage_headers(self):
        slot = dict(
            id="s1", section_id="main", delivery="canvas", form="操作实验",
            required_actions=["入栈"], acceptance=[dict(id="limit", check="栈满时不写入")],
            evidence_refs=[], state_schema="demo.v1", risk="low",
        )
        intent = dict(
            goal="共享存储", required=["相向增长"], excluded=["固定分区"],
            data_policy="illustrative", givens=[], convention="下标从零开始",
            assumptions=[], supersedes=[],
        )
        output = dict(intent=intent, plan=dict(needed=True, dominance="ui", slots=[slot]))
        completion = SimpleNamespace(
            content=json.dumps(output),
            prompt_tokens=10,
            completion_tokens=20,
        )
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete", return_value=completion):
            response = await self.client.post("/visual-apps/plan", json=self.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["usage"],
            {"prompt_tokens": 10, "completion_tokens": 20},
        )
        for header in ("X-Visual-Error", "X-Visual-Prompt-Tokens", "X-Visual-Completion-Tokens"):
            self.assertNotIn(header, response.headers)

    async def test_legacy_no_argument_exception_still_constructible(self):
        error = InvalidVisualResponse()
        self.assertIsInstance(error, ValueError)
        self.assertIsNone(error.prompt_tokens)
        self.assertIsNone(error.completion_tokens)
        self.assertEqual(InvalidVisualResponse("schema").code, "schema")

    async def test_invalid_output_log_contains_only_fixed_category(self):
        sentinel = "模型原文哨兵-日志"
        logger = logging.getLogger("learning_agent.access")
        with self.assertLogs(logger, level="WARNING") as captured:
            response = await self.invalid_plan(
                content=json.dumps({"raw": sentinel}),
                prompt_tokens=1234,
                completion_tokens=5678,
            )
        self.assertEqual(response.status_code, 503)
        joined = "\n".join(captured.output)
        self.assertIn("visual_invalid_output phase=plan category=schema", joined)
        self.assertNotIn(sentinel, joined)
        self.assertNotIn("1234", joined)
        self.assertNotIn("5678", joined)


if __name__ == "__main__":
    unittest.main()

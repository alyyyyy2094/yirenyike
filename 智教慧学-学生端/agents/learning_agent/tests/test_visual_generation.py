import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr

from learning_agent.llm_planning import Completion
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.visual_generation import (
    VisualGenerateInput,
    VisualPlanInput,
    run_visual_generate,
    run_visual_plan,
)

ANSWER = "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。"
PLAN = {
    "needed": True,
    "kind": "interaction",
    "title": "用 ababa 推 next 数组",
    "anchor_quote": "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。",
    "parameters": {"pattern": "ababa", "i": 4},
    "brief": "展示 next 数组的推导",
    "illustrative": False,
    "reason": "步骤适合互动",
}
GENERATED = {
    "title": "动手试试：用 ababa 推 next 数组",
    "anchor_quote": "看 i=4：ababa 的前缀 aba 和后缀 aba 相等，长度 3，所以 next[4]=3。",
    "height": 360,
    "html": "<style>.row{display:flex}</style><div class='row'>ababa</div><script>document.title='ok'</script>",
    "parameters": {"pattern": "ababa", "i": 4},
    "illustrative": False,
    "claims": ["next[4]=3"],
}


class VisualGenerationRunTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("fixture-model"))

    async def test_plan_parses_json_and_records_usage_without_student_id(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps(PLAN, ensure_ascii=False), 21, 9)
        payload = VisualPlanInput(student_id="101", answer_text=ANSWER, user_message="解释 next")
        result = await run_visual_plan(self.settings, payload, transport=fake)
        self.assertTrue(result["needed"])
        self.assertEqual(result["usage"], {"prompt_tokens": 21, "completion_tokens": 9})
        sent = fake.complete.await_args.kwargs
        self.assertEqual(sent["retries"], 0)
        self.assertIs(sent["thinking"], True)
        self.assertNotIn("101", fake.complete.await_args.args[0][1]["content"])

    async def test_plan_accepts_structured_steps_and_rejects_flow_without_steps(self):
        flow_plan = {
            **PLAN,
            "kind": "flowchart",
            "presentation": "steps",
            "title": "KMP 流程",
            "steps": [
                {"title": "初始化", "detail": "", "substeps": [
                    {"detail": "设置 next[0] = -1"},
                    {"detail": "设置 i = 0，j = -1"},
                ]},
                {"title": "比较", "detail": "比较当前字符", "state": ["i=4", "j=2"], "branch": "相等 → 前进"},
                {"title": "回退", "detail": "失配时 j 回到 next[j]"},
            ],
        }
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps(flow_plan, ensure_ascii=False), 10, 10)
        payload = VisualPlanInput(student_id="101", answer_text=ANSWER, user_message="画流程图", feedback="补全步骤")
        result = await run_visual_plan(self.settings, payload, transport=fake)
        self.assertEqual(result["presentation"], "steps")
        self.assertEqual(len(result["steps"]), 3)
        self.assertEqual(len(result["steps"][0]["substeps"]), 2)
        self.assertIn("上次失败原因", fake.complete.await_args.args[0][1]["content"])

        canvas_flow = {**flow_plan, "presentation": "canvas", "steps": []}
        fake.complete.return_value = Completion(json.dumps(canvas_flow, ensure_ascii=False), 1, 1)
        with self.assertRaises(ValueError):
            await run_visual_plan(self.settings, VisualPlanInput(student_id="101", answer_text=ANSWER), transport=fake)

    async def test_generate_rejects_document_tags_and_oversized_html(self):
        base = VisualGenerateInput(student_id="101", answer_text=ANSWER)
        bad_doc = dict(GENERATED, html="<!doctype html><div>x</div>")
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps(bad_doc, ensure_ascii=False), 1, 1)
        with self.assertRaises(ValueError):
            await run_visual_generate(self.settings, base, transport=fake)
        oversized = dict(GENERATED, html="<div>" + ("a" * 25000) + "</div>")
        fake.complete.return_value = Completion(json.dumps(oversized, ensure_ascii=False), 1, 1)
        with self.assertRaises(ValueError):
            await run_visual_generate(self.settings, base, transport=fake)

    async def test_generate_returns_valid_fragment(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps(GENERATED, ensure_ascii=False), 100, 80)
        result = await run_visual_generate(
            self.settings, VisualGenerateInput(student_id="101", answer_text=ANSWER), transport=fake,
        )
        self.assertEqual(result["title"], GENERATED["title"])
        self.assertEqual(result["usage"]["completion_tokens"], 80)
        self.assertEqual(fake.complete.await_args.kwargs["max_tokens"], 24576)
        self.assertIs(fake.complete.await_args.kwargs["thinking"], True)

    async def test_generate_tolerates_optional_type_and_rejects_other_extra_keys(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(
            json.dumps({**GENERATED, "type": "json_object"}, ensure_ascii=False), 10, 10,
        )
        result = await run_visual_generate(
            self.settings, VisualGenerateInput(student_id="101", answer_text=ANSWER), transport=fake,
        )
        self.assertEqual(result["title"], GENERATED["title"])
        fake.complete.return_value = Completion(
            json.dumps({**GENERATED, "unexpected": 1}, ensure_ascii=False), 10, 10,
        )
        with self.assertRaises(ValueError):
            await run_visual_generate(
                self.settings, VisualGenerateInput(student_id="101", answer_text=ANSWER), transport=fake,
            )


class VisualServiceEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = ModelSettings(api_key=SecretStr("test-key"), visual_rate_limit_per_minute=1)
        self.app = create_app(settings, SecretStr("test-service"))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://test")
        self.headers = {"X-Service-Token": "test-service", "X-Student-ID": "101"}
        self.body = {
            "student_id": "101",
            "user_message": "解释 next",
            "answer_text": ANSWER,
            "mode": "auto",
        }

    async def asyncTearDown(self):
        await self.client.aclose()

    async def test_visual_plan_requires_service_and_matching_student(self):
        call = await self.client.post("/visuals/plan", json=self.body)
        self.assertEqual(call.status_code, 401)
        wrong = await self.client.post("/visuals/plan", json=self.body,
            headers={**self.headers, "X-Student-ID": "999"})
        self.assertEqual(wrong.status_code, 403)

    async def test_visual_plan_uses_separate_rate_limit(self):
        async def fake_plan(settings, payload, *, transport=None):
            return {**PLAN, "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
        with patch("learning_agent.service.run_visual_plan", fake_plan):
            first = await self.client.post("/visuals/plan", json=self.body, headers=self.headers)
            second = await self.client.post("/visuals/plan", json=self.body, headers=self.headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.status_code, 429)

    async def test_visual_generate_endpoint_returns_valid_result(self):
        async def fake_generate(settings, payload, *, transport=None):
            return {**GENERATED, "usage": {"prompt_tokens": 2, "completion_tokens": 3}}
        with patch("learning_agent.service.run_visual_generate", fake_generate):
            result = await self.client.post("/visuals/generate", json=dict(self.body, mode="explicit"),
                                            headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["title"], GENERATED["title"])


if __name__ == "__main__":
    unittest.main()

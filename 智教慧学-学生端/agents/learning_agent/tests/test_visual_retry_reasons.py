"""教学应用无效输出分类头：仅向内部链路转发固定枚举并保持原响应约束。"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr

from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.visual_apps import InvalidVisualResponse, PLAN_CHECK_CONTRACT_DETAILS

SENTINEL = "模型原文哨兵-不得外泄"
SLOT = dict(
    id="s1", section_id="main", delivery="canvas", form="操作实验",
    required_actions=["入栈"], acceptance=[dict(id="limit", check="栈满时不写入")],
    evidence_refs=[], state_schema="demo.v1", risk="high",
)
INTENT = dict(
    goal="共享存储", required=["相向增长"], excluded=["固定分区"],
    data_policy="illustrative", givens=[], convention="下标从零开始",
    assumptions=[], supersedes=[],
)


class VisualRetryReasonTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = ModelSettings(api_key=SecretStr("test"))
        app = create_app(settings, SecretStr("secret"))
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Service-Token": "secret", "X-Student-ID": "42"},
        )
        self.addAsyncCleanup(self.client.aclose)
        self.base = dict(student_id="42", instruction="共享栈演示")

    async def post_completion(self, phase, body, content, *, prompt_tokens=17, completion_tokens=9):
        completion = SimpleNamespace(
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete", return_value=completion):
            return await self.client.post("/visual-apps/" + phase, json=body)

    async def test_plan_clarification_states_and_retry_prompt(self):
        for needed, slots, clarification, status in (
            (True, [SLOT], "", 200),
            (True, [SLOT], "无需澄清，条件完整。", 503),
            (False, [], "共享空间的容量是多少？", 200),
            (False, [], "", 200),
            (False, [SLOT], "", 503),
        ):
            plan = dict(needed=needed, dominance="ui", slots=slots, clarification=clarification)
            completion = SimpleNamespace(content=json.dumps(dict(intent=INTENT, plan=plan)),
                                         prompt_tokens=17, completion_tokens=9)
            with self.subTest(needed=needed, clarification=clarification), patch(
                "learning_agent.visual_apps.DeepSeekTransport.complete", return_value=completion
            ) as complete:
                body = dict(self.base, issues=["重新核对规划"]) if not needed else self.base
                response = await self.client.post("/visual-apps/plan", json=body)
                self.assertEqual(response.status_code, status)
                prompt = complete.call_args.args[0][0]["content"]
                self.assertIn('生成应用时 needed=true、slots 非空、clarification=""', prompt)
                self.assertIn("clarification 只写一个待回答的问题", prompt)
                self.assertNotIn("数组无内容用 []，不可填空字符串或 null", prompt)
                if status == 503:
                    self.assertEqual(response.headers["X-Visual-Reason"], "contract")

    async def test_all_fixed_classifications_are_forwarded_with_usage(self):
        tests_body = dict(
            **self.base, slot=SLOT, plan_hash="hash", intent=INTENT,
            artifact=dict(title="实验", html='<button id="op">执行</button>'),
        )
        mixed_body = dict(
            tests_body,
            artifact=dict(
                title="操作",
                html='<button id="op">执行</button>',
                snapshot_fields={"result": dict(kind="mixed", meaning="操作返回值", nullable=True)},
            ),
        )
        plan_check_output = dict(findings=[dict(
            id="limit", status="pass", reason="独立演算",
            sequence=dict(initial=[1], steps=[dict(op="remove", end="left", value=1)],
                          result=1, items=[]),
        )])
        plan_output = dict(
            intent=INTENT,
            plan=dict(needed=True, dominance="ui", slots=[], clarification=""),
        )
        cases = [
            ("tests", tests_body, f"{SENTINEL} 非 JSON", "json_object"),
            ("tests", tests_body, json.dumps({"cases": []}), "schema"),
            ("plan_check", dict(**self.base, slot=SLOT, intent=INTENT),
             json.dumps(plan_check_output), "sequence_schema"),
            ("tests", mixed_body, json.dumps(dict(cases=[dict(
                name="混合", steps=[dict(action="click", selector="#op")],
                expected={"result": SENTINEL},
            )])), "undeclared_text"),
            ("plan", self.base, json.dumps(plan_output), "contract"),
        ]
        for phase, body, content, reason in cases:
            with self.subTest(reason=reason):
                with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                    response = await self.post_completion(phase, body, content)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
                self.assertEqual(response.headers.get("X-Visual-Reason"), reason)
                self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), "17")
                self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), "9")
                self.assertEqual(response.json()["detail"], "教学应用模型输出不符合协议")
                joined = "\n".join(logs.output)
                self.assertIn(f"visual_invalid_output phase={phase} category={reason}", joined)
                self.assertNotIn(SENTINEL, response.text)
                self.assertNotIn(SENTINEL, str(response.headers))
                self.assertNotIn(SENTINEL, joined)

    async def test_unknown_or_malformed_reason_is_not_forwarded_or_logged(self):
        codes = ["", " Schema", "schema ", "future_reason", SENTINEL, "schema" + "x" * 100]
        for code in codes:
            with self.subTest(code=code):
                error = InvalidVisualResponse(code, prompt_tokens=5, completion_tokens=6)
                with patch("learning_agent.service.visual_apps.run_app",
                           new=AsyncMock(side_effect=error)):
                    with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                        response = await self.client.post("/visual-apps/tests", json=self.base)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
                self.assertNotIn("X-Visual-Reason", response.headers)
                self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), "5")
                self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), "6")
                joined = "\n".join(logs.output)
                self.assertIn("category=unknown", joined)
                self.assertNotIn(SENTINEL, response.text)
                self.assertNotIn(SENTINEL, str(response.headers))
                self.assertNotIn(SENTINEL, joined)
                if code:
                    self.assertNotIn(code, response.text)
                    self.assertNotIn(code, joined)

    async def test_plan_check_contract_subcategories_forwarded_safely(self):
        cases = {
            "plan_check_ids": [dict(id="other", status="pass", reason=SENTINEL)],
            "plan_check_continuation": [dict(id="limit", status="pass", reason=SENTINEL,
                                             continues_from="limit")],
            "plan_check_correction": [dict(id="limit", status="fail", reason=SENTINEL,
                                           correction="")],
        }
        body = dict(self.base, slot=SLOT, intent=INTENT)
        for detail, findings in cases.items():
            with self.subTest(detail=detail):
                with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                    response = await self.post_completion(
                        "plan_check", body, json.dumps({"findings": findings}))
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
                self.assertEqual(response.headers.get("X-Visual-Reason"), "contract")
                self.assertEqual(response.headers.get("X-Visual-Contract"), detail)
                self.assertEqual(response.json()["detail"], "教学应用模型输出不符合协议")
                joined = "\n".join(logs.output)
                self.assertIn(f"contract={detail}", joined)
                self.assertNotIn(SENTINEL, response.text)
                self.assertNotIn(SENTINEL, str(response.headers))
                self.assertNotIn(SENTINEL, joined)

    async def test_malformed_contract_detail_is_not_forwarded_or_logged(self):
        for detail in ("future_detail", SENTINEL, "plan_check_ids ", "plan_check_ids" + "x" * 40):
            with self.subTest(detail=detail):
                error = InvalidVisualResponse("contract", contract_detail=detail)
                with patch("learning_agent.service.visual_apps.run_app",
                           new=AsyncMock(side_effect=error)):
                    response = await self.client.post("/visual-apps/plan_check", json=self.base)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.headers.get("X-Visual-Reason"), "contract")
                self.assertNotIn("X-Visual-Contract", response.headers)
                self.assertNotIn(detail, response.text)

    async def test_default_invalid_response_keeps_legacy_shape_without_reason(self):
        with patch("learning_agent.service.visual_apps.run_app",
                   new=AsyncMock(side_effect=InvalidVisualResponse())):
            with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                response = await self.client.post("/visual-apps/tests", json=self.base)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
        self.assertNotIn("X-Visual-Reason", response.headers)
        self.assertNotIn("X-Visual-Prompt-Tokens", response.headers)
        self.assertNotIn("X-Visual-Completion-Tokens", response.headers)
        self.assertIn("category=unknown", "\n".join(logs.output))

    async def test_transport_and_success_responses_have_no_reason_header(self):
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete",
                   side_effect=ValueError("上游连接哨兵")):
            failed = await self.client.post("/visual-apps/tests", json=self.base)
        self.assertEqual(failed.status_code, 503)
        for header in ("X-Visual-Error", "X-Visual-Reason",
                       "X-Visual-Prompt-Tokens", "X-Visual-Completion-Tokens"):
            self.assertNotIn(header, failed.headers)
        self.assertNotIn("上游连接哨兵", failed.text)

        output = dict(intent=INTENT, plan=dict(needed=True, dominance="ui", slots=[SLOT]))
        ok = await self.post_completion("plan", self.base, json.dumps(output), prompt_tokens=10, completion_tokens=20)
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["usage"], {"prompt_tokens": 10, "completion_tokens": 20})
        for header in ("X-Visual-Error", "X-Visual-Reason",
                       "X-Visual-Prompt-Tokens", "X-Visual-Completion-Tokens"):
            self.assertNotIn(header, ok.headers)


if __name__ == "__main__":
    unittest.main()

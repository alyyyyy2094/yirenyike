"""嵌套快照字段形状与独立复算契约：合成样本覆盖生成、测试、参考与修复。"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from learning_agent.service import create_app
from learning_agent.settings import ModelSettings

SENTINEL = "私有说明哨兵-do-not-leak"
SLOT = dict(
    id="s1", section_id="main", delivery="canvas", form="合成操作实验",
    required_actions=["搬运"], acceptance=[dict(id="prompt", check="搬运顺序一致")],
    evidence_refs=[], state_schema="demo.v1", risk="high",
)
INTENT = dict(
    goal="合成双栈搬运演示", required=["两步搬运"], excluded=["共享数组"],
    data_policy="illustrative", givens=[], convention="下标从零开始",
    assumptions=[], supersedes=[],
)
TRANSFER_FIELDS = {
    "transfer_log": {
        "kind": "array", "item_kind": "object", "meaning": "搬运步骤",
        "fields": {
            "from": {"kind": "string"},
            "to": {"kind": "string"},
            "value": {"kind": "number", "nullable": True},
            "status": {"kind": "string"},
        },
    },
    "front": {"kind": "array", "item_kind": "number", "meaning": "队首"},
    "back": {"kind": "array", "item_kind": "number", "meaning": "队尾"},
    "front_size": {"kind": "number", "meaning": "队首容量"},
    "back_size": {"kind": "number", "meaning": "队尾容量"},
}
HTML = '<button id="go">执行一次合成操作并更新结果显示</button>'


def product(fields):
    return {"title": "合成双栈搬运", "snapshot_fields": fields, "html": HTML}


def step():
    return dict(action="click", selector="#go")


class VisualObjectFieldTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        settings = ModelSettings(api_key=SecretStr("test"), visual_rate_limit_per_minute=200)
        app = create_app(settings, SecretStr("secret"))
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Service-Token": "secret", "X-Student-ID": "42"},
        )
        self.addAsyncCleanup(self.client.aclose)
        self.base = dict(
            student_id="42", instruction="合成双栈搬运演示",
            slot=SLOT, plan_hash="hash", intent=INTENT,
        )
        self.prompt = ""
        self.sent = {}

    async def call(self, phase, output, *, body, code=200, prompt_tokens=10, completion_tokens=5):
        completion = SimpleNamespace(
            content=json.dumps(output, ensure_ascii=False),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete", return_value=completion) as model:
            response = await self.client.post("/visual-apps/" + phase, json=body)
            if model.called:
                self.prompt = model.call_args.args[0][0]["content"]
                self.sent = json.loads(model.call_args.args[0][1]["content"])
            self.assertEqual(response.status_code, code, response.text)
            return response

    async def compose(self, fields):
        response = await self.call("compose", product(fields), body=self.base)
        return response.json()

    def assert_contract_error(self, response, reason):
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers.get("X-Visual-Error"), "invalid_output")
        self.assertEqual(response.headers.get("X-Visual-Reason"), reason)

    async def test_two_stack_transfer_object_array_shape_roundtrip(self):
        artifact = await self.compose(TRANSFER_FIELDS)
        nested = artifact["snapshot_fields"]["transfer_log"]["fields"]
        self.assertEqual(nested, {
            "from": {"kind": "string"}, "to": {"kind": "string"},
            "value": {"kind": "number", "nullable": True},
            "status": {"kind": "string"},
        })
        self.assertIn("只写键名、类型和可空性", self.prompt)
        self.assertIn("缺键或多键", self.prompt)
        tests_body = dict(self.base, artifact=artifact)
        valid = dict(cases=[
            dict(name="空数组与空洞", steps=[step()], expected=dict(transfer_log=[])),
            dict(name="两步搬运", steps=[step()], expected=dict(transfer_log=[
                dict(**{"from": "in", "to": "out"}, value=1, status="moved"),
                dict(**{"from": "in", "to": "out"}, value=None, status="empty"),
            ])),
        ])
        await self.call("tests", valid, body=tests_body)
        self.assertIn("恰好包含所列全部键", self.prompt)
        self.assertIn("未声明 fields 时保持原有完整深度断言", self.prompt)

        invalid = [
            dict(transfer_log=[dict(**{"from": "in", "to": "out"}, value=1)]),
            dict(transfer_log=[dict(**{"from": "in", "to": "out"}, value=1,
                                    status="moved", step="move")]),
            dict(transfer_log=[dict(**{"from": "in", "to": "out"}, value=True, status="moved")]),
            dict(transfer_log=[dict(**{"from": "in", "to": "out"}, value=1, status=None)]),
            dict(transfer_log=["not-object"]),
        ]
        for expected in invalid:
            with self.subTest(expected=expected):
                response = await self.call(
                    "tests", dict(cases=[dict(name="形状错误", steps=[step()], expected=expected)]),
                    body=tests_body, code=503,
                )
                self.assert_contract_error(response, "contract")

    async def test_non_stack_nested_shape_and_depth_limit(self):
        inventory_fields = {
            "inventory": {
                "kind": "object", "meaning": "库存记录",
                "fields": {
                    "items": {
                        "kind": "array", "item_kind": "object",
                        "fields": {
                            "sku": {"kind": "string"},
                            "qty": {"kind": "number"},
                            "tags": {"kind": "array", "item_kind": "string", "nullable": True},
                            "meta": {
                                "kind": "object",
                                "fields": {"slot": {"kind": "string"}, "locked": {"kind": "boolean", "nullable": True}},
                            },
                        },
                    },
                    "total": {"kind": "number"},
                },
            },
            "phase": {"kind": "string", "meaning": "当前阶段", "labels": {"count": "计数中", "done": "完成"}},
        }
        artifact = await self.compose(inventory_fields)
        tests_body = dict(self.base, artifact=artifact)
        valid = dict(cases=[
            dict(name="空库存", steps=[step()], expected=dict(
                inventory=dict(items=[], total=0), phase="done")),
            dict(name="两层库存", steps=[step()], expected=dict(
                inventory=dict(items=[
                    dict(sku="A", qty=0, tags=None, meta=dict(slot="s1", locked=None)),
                    dict(sku="B", qty=2, tags=["x"], meta=dict(slot="s2", locked=True)),
                ], total=2),
                phase="count")),
        ])
        await self.call("tests", valid, body=tests_body)
        bad_cases = [
            dict(inventory=dict(items=[dict(sku="A", qty=1, tags=None, meta=dict(slot="s1"))], total=1),
                 phase="done"),
            dict(inventory=dict(items=[dict(sku="A", qty=1, tags=None,
                                            meta=dict(slot="s1", locked=True, extra="x"))], total=1),
                 phase="done"),
            dict(inventory=dict(items=[dict(sku="A", qty=True, tags=None,
                                            meta=dict(slot="s1", locked=True))], total=1),
                 phase="done"),
            dict(inventory=dict(items=[dict(sku="A", qty=1, tags=["x", 1],
                                            meta=dict(slot="s1", locked=True))], total=1),
                 phase="done"),
            dict(inventory=dict(items=[], total=0), phase="完成"),
        ]
        for expected in bad_cases:
            with self.subTest(expected=expected):
                response = await self.call(
                    "tests", dict(cases=[dict(name="库存错误", steps=[step()], expected=expected)]),
                    body=tests_body, code=503,
                )
                self.assert_contract_error(response, "contract")

        deep = {"box": {"kind": "object", "meaning": "嵌套", "fields": {
            "a": {"kind": "object", "fields": {"b": {"kind": "object", "fields": {
                "c": {"kind": "object", "fields": {"d": {"kind": "string"}}}}}}},
        }}}
        response = await self.call("compose", product(deep), body=self.base, code=503)
        self.assert_contract_error(response, "schema")

    async def test_shape_declaration_limits_and_reserved_keys(self):
        invalid_fields = {
            "reserved": {"records": {"kind": "object", "meaning": "记录",
                                     "fields": {"constructor": {"kind": "string"}}}},
            "long_key": {"records": {"kind": "object", "meaning": "记录",
                                     "fields": {"a" + "b" * 32: {"kind": "string"}}}},
            "bad_pattern": {"records": {"kind": "object", "meaning": "记录",
                                        "fields": {"bad-key": {"kind": "string"}}}},
            "too_many": {"records": {"kind": "object", "meaning": "记录",
                                     "fields": {f"k{i}": {"kind": "number"} for i in range(17)}}},
            "total_nodes": {
                f"log{i}": {"kind": "object", "meaning": "记录",
                            "fields": {f"k{j}": {"kind": "number"} for j in range(13)}}
                for i in range(5)
            },
            "item_kind_misplaced": {"records": {"kind": "object", "meaning": "记录",
                                                "fields": {"a": {"kind": "string", "item_kind": "string"}}}},
            "shape_on_string": {"records": {"kind": "string", "meaning": "文本",
                                            "fields": {"a": {"kind": "string"}}}},
            "shape_on_number_array": {"records": {"kind": "array", "item_kind": "number",
                                                  "meaning": "数字", "fields": {"a": {"kind": "string"}}}},
            "nested_example": {"records": {"kind": "object", "meaning": "记录",
                                           "fields": {"from": {"kind": "string", "example": "A"}}}},
            "nested_answer": {"records": {"kind": "object", "meaning": "记录",
                                          "fields": {"from": {"kind": "string", "answer": "A"}}}},
            "nested_labels": {"records": {"kind": "object", "meaning": "记录",
                                          "fields": {"from": {"kind": "string", "labels": {"a": "甲"}}}}},
        }
        for name, fields in invalid_fields.items():
            with self.subTest(name=name):
                response = await self.call("compose", product(fields), body=self.base, code=503)
                self.assert_contract_error(response, "schema")

        boundary = {
            f"log{i}": {"kind": "object", "meaning": "记录",
                        "fields": {f"k{j}": {"kind": "number"} for j in range(16)}}
            for i in range(3)
        }
        boundary["log3"] = {"kind": "object", "meaning": "记录",
                            "fields": {f"k{j}": {"kind": "number"} for j in range(15)}}
        boundary_key = "a" + "b" * 31
        boundary["records"] = {"kind": "object", "meaning": "记录",
                               "fields": {boundary_key: {"kind": "string"}}}
        artifact = await self.compose(boundary)
        self.assertIn(boundary_key, artifact["snapshot_fields"]["records"]["fields"])

    async def test_repair_cannot_replace_object_shape_protocol(self):
        artifact = await self.compose(TRANSFER_FIELDS)
        repair_body = dict(self.base, artifact=artifact, issues={"error": "合成失败"})
        patched = await self.call("repair", dict(changes=[dict(
            before="执行一次合成操作并更新结果显示",
            after="执行一次合成操作并刷新结果展示",
        )]), body=repair_body)
        self.assertEqual(patched.json()["snapshot_fields"], artifact["snapshot_fields"])
        self.assertIn("不得改写 snapshot_fields", self.prompt)
        self.assertIn("不得删除断言", self.prompt)

        rewritten = await self.call(
            "repair", dict(product(TRANSFER_FIELDS), html='<button id="go">执行一次完整操作并刷新结果显示栏</button>'),
            body=repair_body,
        )
        self.assertEqual(rewritten.json()["snapshot_fields"], artifact["snapshot_fields"])
        omitted = await self.call(
            "repair", dict(title="合成双栈搬运", html='<button id="go">执行一次完整操作并刷新结果显示栏</button>'),
            body=repair_body,
        )
        self.assertEqual(omitted.json()["snapshot_fields"], artifact["snapshot_fields"])

        changed = json.loads(json.dumps(TRANSFER_FIELDS))
        changed["transfer_log"]["fields"].pop("value")
        changed["transfer_log"]["fields"]["state"] = {"kind": "string"}
        response = await self.call(
            "repair", dict(title="合成双栈搬运", snapshot_fields=changed,
                           html=f'<button id="go">{SENTINEL} 执行一次完整操作并刷新结果显示栏</button>'),
            body=repair_body, code=503,
        )
        self.assert_contract_error(response, "contract")

        legacy_artifact = dict(title="旧版实验", html='<button id="go">执行一次旧版操作并刷新结果显示栏</button>')
        legacy_body = dict(self.base, artifact=legacy_artifact, issues={"error": "旧版失败"})
        legacy_ok = await self.call(
            "repair", dict(title="旧版实验", html='<button id="go">执行一次旧版操作并刷新结果显示栏</button>'),
            body=legacy_body,
        )
        self.assertEqual(legacy_ok.json()["snapshot_fields"], {})
        introduced = await self.call(
            "repair", product(TRANSFER_FIELDS), body=legacy_body, code=503,
        )
        self.assert_contract_error(introduced, "contract")

    async def test_reference_receives_shape_without_artifact_or_free_text(self):
        observations = dict(
            inputs=[dict(initial=dict(transfer_log=[]), steps=[step()], keys=["transfer_log"])],
            controls=[dict(id="go")],
            snapshot_fields={
                "transfer_log": {
                    "kind": "array", "item_kind": "object",
                    "fields": {"from": {"kind": "string"}, "to": {"kind": "string"},
                               "value": {"kind": "number", "nullable": True},
                               "status": {"kind": "string"}},
                },
            },
        )
        body = dict(self.base, observations=observations, artifact=product(TRANSFER_FIELDS))
        await self.call("reference", dict(contract="unclear"), body=body)
        self.assertIn("输出对象必须恰好包含所列全部键", self.prompt)
        self.assertIn("不得改用其他键名或增减字段", self.prompt)
        self.assertNotIn("artifact", self.sent)
        self.assertEqual(self.sent["observations"]["snapshot_fields"],
                         observations["snapshot_fields"])
        self.assertNotIn(SENTINEL, json.dumps(self.sent, ensure_ascii=False))

    async def test_legacy_snapshot_fields_remain_compatible(self):
        legacy = {
            "phase": {"kind": "string", "meaning": "阶段", "labels": {"advance": "推进"}},
            "items": {"kind": "array", "item_kind": "object", "meaning": "记录"},
        }
        artifact = await self.compose(legacy)
        self.assertEqual(artifact["snapshot_fields"], legacy)
        tests_body = dict(self.base, artifact=artifact)
        await self.call("tests", dict(cases=[dict(
            name="旧版对象数组", steps=[step()],
            expected=dict(items=[dict(value=1, step="move")], phase="advance"),
        )]), body=tests_body)
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            await self.call("tests", dict(cases=[dict(
                name="旧版枚举", steps=[step()], expected=dict(phase="推进"),
            )]), body=tests_body, code=503)
        self.assertIn("category=contract", "\n".join(logs.output))

    async def test_invalid_shape_responses_are_metered_without_leak(self):
        bad_free_text = product({
            "transfer_log": {
                "kind": "array", "item_kind": "object", "meaning": "搬运步骤",
                "fields": {"from": {"kind": "string", "meaning": SENTINEL}},
            },
        })
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            response = await self.call(
                "compose", bad_free_text, body=self.base, code=503,
                prompt_tokens=17, completion_tokens=9,
            )
        self.assert_contract_error(response, "schema")
        self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), "17")
        self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), "9")
        self.assertEqual(response.json()["detail"], "教学应用模型输出不符合协议")
        joined = "\n".join(logs.output)
        self.assertIn("visual_invalid_output phase=compose category=schema", joined)
        self.assertNotIn(SENTINEL, response.text)
        self.assertNotIn(SENTINEL, str(response.headers))
        self.assertNotIn(SENTINEL, joined)

        artifact = await self.compose(TRANSFER_FIELDS)
        tests_body = dict(self.base, artifact=artifact)
        bad_tests = dict(cases=[dict(
            name="形状哨兵", steps=[step()],
            expected=dict(transfer_log=[dict(**{"from": "in", "to": "out"}, value=1,
                                             status="moved", extra=SENTINEL)]),
        )])
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            response = await self.call(
                "tests", bad_tests, body=tests_body, code=503,
                prompt_tokens=21, completion_tokens=13,
            )
        self.assert_contract_error(response, "contract")
        self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), "21")
        self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), "13")
        joined = "\n".join(logs.output)
        self.assertIn("visual_invalid_output phase=tests category=contract", joined)
        self.assertNotIn(SENTINEL, response.text)
        self.assertNotIn(SENTINEL, joined)

        repair_body = dict(self.base, artifact=artifact, issues={"error": "合成失败"})
        changed = json.loads(json.dumps(TRANSFER_FIELDS))
        changed["transfer_log"]["fields"]["state"] = {"kind": "string"}
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            response = await self.call(
                "repair", dict(title="合成双栈搬运", snapshot_fields=changed,
                               html=f'<button id="go">{SENTINEL} 执行一次完整操作并刷新结果显示栏</button>'),
                body=repair_body, code=503,
                prompt_tokens=33, completion_tokens=7,
            )
        self.assert_contract_error(response, "contract")
        self.assertEqual(response.headers.get("X-Visual-Prompt-Tokens"), "33")
        self.assertEqual(response.headers.get("X-Visual-Completion-Tokens"), "7")
        joined = "\n".join(logs.output)
        self.assertIn("visual_invalid_output phase=repair category=contract", joined)
        self.assertNotIn(SENTINEL, response.text)
        self.assertNotIn(SENTINEL, str(response.headers))
        self.assertNotIn(SENTINEL, joined)


if __name__ == "__main__":
    unittest.main()

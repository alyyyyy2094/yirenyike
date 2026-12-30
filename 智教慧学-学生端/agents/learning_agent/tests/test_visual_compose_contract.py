"""生成制品结构与分类重试：合成模型返回值经真实 run_app 覆盖首次、异常和重试。"""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.visual_apps import InvalidVisualResponse, Product, Request, run_app

SENTINEL = "模型原文哨兵-不得外泄"
HTML = '<button id="step">执行一次操作</button><output id="out">就绪</output>'
SLOT = dict(
    id="s1", section_id="main", delivery="canvas", form="合成操作实验",
    required_actions=["操作"], acceptance=[dict(id="a1", check="操作后状态可核对")],
    evidence_refs=[], state_schema="demo.v1", risk="high",
)
INTENT = dict(
    goal="合成操作实验目标", required=["可操作"], excluded=[], data_policy="illustrative",
    givens=[], convention="下标从零开始", assumptions=[], supersedes=[],
)
BACKEND_RETRY_ISSUES = ["上轮未取得完整制品，请精简装饰并保留全部教学交互。"]
FIELD_CATEGORIES = frozenset({
    "payload", "top_level", "snapshot_fields", "snapshot_field",
    "nested_fields", "shared_stack", "product", "unknown",
})
ERROR_CATEGORIES = frozenset({
    "json_object", "schema", "sequence_schema", "undeclared_text", "contract",
})


def output_text(output):
    return output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)


def make_request(**overrides):
    data = dict(student_id="42", instruction="合成操作实验演示", slot=SLOT,
                plan_hash="hash", intent=INTENT)
    data.update(overrides)
    return Request(**data)


def settings():
    return ModelSettings(api_key=SecretStr("test"))


class ScriptedTransport:
    """按调用次序返回合成模型响应，并保留提示词与发送数据用于核对。"""

    def __init__(self, *outputs, prompt_tokens=17, completion_tokens=9):
        self.outputs = [output_text(item) for item in outputs]
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.calls = 0
        self.prompts = []
        self.sent = []
        self.options = []

    async def complete(self, messages, **kwargs):
        self.calls += 1
        self.prompts.append(messages[0]["content"])
        self.sent.append(json.loads(messages[1]["content"]))
        self.options.append(kwargs)
        content = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        return SimpleNamespace(
            content=content,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
        )


def assert_prompt_example(testcase, prompt):
    lines = [line for line in prompt.splitlines() if line.startswith('{"title":"合成示例"')]
    testcase.assertEqual(len(lines), 1)
    example = json.loads(lines[0])
    testcase.assertEqual(sorted(example), ["html", "snapshot_fields", "title"])
    testcase.assertGreaterEqual(len(example["html"]), 32)
    Product.model_validate(example)
    testcase.assertEqual(example["snapshot_fields"]["log"]["fields"], {
        "value": {"kind": "number", "nullable": True},
        "ok": {"kind": "boolean"},
    })
    return example


class VisualComposeContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_patch_log_distinguishes_failures_without_source(self):
        secret = "合成源码哨兵"
        artifact = dict(title="实验", html="<p>" + secret + secret + "</p>", snapshot_fields={})
        for before, after, rule in (("不存在", "", "match_missing"), (secret, "", "match_multiple"),
                                    ("<p>", "<p>", "unchanged"), ("", "", "patch_schema")):
            transport = ScriptedTransport(dict(changes=[dict(before=before, after=after)]))
            with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                with self.assertRaises(InvalidVisualResponse) as caught:
                    await run_app(settings(), "repair", make_request(artifact=artifact, issues=["核对原件"]),
                                  transport=transport)
            message = " ".join(logs.output)
            self.assertIn("rule=" + rule, message)
            self.assertNotIn(secret, message)
            self.assertNotIn("不存在", message)
            self.assertIsNone(caught.exception.contract_detail)
            self.assertEqual(transport.calls, 1)

    async def assert_rejected(self, output, *, phase="compose", expected_code,
                              expected_field, request_overrides=None,
                              transport=None, expect_log=True):
        transport = transport or ScriptedTransport(output, prompt_tokens=1234, completion_tokens=5678)
        if expect_log:
            with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                with self.assertRaises(InvalidVisualResponse) as struck:
                    await run_app(settings(), phase, make_request(**(request_overrides or {})),
                                  transport=transport)
            joined = "\n".join(logs.output)
        else:
            with self.assertRaises(InvalidVisualResponse) as struck:
                await run_app(settings(), phase, make_request(**(request_overrides or {})),
                              transport=transport)
            joined = ""
        exc = struck.exception
        self.assertEqual(exc.code, expected_code)
        self.assertEqual(exc.field_category, expected_field)
        self.assertEqual(transport.calls, 1)
        if expect_log:
            self.assertIn(
                f"visual_structure_rejected phase={phase} category={expected_code} "
                f"field_category={expected_field}",
                joined,
            )
        return exc, transport, joined

    async def test_steps_trace_protocol(self):
        for delivery in ("steps", "component", "static"):
            for phase in ("compose", "repair"):
                product = dict(title="合成操作实验", html=HTML, snapshot_fields={})
                extra = {} if phase == "compose" else dict(artifact=product, issues={"error": "按钮反馈不清晰"})
                request = make_request(mode="explicit", source={"kind": "workspace"},
                                       context={"experiment_control_protocol": "playTrace"},
                                       slot=dict(SLOT, delivery=delivery), **extra)
                transport = ScriptedTransport(dict(product, html=HTML.replace("就绪", "准备就绪")))
                await run_app(settings(), phase, request, transport=transport)
                self.assertEqual("@controls" in transport.prompts[0], delivery == "steps")

    async def test_trace_messages(self):
        options = dict(mode="explicit", source={"kind": "workspace"},
                       context={"experiment_control_protocol": "playTrace"})
        product = dict(title="合成操作实验", html=HTML, snapshot_fields={})
        for phase in ("compose", "repair"):
            extra = {} if phase == "compose" else dict(
                artifact=product, issues={"error": "按钮反馈不清晰"})
            for override in ({}, {"context": {}}, {"mode": "auto"}, {"source": {"kind": "question"}}):
                with self.subTest(phase=phase, override=override):
                    request = make_request(**{**options, **override, **extra})
                    transport = ScriptedTransport(dict(product, html=HTML.replace("就绪", "准备就绪")))
                    await run_app(settings(), phase, request, transport=transport)
                    prompt, = transport.prompts
                    self.assertEqual(prompt.count("@playTrace:fixedInputs"), int(not override))
                    self.assertEqual("@controls" in prompt, not override)
                    for term in ("拒绝操作也要返回", "只撤销成功操作", "不另存快照栈"):
                        self.assertEqual(term in prompt, not override and phase == "compose")
                    self.assertEqual("脚本加载并完成首次渲染后" in prompt, bool(override))
                    if not override:
                        self.assertIn("runAll", prompt)
                        self.assertNotIn("立即 LearningUI.stateChanged(", prompt)
                        self.assertNotIn("experiment_control_protocol", transport.sent[0]["context"])
                        self.assertEqual(request.context["experiment_control_protocol"], "playTrace")

    async def test_prompt_example_validates_and_old_prompt_contradictions_fail(self):
        valid = {
            "title": "合成示例",
            "snapshot_fields": {
                "items": {"kind": "array", "item_kind": "number", "meaning": "当前序列"},
                "done": {"kind": "boolean", "meaning": "是否到达终态"},
                "status": {"kind": "string", "meaning": "操作状态", "labels": {"ok": "成功"}},
                "log": {"kind": "object", "meaning": "最近记录", "fields": {
                    "value": {"kind": "number", "nullable": True},
                    "ok": {"kind": "boolean"},
                }},
            },
            "html": HTML,
        }
        transport = ScriptedTransport(valid)
        result = await run_app(settings(), "compose", make_request(), transport=transport)
        self.assertEqual(transport.calls, 1)
        self.assertEqual(transport.options[0]["retries"], 0)
        prompt = transport.prompts[0]
        assert_prompt_example(self, prompt)
        self.assertEqual(result["snapshot_fields"], valid["snapshot_fields"])
        for phrase in (
            "顶层与嵌套字段的层次不同",
            '布尔字段必须写 kind="boolean"',
            "JSON 布尔值",
            "数组（顶层或嵌套）需声明 item_kind",
            "labels 只用于字符串枚举",
            "键和值都不能为空字符串",
            "非空 meaning",
            "缺键或多键",
            "只写键名、类型和可空性",
        ):
            self.assertIn(phrase, prompt)
        self.assertNotIn("本次是结构重试", prompt)

        contradictions = [
            ("literal_short_html", {
                "title": "短标题", "snapshot_fields": {}, "html": "完整自足的HTML片段",
            }, "top_level"),
            ("shape_snippet_missing_meaning", {
                "title": "对象实验",
                "snapshot_fields": {"log": {"kind": "object", "fields": {
                    "value": {"kind": "number", "nullable": True},
                }}},
                "html": HTML,
            }, "snapshot_field"),
            ("nested_meaning_extra", {
                "title": "对象实验",
                "snapshot_fields": {"log": {"kind": "object", "meaning": "最近记录", "fields": {
                    "value": {"kind": "number", "meaning": "值", "nullable": True},
                }}},
                "html": HTML,
            }, "nested_fields"),
            ("nested_labels_extra", {
                "title": "对象实验",
                "snapshot_fields": {"log": {"kind": "object", "meaning": "最近记录", "fields": {
                    "status": {"kind": "string", "labels": {"ok": "成功"}},
                }}},
                "html": HTML,
            }, "nested_fields"),
        ]
        for name, output, field_category in contradictions:
            with self.subTest(name=name):
                await self.assert_rejected(
                    output, expected_code="schema", expected_field=field_category,
                )

    async def test_missing_extra_and_nested_bounds_are_not_swallowed_or_trimmed(self):
        base = {
            "title": "合成实验",
            "snapshot_fields": {"size": {"kind": "number", "meaning": "元素个数"}},
            "html": HTML,
        }
        deep = {"box": {"kind": "object", "meaning": "嵌套", "fields": {
            "a": {"kind": "object", "fields": {
                "b": {"kind": "object", "fields": {
                    "c": {"kind": "object", "fields": {"d": {"kind": "string"}}},
                }},
            }},
        }}}
        total_nodes = {
            f"box{i}": {"kind": "object", "meaning": "对象", "fields": {
                f"k{j}": {"kind": "number"} for j in range(12)
            }} for i in range(6)
        }
        large_fields = {
            f"field{i}": {
                "kind": "string", "meaning": "状态",
                "labels": {f"key{j}": "含义" * 30 for j in range(24)},
            } for i in range(8)
        }
        cases = [
            ("missing_title", {"snapshot_fields": base["snapshot_fields"], "html": HTML}, "schema", "top_level"),
            ("missing_html", {"title": base["title"], "snapshot_fields": base["snapshot_fields"]}, "schema", "top_level"),
            ("missing_meaning", {"title": "实验", "snapshot_fields": {"size": {"kind": "number"}}, "html": HTML}, "schema", "snapshot_field"),
            ("missing_nested_kind", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"value": {}}}}, "html": HTML}, "schema", "nested_fields"),
            ("extra_top_level", {**base, SENTINEL: "原样"}, "schema", "top_level"),
            ("extra_snapshot_field_key", {"title": "实验", "snapshot_fields": {"size": {"kind": "number", "meaning": "个数", "example": "1"}}, "html": HTML}, "schema", "snapshot_field"),
            ("extra_nested_meaning", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"value": {"kind": "number", "meaning": "值"}}}}, "html": HTML}, "schema", "nested_fields"),
            ("extra_nested_labels", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"value": {"kind": "string", "labels": {"a": "甲"}}}}}, "html": HTML}, "schema", "nested_fields"),
            ("nested_depth_exceeded", {"title": "实验", "snapshot_fields": deep, "html": HTML}, "schema", "nested_fields"),
            ("nested_layer_too_many", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {f"f{i}": {"kind": "number"} for i in range(17)}}}, "html": HTML}, "schema", "nested_fields"),
            ("nested_total_nodes_exceeded", {"title": "实验", "snapshot_fields": total_nodes, "html": HTML}, "schema", "snapshot_fields"),
            ("reserved_nested_key", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"constructor": {"kind": "string"}}}}, "html": HTML}, "schema", "nested_fields"),
            ("bad_nested_key_pattern", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"bad-key": {"kind": "string"}}}}, "html": HTML}, "schema", "nested_fields"),
            ("nested_long_key", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"a" + "b" * 32: {"kind": "string"}}}}, "html": HTML}, "schema", "nested_fields"),
            ("fields_on_scalar", {"title": "实验", "snapshot_fields": {"log": {"kind": "string", "meaning": "文本", "fields": {"v": {"kind": "number"}}}}, "html": HTML}, "schema", "snapshot_field"),
            ("object_array_missing_item_kind", {"title": "实验", "snapshot_fields": {"log": {"kind": "array", "meaning": "记录", "fields": {"v": {"kind": "number"}}}}, "html": HTML}, "schema", "snapshot_field"),
            ("nested_item_kind_misplaced", {"title": "实验", "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {"a": {"kind": "string", "item_kind": "string"}}}}, "html": HTML}, "schema", "nested_fields"),
            ("too_many_snapshot_fields", {"title": "实验", "snapshot_fields": {f"k{i}": {"kind": "number", "meaning": "数"} for i in range(33)}, "html": HTML}, "schema", "snapshot_fields"),
            ("invalid_kind_literal", {"title": "实验", "snapshot_fields": {"size": {"kind": "bool", "meaning": "布尔"}}, "html": HTML}, "schema", "snapshot_field"),
            ("field_named_fields_invalid_kind", {"title": "实验", "snapshot_fields": {"fields": {"kind": "bool", "meaning": "布尔"}}, "html": HTML}, "schema", "snapshot_field"),
            ("boolean_switch_not_bool", {"title": "实验", "snapshot_fields": {"size": {"kind": "number", "meaning": "数", "nullable": "true"}}, "html": HTML}, "schema", "snapshot_field"),
            ("empty_meaning", {"title": "实验", "snapshot_fields": {"size": {"kind": "number", "meaning": ""}}, "html": HTML}, "schema", "snapshot_field"),
            ("empty_label_value", {"title": "实验", "snapshot_fields": {"kind_field": {"kind": "string", "meaning": "状态", "labels": {"ok": ""}}}, "html": HTML}, "schema", "snapshot_field"),
            ("too_many_labels", {"title": "实验", "snapshot_fields": {"kind_field": {"kind": "string", "meaning": "状态", "labels": {f"k{i}": "含义" for i in range(25)}}}, "html": HTML}, "schema", "snapshot_field"),
            ("html_bytes", dict(base, html=SENTINEL + "文" * 22000), "contract", "product"),
            ("cumulative_kind", dict(base, snapshot_fields={"privateName": dict(kind="string", meaning=SENTINEL, cumulative=True)}), "contract", "product"),
            ("text_kind", dict(base, snapshot_fields={"privateName": dict(kind="string", meaning=SENTINEL, text_data=True)}), "contract", "product"),
            ("cumulative_last_operation", {"title": "实验", "snapshot_fields": {"count": {"kind": "number", "meaning": "次数", "cumulative": True, "result_scope": "last_operation"}}, "html": HTML}, "contract", "product"),
            ("text_data_with_labels", {"title": "实验", "snapshot_fields": {"value": {"kind": "mixed", "meaning": "值", "labels": {"ok": "成功"}, "text_data": True}}, "html": HTML}, "contract", "product"),
            ("snapshot_fields_too_large", {"title": "实验", "snapshot_fields": large_fields, "html": HTML}, "contract", "product"),
        ]
        for name, output, code, field_category in cases:
            with self.subTest(name=name):
                exc, _, joined = await self.assert_rejected(
                    output, expected_code=code, expected_field=field_category,
                )
                if code == "contract":
                    rule = {"cumulative_last_operation": "cumulative_scope",
                            "text_data_with_labels": "text_labels",
                            "snapshot_fields_too_large": "fields_bytes"}.get(name, name)
                    self.assertIn(" rule=" + rule, joined)
                    self.assertEqual(exc.contract_detail, rule)
                    self.assertNotIn("privateName", joined)
                    self.assertEqual(str(exc), "contract")
                else:
                    self.assertNotIn(" rule=", joined)
                self.assertNotIn(SENTINEL, str(exc))
                self.assertNotIn(SENTINEL, joined)
                self.assertNotIn("size", joined)
        self.assertTrue(set(FIELD_CATEGORIES) >= {item[3] for item in cases})

    async def test_invalid_json_and_privacy_only_log_fixed_enums(self):
        for raw in (SENTINEL + " 非 JSON", "[1,2]", '{"title":"a","title":"b"}'):
            with self.subTest(raw=raw):
                exc, _, joined = await self.assert_rejected(
                    raw, expected_code="json_object", expected_field="payload",
                )
                self.assertEqual(str(exc), "json_object")
                self.assertIn("visual_structure_rejected phase=compose category=json_object field_category=payload", joined)
                self.assertNotIn(SENTINEL, str(exc))
                self.assertNotIn(SENTINEL, joined)
                self.assertNotIn("1234", joined)
                self.assertNotIn("5678", joined)
                self.assertNotIn("student_id", joined)
                self.assertNotIn("plan_hash", joined)

        privacy_outputs = [
            {"title": "实验", "snapshot_fields": {"size": {"kind": "number", "meaning": "个数"}},
             "html": HTML, SENTINEL: SENTINEL},
            {"title": "实验", "snapshot_fields": {SENTINEL: {"kind": "number", "meaning": SENTINEL}},
             "html": HTML},
        ]
        for output in privacy_outputs:
            with self.subTest(keys=list(output)):
                _, _, joined = await self.assert_rejected(
                    output, expected_code="schema",
                    expected_field="top_level" if SENTINEL in output else "snapshot_field",
                )
                self.assertNotIn(SENTINEL, joined)
                self.assertNotIn("42", joined)
                self.assertNotIn("hash", joined)
                self.assertNotIn("合成操作实验演示", joined)
                self.assertNotIn("size", joined)
                for line in joined.splitlines():
                    if "visual_structure_rejected" not in line:
                        continue
                    values = dict(part.split("=", 1) for part in line.split() if "=" in part)
                    self.assertIn(values["phase"], {"compose", "repair"})
                    self.assertIn(values["category"], ERROR_CATEGORIES)
                    self.assertIn(values["field_category"], FIELD_CATEGORIES)
        self.assertIsNone(InvalidVisualResponse("schema", field_category=SENTINEL).field_category)
        self.assertEqual(
            InvalidVisualResponse("schema", field_category="nested_fields").field_category,
            "nested_fields",
        )

    async def test_legacy_format_and_edit_inheritance(self):
        legacy_plain = {"title": "旧版实验", "html": HTML}
        result = await run_app(
            settings(), "compose", make_request(),
            transport=ScriptedTransport(legacy_plain),
        )
        self.assertEqual(result["snapshot_fields"], {})

        legacy_fields = {
            "phase": {"kind": "string", "meaning": "阶段", "labels": {"ok": "成功"}},
            "items": {"kind": "array", "item_kind": "object", "meaning": "记录"},
        }
        legacy = {"title": "旧版实验", "snapshot_fields": legacy_fields, "html": HTML}
        result = await run_app(
            settings(), "compose", make_request(),
            transport=ScriptedTransport(legacy),
        )
        self.assertEqual(result["snapshot_fields"], legacy_fields)

        previous = {
            "title": "旧版实验",
            "artifact": copy.deepcopy(legacy),
            "state": {"snapshot": {"phase": "ok", "items": [{"value": 1}]}},
        }
        original = copy.deepcopy(previous)
        updated_fields = copy.deepcopy(legacy_fields)
        updated_fields["log"] = {
            "kind": "object", "meaning": "最新记录",
            "fields": {"value": {"kind": "number", "nullable": True}},
        }
        edited = {"title": "新版实验", "snapshot_fields": updated_fields,
                  "html": HTML.replace("执行一次操作", "执行新版操作")}
        transport = ScriptedTransport(edited)
        result = await run_app(
            settings(), "compose",
            make_request(mode="edit", previous=previous,
                         context={"previous_requirements": {
                             "required": ["保留操作"], "excluded": [],
                             "required_actions": ["操作"], "convention": "下标从零开始",
                         }}),
            transport=transport,
        )
        self.assertEqual(transport.calls, 1)
        self.assertEqual(previous, original)
        self.assertEqual(transport.sent[0]["previous"], original)
        self.assertEqual(transport.sent[0]["mode"], "edit")
        self.assertNotIn("student_id", transport.sent[0])
        prompt = transport.prompts[0]
        self.assertIn("基于 previous.artifact", prompt)
        self.assertIn("不得删改 previous.artifact 中未变的 snapshot_fields", prompt)
        self.assertIn("顶层与嵌套字段的层次不同", prompt)
        assert_prompt_example(self, prompt)
        self.assertEqual(result["snapshot_fields"], updated_fields)
        self.assertEqual(result["snapshot_fields"]["phase"], legacy_fields["phase"])
        self.assertEqual(result["snapshot_fields"]["items"], legacy_fields["items"])

        bad_edit = {
            "title": "新版实验",
            "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {
                "value": {"kind": "number", "meaning": "值"},
            }}},
            "html": HTML,
        }
        await self.assert_rejected(
            bad_edit, expected_code="schema", expected_field="nested_fields",
            request_overrides=dict(mode="edit", previous=original),
        )

    async def test_shared_stack_mapping_stays_top_level_and_errors_are_classified(self):
        shared_slot = dict(SLOT, state_schema="shared.stack.v1")
        mapping = {
            "capacity": 5, "input": "#val", "push_left": "#pl", "push_right": "#pr",
            "pop_left": "#ol", "pop_right": "#orr", "reset": "#reset",
            "cells": "cells", "left": "top1", "right": "top2",
            "accepted": "ok", "removed": "removed",
        }
        valid = {"title": "共享栈", "snapshot_fields": {}, "html": HTML,
                 "shared_stack": mapping}
        transport = ScriptedTransport(valid)
        result = await run_app(
            settings(), "compose", make_request(slot=shared_slot), transport=transport,
        )
        prompt = transport.prompts[0]
        assert_prompt_example(self, prompt)
        self.assertIn("本次必须首先输出 shared_stack", prompt)
        self.assertIn("shared_stack 与 title、snapshot_fields、html 同为顶层字段", prompt)
        self.assertEqual(result["shared_stack"], mapping)

        invalid = {"title": "共享栈", "snapshot_fields": {}, "html": HTML,
                   "shared_stack": {**mapping, "extra": SENTINEL}}
        exc, _, joined = await self.assert_rejected(
            invalid, expected_code="schema", expected_field="shared_stack",
            request_overrides=dict(slot=shared_slot),
        )
        self.assertNotIn(SENTINEL, str(exc))
        self.assertNotIn(SENTINEL, joined)

    async def test_retry_uses_existing_issues_and_succeeds_without_self_retry(self):
        bad = {
            "title": "合成实验",
            "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {
                "value": {"kind": "number", "meaning": "值"},
            }}},
            "html": HTML,
        }
        good = {
            "title": "合成实验",
            "snapshot_fields": {"log": {"kind": "object", "meaning": "记录", "fields": {
                "value": {"kind": "number", "nullable": True},
                "ok": {"kind": "boolean"},
            }}},
            "html": HTML,
        }
        transport = ScriptedTransport(bad, good, prompt_tokens=37, completion_tokens=11)
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            with self.assertRaises(InvalidVisualResponse) as struck:
                await run_app(settings(), "compose", make_request(), transport=transport)
        exc = struck.exception
        self.assertEqual(exc.code, "schema")
        self.assertEqual(exc.field_category, "nested_fields")
        self.assertEqual(exc.prompt_tokens, 37)
        self.assertEqual(exc.completion_tokens, 11)
        self.assertEqual(transport.calls, 1)
        self.assertNotIn("本次是结构重试", transport.prompts[0])
        assert_prompt_example(self, transport.prompts[0])
        self.assertIn("visual_structure_rejected phase=compose category=schema field_category=nested_fields",
                      "\n".join(logs.output))

        result = await run_app(
            settings(), "compose", make_request(issues=BACKEND_RETRY_ISSUES),
            transport=transport,
        )
        self.assertEqual(transport.calls, 2)
        self.assertEqual(transport.sent[1]["issues"], BACKEND_RETRY_ISSUES)
        self.assertNotIn("student_id", transport.sent[1])
        retry_prompt = transport.prompts[1]
        self.assertIn("本次是结构重试", retry_prompt)
        self.assertIn("不得沿用或修剪上次的错误结构", retry_prompt)
        self.assertIn("补齐缺失字段", retry_prompt)
        self.assertIn("嵌套越界", retry_prompt)
        self.assertIn("布尔 kind、数组 item_kind、枚举 labels、nullable 与非空约束", retry_prompt)
        assert_prompt_example(self, retry_prompt)
        self.assertEqual(result["snapshot_fields"]["log"]["fields"], {
            "value": {"kind": "number", "nullable": True},
            "ok": {"kind": "boolean"},
        })

        first_prompt_transport = ScriptedTransport(good)
        await run_app(
            settings(), "compose", make_request(issues=[]),
            transport=first_prompt_transport,
        )
        self.assertNotIn("本次是结构重试", first_prompt_transport.prompts[0])

        failed_retry = ScriptedTransport(bad)
        with self.assertLogs("learning_agent.access", level="WARNING") as logs:
            with self.assertRaises(InvalidVisualResponse) as failed:
                await run_app(
                    settings(), "compose", make_request(issues=BACKEND_RETRY_ISSUES),
                    transport=failed_retry,
                )
        self.assertEqual(failed_retry.calls, 1)
        self.assertEqual(failed.exception.code, "schema")
        self.assertEqual(failed.exception.field_category, "nested_fields")
        self.assertIn("phase=compose category=schema field_category=nested_fields",
                      "\n".join(logs.output))


class VisualComposeHttpContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_http_headers_usage_and_single_call_contract_unchanged(self):
        app_settings = ModelSettings(api_key=SecretStr("test"), visual_rate_limit_per_minute=200)
        app = create_app(app_settings, SecretStr("secret"))
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Service-Token": "secret", "X-Student-ID": "42"},
        )
        self.addAsyncCleanup(client.aclose)
        body = dict(student_id="42", instruction="合成操作实验演示", slot=SLOT,
                    plan_hash="hash", intent=INTENT)
        bad = {
            "title": "合成实验",
            "snapshot_fields": {"log": {"kind": "object", "meaning": SENTINEL, "fields": {
                "value": {"kind": "number", "meaning": "值"},
            }}},
            "html": HTML,
        }
        good = {
            "title": "合成实验",
            "snapshot_fields": {"size": {"kind": "number", "meaning": "元素个数"}},
            "html": HTML,
        }
        bad_completion = SimpleNamespace(content=json.dumps(bad, ensure_ascii=False),
                                         prompt_tokens=37, completion_tokens=11)
        good_completion = SimpleNamespace(content=json.dumps(good, ensure_ascii=False),
                                          prompt_tokens=12, completion_tokens=8)
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete",
                   side_effect=[bad_completion, good_completion]) as model:
            with self.assertLogs("learning_agent.access", level="WARNING") as logs:
                failed = await client.post("/visual-apps/compose", json=body)
                self.assertEqual(failed.status_code, 503)
                headers = {key.lower(): value for key, value in failed.headers.items()
                           if key.lower().startswith("x-visual")}
                self.assertEqual(headers, {
                    "x-visual-error": "invalid_output",
                    "x-visual-reason": "schema",
                    "x-visual-prompt-tokens": "37",
                    "x-visual-completion-tokens": "11",
                })
                self.assertEqual(failed.json(), {"detail": "教学应用模型输出不符合协议"})
                self.assertEqual(model.call_count, 1)
                self.assertEqual(model.call_args.kwargs["retries"], 0)
                self.assertNotIn(SENTINEL, failed.text)
                self.assertNotIn(SENTINEL, str(failed.headers))
                self.assertIn("visual_invalid_output phase=compose category=schema",
                              "\n".join(logs.output))
                self.assertIn("visual_structure_rejected phase=compose category=schema field_category=nested_fields",
                              "\n".join(logs.output))
                self.assertNotIn(SENTINEL, "\n".join(logs.output))

                retried = await client.post(
                    "/visual-apps/compose", json=dict(body, issues=BACKEND_RETRY_ISSUES),
                )
                self.assertEqual(retried.status_code, 200, retried.text)
                result = retried.json()
                self.assertEqual(result["title"], "合成实验")
                self.assertEqual(result["snapshot_fields"], good["snapshot_fields"])
                self.assertEqual(result["html"], HTML)
                self.assertEqual(result["slot_id"], "s1")
                self.assertEqual(result["plan_hash"], "hash")
                self.assertEqual(result["runtime_version"], "2")
                self.assertEqual(result["usage"], {"prompt_tokens": 12, "completion_tokens": 8})
                self.assertEqual(model.call_count, 2)
                self.assertFalse(any(key.lower().startswith("x-visual")
                                     for key in retried.headers))


        bad_field = dict(kind="string", meaning=SENTINEL, text_data=True)
        rejected = dict(good, snapshot_fields={"privateName": bad_field})
        bad_completion.content = json.dumps(rejected)
        with patch("learning_agent.visual_apps.DeepSeekTransport.complete",
                   side_effect=[bad_completion, good_completion]) as model:
            failed = await client.post("/visual-apps/compose", json=body)
            self.assertEqual(failed.status_code, 503)
            self.assertEqual(failed.headers["X-Visual-Contract"], "text_kind")
            self.assertNotIn(SENTINEL, str(failed.headers))
            issues = ["仅 mixed 可设置 text_data=true，其他类型去掉此标记，保留实际数据类型。"]
            retried = await client.post("/visual-apps/compose", json=dict(body, issues=issues))
            self.assertEqual(retried.status_code, 200)
            data = json.loads(model.call_args.args[0][1]["content"])
            self.assertEqual(data["issues"], issues)
            self.assertNotIn(SENTINEL, str(data))
            self.assertTrue(model.call_args.kwargs["thinking"])
            self.assertEqual(model.call_args.kwargs["retries"], 0)


if __name__ == "__main__":
    unittest.main()

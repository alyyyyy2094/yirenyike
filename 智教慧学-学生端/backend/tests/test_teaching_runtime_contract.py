# -*- coding: utf-8 -*-
"""P1/A103：两个既有只读工具通过统一合同执行，权限与错误分型稳定。"""
from __future__ import annotations

import asyncio
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.services.teaching_runtime.catalog import (
    ExistingLearningEvidencePort,
    LearningEvidenceInput,
    build_executor,
    build_readonly_executor,
)
from app.services.teaching_runtime.contracts import (
    CONTRACT_VERSION,
    ErrorCode,
    GuardPolicy,
    ToolCall,
    ToolContext,
    ToolDefinition,
    ToolScope,
)
from app.services.teaching_runtime.executor import ToolExecutor


class FakeEvidencePort:
    def __init__(self):
        self.calls = []

    async def read(self, ctx, args):
        self.calls.append((ctx, args))
        return {
            "course_id": args.course_id,
            "status": "resolved",
            "message": "ok",
            "section_uid": args.section_uid,
            "section_name": "6.3 图的遍历",
            "capability_id": "section.6.3",
            "readiness": {"can_verify": True},
            "recent_errors": [{"attempt_id": "a1", "assisted": False,
                               "question_description": "不应进入输出", "correct_answer": "A"}],
            "stuck_points": [{"id": 1, "description": "队列顺序"}],
            "question_description": "整条题面也不应进入输出",
        }


class SchemaContractTests(unittest.TestCase):
    def test_json_schema_parses_and_all_refs_resolve(self):
        path = Path(__file__).resolve().parents[2] / "docs" / "interfaces" / "schemas" / "teaching-runtime-v1.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        definitions = schema["$defs"]
        pending = [schema]
        refs = []
        while pending:
            node = pending.pop()
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "$ref":
                        refs.append(value)
                    else:
                        pending.append(value)
            elif isinstance(node, list):
                pending.extend(node)
        self.assertTrue(refs)
        for ref in refs:
            prefix = "#/$defs/"
            self.assertTrue(ref.startswith(prefix), ref)
            self.assertIn(ref[len(prefix):], definitions, ref)
        self.assertEqual(definitions["ContractVersion"]["const"], CONTRACT_VERSION)


class TeachingRuntimeContractTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.port = FakeEvidencePort()
        self.executor = build_executor(self.port)
        self.ctx = ToolContext(
            student_id=7, course_id=1, section_uid="section-6-3",
            node_uids=("node-a", "node-b"), personalization_enabled=True,
        )

    async def test_quantitative_uses_exact_arithmetic_and_preserves_observation_units(self):
        executor = build_readonly_executor(self.port)
        for number, arguments, checks in (
            (1, {"expression": "(0.1 + 0.2) × 2", "comparison": "0.6"},
             {"exact": "3/5", "equal": True}),
            (2, {"observations": ["36.2", "36.7", "36.3"], "unit": "°C"},
             {"count": 3, "minimum": "181/5", "maximum": "367/10", "mean": "182/5", "unit": "°C"}),
            (3, {"expression": "(x^2-1)/(x-1)", "comparison": "x+1", "variable": "x", "excluded": ["1"]},
             {"equal": True, "excluded_left": ["1"], "excluded_right": ["1"]}),
            (4, {"expression": "(x^2-1)/(x-1)", "comparison": "x+1", "variable": "x"},
             {"equal": False, "same_on_common_domain": True, "excluded_left": ["1"], "excluded_right": []}),
            (5, {"observations": ["32", "273.15", "15"], "observation_units": ["°F", "K", "°C"], "unit": "°C"},
             {"count": 3, "mean": "5", "minimum": "0", "maximum": "15"}),
        ):
            result = await executor.execute(ToolCall(
                tool_call_id=f"quantitative-{number}", name="analyze_quantitative",
                version="1.0.0", arguments=arguments,
            ), self.ctx)
            self.assertTrue(result.ok, result)
            self.assertEqual({key: result.data[key] for key in checks}, checks)
        blocked = await executor.execute(ToolCall(
            tool_call_id="quantitative-blocked", name="analyze_quantitative",
            version="1.0.0", arguments={"expression": "1 + 2"},
        ), self.ctx.model_copy(update={"independent_check_active": True}))
        self.assertFalse(blocked.ok)
        incompatible = await executor.execute(ToolCall(
            tool_call_id="quantitative-incompatible-units", name="analyze_quantitative",
            version="1.0.0",
            arguments={"observations": ["1", "2"], "observation_units": ["m", "s"], "unit": "m"},
        ), self.ctx)
        self.assertFalse(incompatible.ok)

    async def test_find_reference_runs_without_student_context(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c1", name="find_reference", version="1.0.0",
                     arguments={"query": "哈夫曼为什么先合并最小权值"}),
            ToolContext(),
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.read_only)
        self.assertEqual(result.data["sources"][0]["url"].rsplit("/", 1)[-1], "HuffProof.html")
        self.assertEqual(result.error, None)

    async def test_evidence_uses_student_scope_and_drops_answer_fields(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c2", name="read_learning_evidence", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-6-3", "limit": 3}),
            self.ctx,
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.data["section_name"], "6.3 图的遍历")
        self.assertEqual(result.data["recent_errors"][0]["attempt_id"], "a1")
        self.assertNotIn("question_description", result.data)
        self.assertNotIn("question_description", result.data["recent_errors"][0])
        self.assertNotIn("correct_answer", result.data["recent_errors"][0])
        self.assertEqual(self.port.calls[0][1].limit, 3)

    async def test_unknown_tool_is_model_correctable(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c3", name="not_registered", version="1.0.0", arguments={}), self.ctx)
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, ErrorCode.TOOL_NOT_FOUND)
        self.assertTrue(result.error.model_correctable)

    async def test_tool_version_mismatch_is_rejected(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c4", name="find_reference", version="0.9.0", arguments={"query": "BFS"}),
            ToolContext())
        self.assertEqual(result.error.code, ErrorCode.SCHEMA_VERSION_UNSUPPORTED)

    async def test_invalid_arguments_are_input_errors(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c5", name="read_learning_evidence", version="1.0.0",
                     arguments={"course_id": 0, "section_uid": "", "limit": 99}), self.ctx)
        self.assertEqual(result.error.code, ErrorCode.TOOL_INPUT_INVALID)
        self.assertTrue(result.error.model_correctable)
        self.assertTrue(result.error.details["errors"])

    async def test_personalization_off_blocks_private_evidence(self):
        ctx = self.ctx.model_copy(update={"personalization_enabled": False})
        result = await self.executor.execute(
            ToolCall(tool_call_id="c6", name="read_learning_evidence", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-6-3"}), ctx)
        self.assertEqual(result.error.code, ErrorCode.PERSONALIZATION_DISABLED)
        self.assertEqual(self.port.calls, [])

    async def test_course_and_section_binding_are_enforced(self):
        wrong_course = await self.executor.execute(
            ToolCall(tool_call_id="c7", name="read_learning_evidence", version="1.0.0",
                     arguments={"course_id": 2, "section_uid": "section-6-3"}), self.ctx)
        self.assertEqual(wrong_course.error.code, ErrorCode.FORBIDDEN_SCOPE)
        wrong_section = await self.executor.execute(
            ToolCall(tool_call_id="c8", name="read_learning_evidence", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-5-3"}), self.ctx)
        self.assertEqual(wrong_section.error.code, ErrorCode.FORBIDDEN_SCOPE)

    async def test_private_tool_without_student_is_auth_error(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c9", name="read_learning_evidence", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-6-3"}), ToolContext())
        self.assertEqual(result.error.code, ErrorCode.AUTH_REQUIRED)

    async def test_guard_policy_is_declarative_not_name_based(self):
        async def handler(args, ctx):
            return {"value": 1}

        definition = ToolDefinition(
            name="guarded", version="1.0.0", description="测试",
            scope=ToolScope.PUBLIC_CATALOG,
            input_model=LearningEvidenceInput, output_model=LearningEvidenceInput,
            guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
        )
        executor = ToolExecutor({"guarded": (definition, handler)})
        result = await executor.execute(
            ToolCall(tool_call_id="c10", name="guarded", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-6-3"}),
            self.ctx.model_copy(update={"independent_check_active": True}),
        )
        self.assertEqual(result.error.code, ErrorCode.INDEPENDENT_CHECK_PROTECTED)

    async def test_find_reference_is_allowed_during_independent_check(self):
        result = await self.executor.execute(
            ToolCall(tool_call_id="c11", name="find_reference", version="1.0.0",
                     arguments={"query": "图的遍历"}),
            self.ctx.model_copy(update={"independent_check_active": True}),
        )
        self.assertTrue(result.ok)

    async def test_domain_value_error_is_model_correctable(self):
        async def handler(args, ctx):
            raise ValueError("起点不在边表中")

        definition = ToolDefinition(
            name="domain", version="1.0.0", description="测试",
            scope=ToolScope.PUBLIC_CATALOG,
            input_model=LearningEvidenceInput, output_model=LearningEvidenceInput,
        )
        executor = ToolExecutor({"domain": (definition, handler)})
        result = await executor.execute(
            ToolCall(tool_call_id="c12", name="domain", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-6-3"}), self.ctx)
        self.assertEqual(result.error.code, ErrorCode.DOMAIN_RULE_VIOLATION)
        self.assertTrue(result.error.model_correctable)

    async def test_legacy_http_409_maps_to_independent_guard(self):
        async def handler(args, ctx):
            raise HTTPException(409, "当前是未受助的独立验证")

        definition = ToolDefinition(
            name="legacy", version="1.0.0", description="测试",
            scope=ToolScope.PUBLIC_CATALOG,
            input_model=LearningEvidenceInput, output_model=LearningEvidenceInput,
        )
        executor = ToolExecutor({"legacy": (definition, handler)})
        result = await executor.execute(
            ToolCall(tool_call_id="c13", name="legacy", version="1.0.0",
                     arguments={"course_id": 1, "section_uid": "section-6-3"}), self.ctx)
        self.assertEqual(result.error.code, ErrorCode.INDEPENDENT_CHECK_PROTECTED)

    async def test_timeout_and_invalid_output_are_separated(self):
        async def slow(args, ctx):
            await asyncio.sleep(0.05)
            return {}

        async def bad(args, ctx):
            return {"unexpected": True}

        slow_def = ToolDefinition(
            name="slow", version="1.0.0", description="测试", scope=ToolScope.PUBLIC_CATALOG,
            input_model=LearningEvidenceInput, output_model=LearningEvidenceInput, timeout_seconds=0.001,
        )
        bad_def = ToolDefinition(
            name="bad", version="1.0.0", description="测试", scope=ToolScope.PUBLIC_CATALOG,
            input_model=LearningEvidenceInput, output_model=LearningEvidenceInput,
        )
        executor = ToolExecutor({"slow": (slow_def, slow), "bad": (bad_def, bad)})
        call = {"course_id": 1, "section_uid": "section-6-3"}
        slow_result = await executor.execute(
            ToolCall(tool_call_id="c14", name="slow", version="1.0.0", arguments=call), self.ctx)
        bad_result = await executor.execute(
            ToolCall(tool_call_id="c15", name="bad", version="1.0.0", arguments=call), self.ctx)
        self.assertEqual(slow_result.error.code, ErrorCode.TOOL_TIMEOUT)
        self.assertEqual(bad_result.error.code, ErrorCode.TOOL_OUTPUT_INVALID)

    async def test_existing_evidence_port_wraps_current_service_without_writes(self):
        payload = {
            "course_id": 1, "status": "resolved", "message": "ok",
            "section_uid": "section-6-3", "section_name": "6.3 图的遍历",
        }
        port = ExistingLearningEvidencePort(db=object(), student=7)
        with patch("app.services.teaching_runtime.catalog.read_learning_evidence",
                   new=AsyncMock(return_value=payload)) as called:
            result = await port.read(
                self.ctx, LearningEvidenceInput(course_id=1, section_uid="section-6-3", limit=4))
        self.assertEqual(result["section_uid"], "section-6-3")
        request = called.await_args.args[0]
        self.assertEqual((request.course_id, request.section_uid, request.limit), (1, "section-6-3", 4))
        self.assertEqual(called.await_args.args[1:], (port._db, 7))

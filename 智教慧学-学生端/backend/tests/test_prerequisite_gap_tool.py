"""先修缺口工具：注册、P4 权限、执行器路由与开关。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.learning_internal_tools import PrerequisiteGapInput, trace_prerequisite_gap
from app.services.teaching_runtime.capabilities.spec import DIAGNOSE
from app.services.teaching_runtime.catalog import build_readonly_executor
from app.services.teaching_runtime.contracts import ErrorCode, ToolCall, ToolContext
from app.services.teaching_runtime.p4.strategies import STRATEGIES
from app.services.tool_registry import REGISTRATIONS, names_for
from app.services.tool_specs import TOOL_SPECS


class FakeEvidencePort:
    async def read(self, ctx, args):
        return {}


class FakeGapPort:
    def __init__(self):
        self.calls = []

    async def read(self, ctx, args):
        self.calls.append((ctx, args))
        return {
            "schema_version": "prerequisite-gap.v1",
            "course_id": args.course_id,
            "status": "ok",
            "message": "",
            "current": {"node_uid": args.node_uid},
            "gaps": [],
            "decision": {
                "recommended": "keep_current", "reason": "",
                "current_action": "keep_current", "fallback": "",
            },
            "graph": {},
            "limits": {"max_depth": args.max_depth},
            "writes_mastery": False,
        }


def _ctx(**overrides):
    values = dict(
        student_id=1, course_id=1, subject_id="data_structures",
        personalization_enabled=True, independent_check_active=False,
    )
    values.update(overrides)
    return ToolContext(**values)


def _call():
    return ToolCall(
        tool_call_id="t1", name="trace_prerequisite_gap", version="1.0.0",
        arguments={"course_id": 1, "node_uid": "uid-bfs"},
    )


class PrerequisiteGapToolTests(unittest.IsolatedAsyncioTestCase):
    def test_spec_is_assistant_and_p4_protected(self):
        spec = TOOL_SPECS["trace_prerequisite_gap"]
        self.assertEqual(spec.surfaces, frozenset({"assistant", "p4"}))
        self.assertFalse(spec.allow_during_independent_check)
        self.assertTrue(spec.requires_personalization)
        self.assertTrue(spec.requires_course)
        self.assertTrue(spec.assistant_description)

    def test_registry_and_strategy_include_tool(self):
        self.assertIn("trace_prerequisite_gap", REGISTRATIONS)
        self.assertIn("trace_prerequisite_gap", names_for("p4"))
        self.assertIn("trace_prerequisite_gap", names_for("assistant"))
        self.assertIn("trace_prerequisite_gap", STRATEGIES["prerequisite"].allowed_tools)
        self.assertIn("trace_prerequisite_gap", DIAGNOSE.tools)

    async def test_mcp_assistant_path_allows_course_scoped_node_uid(self):
        from app.services.learning_tool_registry import execute_tool
        from app.services.prerequisite_gap_service import PrerequisiteGapService

        class _Db:
            async def get(self, model, ident):
                return SimpleNamespace(personalization=True)

        payload = {
            "schema_version": "prerequisite-gap.v1", "course_id": 1, "status": "ok",
            "message": "", "current": {"node_uid": "uid-bfs"},
            "gaps": [], "graph": {},
            "decision": {"recommended": "keep_current", "reason": "",
                         "current_action": "keep_current", "fallback": ""},
            "writes_mastery": False, "limits": {"max_depth": 2},
        }
        with patch("app.services.learning_tool_registry.guard_independent", new=AsyncMock()), \
             patch.object(PrerequisiteGapService, "build", new=AsyncMock(return_value=payload)):
            result = await execute_tool(
                "trace_prerequisite_gap", {"course_id": 1, "node_uid": "uid-bfs"}, _Db(), 1,
            )
        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["writes_mastery"])

    async def test_executor_routes_to_port(self):
        port = FakeGapPort()
        executor = build_readonly_executor(FakeEvidencePort(), prerequisite_gap_port=port)
        result = await executor.execute(_call(), _ctx())
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["status"], "ok")
        self.assertEqual(len(port.calls), 1)

    async def test_denied_during_independent_check(self):
        executor = build_readonly_executor(FakeEvidencePort(), prerequisite_gap_port=FakeGapPort())
        result = await executor.execute(_call(), _ctx(independent_check_active=True))
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, ErrorCode.INDEPENDENT_CHECK_PROTECTED)

    async def test_personalization_off_is_rejected(self):
        executor = build_readonly_executor(FakeEvidencePort(), prerequisite_gap_port=FakeGapPort())
        result = await executor.execute(_call(), _ctx(personalization_enabled=False))
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, ErrorCode.PERSONALIZATION_DISABLED)

    async def test_off_switch_returns_disabled(self):
        args = PrerequisiteGapInput(course_id=1, node_uid="uid-bfs", max_depth=2)
        with patch("app.services.learning_internal_tools.settings",
                   SimpleNamespace(TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS="off")):
            result = await trace_prerequisite_gap(args, object(), 1)
        self.assertEqual(result["status"], "disabled")
        self.assertFalse(result["writes_mastery"])


if __name__ == "__main__":
    unittest.main()

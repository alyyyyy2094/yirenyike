"""学习记忆只读工具的注册、权限和输出边界。"""
from __future__ import annotations

import unittest

from app.services.teaching_runtime.capabilities import get_capability
from app.services.teaching_runtime.catalog import build_readonly_executor
from app.services.teaching_runtime.contracts import ToolCall, ToolContext
from app.services.teaching_runtime.p4.runtime import memory_observation
from app.services.teaching_runtime.policy import allows_during_independent_check
from app.services.tool_specs import TOOL_SPECS


class _FakeEvidence:
    async def read(self, ctx, args):
        return {"course_id": args.course_id, "status": "resolved", "section_uid": args.section_uid}


class _FakeMemory:
    async def read(self, ctx, args):
        return {
            "course_id": args.course_id,
            "found": True,
            "no_record": False,
            "anchor": {
                "section_uid": args.section_uid, "method": args.method,
                "detail_key": args.detail_key, "matched_level": "checkpoint",
            },
            "items": [{
                "id": "mem-1", "node_type": "fact", "claim": "已在快排完整划分上独立通过",
                "confidence": "medium", "status": "active",
            }],
            "boundary": "只读学生记忆，不是教材证据或掌握度结论。",
        }


class LearningMemoryToolTests(unittest.IsolatedAsyncioTestCase):
    def _executor(self):
        return build_readonly_executor(_FakeEvidence(), memory_port=_FakeMemory())

    def _ctx(self, **updates):
        values = {
            "student_id": 101, "course_id": 10, "section_uid": "u-8.3",
            "personalization_enabled": True, "independent_check_active": False,
        }
        values.update(updates)
        return ToolContext(**values)

    async def test_tool_is_registered_for_tutor_and_diagnose(self):
        self.assertIn("read_learning_memory", TOOL_SPECS)
        self.assertIn("read_learning_memory", get_capability("tutor").tools)
        self.assertIn("read_learning_memory", get_capability("diagnose").tools)
        self.assertTrue(allows_during_independent_check("read_learning_memory"))

    async def test_executor_reads_exact_checkpoint(self):
        result = await self._executor().execute(ToolCall(
            tool_call_id="memory-1", name="read_learning_memory", version="1.0.0",
            arguments={
                "course_id": 10, "section_uid": "u-8.3",
                "method": "quick_partition", "detail_key": "quick_partition.full_trace",
            },
        ), self._ctx())
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.data["found"])
        self.assertEqual(result.data["items"][0]["id"], "mem-1")
        self.assertIn("不是教材证据", result.data["boundary"])

    async def test_tool_allows_independent_check_but_rejects_other_section(self):
        call = ToolCall(
            tool_call_id="memory-2", name="read_learning_memory", version="1.0.0",
            arguments={
                "course_id": 10, "section_uid": "u-8.3",
                "method": "quick_partition", "detail_key": "quick_partition.full_trace",
            },
        )
        allowed = await self._executor().execute(call, self._ctx(independent_check_active=True))
        self.assertTrue(allowed.ok, allowed.error)
        denied = await self._executor().execute(call, self._ctx(section_uid="u-other"))
        self.assertFalse(denied.ok)
        self.assertEqual(denied.error.code.value, "FORBIDDEN_SCOPE")

    def test_memory_observation_surfaces_claims_to_coordinator(self):
        observation = memory_observation({
            "found": True, "no_record": False,
            "anchor": {"matched_level": "checkpoint"},
            "items": [{
                "id": "mem-1", "node_type": "fact",
                "claim": "已在 BFS 队列状态上独立通过", "confidence": "medium",
                "status": "active", "evidence_refs": ["attempt:1"],
            }],
            "boundary": "只读学生记忆，不是教材证据或掌握度结论。",
        }, "")
        self.assertIn("fact：已在 BFS 队列状态上独立通过", observation["summary"])
        self.assertEqual(observation["memory_items"][0]["id"], "mem-1")
        self.assertTrue(observation["found"])
        missing = memory_observation({
            "found": False, "no_record": True,
            "boundary": "没有记录时不代表学生不会。",
        }, "")
        self.assertTrue(missing["no_record"])
        self.assertEqual(missing["memory_items"], [])

    async def test_tool_requires_personalization(self):
        result = await self._executor().execute(ToolCall(
            tool_call_id="memory-3", name="read_learning_memory", version="1.0.0",
            arguments={
                "course_id": 10, "section_uid": "u-8.3",
                "method": "quick_partition", "detail_key": "quick_partition.full_trace",
            },
        ), self._ctx(personalization_enabled=False))
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code.value, "PERSONALIZATION_DISABLED")


if __name__ == "__main__":
    unittest.main()

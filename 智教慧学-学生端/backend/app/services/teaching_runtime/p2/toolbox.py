"""P2 共享工具适配：复用 P1 统一执行器与同一动作 Schema。

读动作走 `ToolExecutor`；模拟写动作只到实验 SQLite 的幂等回执，不进入正式账本。
"""
from __future__ import annotations

from typing import Any

from app.services.teaching_runtime.catalog import build_executor
from app.services.teaching_runtime.contracts import ToolCall, ToolContext, ToolResult
from app.services.teaching_runtime.p2.store import ExperimentStore


class ExperimentEvidencePort:
    """确定性本人证据替身；字段与 P1 `LearningEvidenceOutput` 一致。"""

    async def read(self, ctx: ToolContext, args: Any) -> dict[str, Any]:
        return {
            "course_id": args.course_id,
            "status": "ready",
            "message": "实验用确定性证据",
            "section_uid": args.section_uid,
            "section_name": "实验小节",
            "capability_id": "bfs",
            "readiness": {"independent_check": True, "assisted": False},
            "evidence": {"verified": 0, "learned": 0, "attempts": 2},
            "progress": {"status": "in_progress", "completed": 0},
            "priority": 0.5,
            "recent_errors": [],
            "stuck_points": [],
            "mistake_patterns": [],
            "prerequisites": [],
        }


class ExperimentToolbox:
    def __init__(self, store: ExperimentStore):
        self.store = store
        self.executor = build_executor(ExperimentEvidencePort())

    async def call(self, name: str, arguments: dict[str, Any], ctx: ToolContext) -> ToolResult:
        call = ToolCall(
            tool_call_id=f"call-{ctx.turn_id or 'anonymous'}",
            name=name,
            version="1.0.0",
            arguments=arguments,
        )
        return await self.executor.execute(call, ctx)

    def submit_demo_answer(self, effect_id: str, answer: str) -> dict[str, Any]:
        """模拟原业务命令：先记开始，再幂等落回执。

        若同一 effect_id 已有开始记录但没有回执，说明上次执行在提交前后崩溃；
        此时返回 EFFECT_UNKNOWN，要求按 effect_id 对账，不盲目重试写入。
        """
        existing = self.store.receipt(effect_id)
        if existing is not None:
            return {"effect_id": effect_id, "created": False, "receipt": existing["payload"]}
        effect = self.store.effect_begin(effect_id, "submit_demo_answer")
        if effect["status"] in ("started", "unknown") and int(effect.get("attempts", 1)) > 1:
            self.store.effect_unknown(effect_id)
            return {
                "effect_id": effect_id,
                "created": False,
                "error": {
                    "code": "EFFECT_UNKNOWN",
                    "message": "该写动作已开始但未找到回执，需按 effect_id 对账",
                    "retryable": False,
                },
            }
        return self.store.submit_receipt(effect_id, {"answer": answer, "kind": "demo_answer"})

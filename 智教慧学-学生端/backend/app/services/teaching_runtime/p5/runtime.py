"""P5 教学运行时：在 P4 只读协调者上接通显式正式命令。

正式命令是运行时的一等节点，但业务写入仍由原服务完成；P5 不新增第二套
任务、作答、判分、掌握度或复习逻辑。
"""
from __future__ import annotations

from uuid import uuid4

from app.core.config import settings
from app.services.teaching_runtime.contracts import ErrorCode
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState, problem
from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime
from app.services.teaching_runtime.p5.formal import (
    FormalCommand,
    FormalCommandAdapter,
    FormalCommandError,
)


class P5TeachingRuntime(P4TeachingRuntime):
    runtime_version = "p5"

    def __init__(self, db, **kwargs):
        super().__init__(db, **kwargs)
        self.formal = FormalCommandAdapter(db)

    # ------------------------------------------------------------------ 接收

    async def accept_turn(self, student: int, body):
        command = body.command
        if command is not None and command.kind == "formal":
            if not settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED:
                raise problem(
                    403, ErrorCode.WRITE_NOT_ENABLED,
                    "正式命令适配未启用；当前只允许只读教学动作",
                )
            try:
                FormalCommand.model_validate(command.arguments)
            except Exception as exc:
                raise problem(422, ErrorCode.INPUT_INVALID, f"正式命令参数不合法：{str(exc)[:240]}")
        return await super().accept_turn(student, body)

    # ------------------------------------------------------------------ 图

    def _build_graph(self):
        from app.services.teaching_runtime.p5.graph import build_p5_graph

        return build_p5_graph(self)

    async def node_decide(self, state: RuntimeGraphState) -> RuntimeGraphState:
        command = state.get("command") or {}
        if command.get("kind") == "formal":
            turn = await self._turn(state["student_id"], state["turn_id"])
            await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
            state = await self._sync_task_context(turn, state)
            return {
                **state,
                "phase": "decided",
                "decision": {
                    "kind": "formal",
                    "formal": dict(command.get("arguments") or {}),
                },
            }
        return await super().node_decide(state)

    async def node_formal(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        decision = state.get("decision") or {}
        arguments = decision.get("formal") if isinstance(decision.get("formal"), dict) else {}
        try:
            effect = await self.formal.execute(
                student=int(state["student_id"]), turn=turn, arguments=arguments,
            )
        except FormalCommandError as exc:
            return {
                **state, "phase": "failed",
                "error": {"code": exc.code, "message": str(exc)[:300]},
            }
        state["formal_effect"] = effect
        if effect.get("status") == "applied":
            action = effect.get("action")
            text = f"正式命令已执行（{action}）。结果已写入原任务；没有创建第二份任务、作答或成绩。"
            artifact = {
                "artifact_id": f"artifact-{uuid4().hex[:20]}",
                "type": "formal_effect",
                "version": "1.0.0",
                "status": "validated",
                "source_refs": [],
                "dependency_refs": [],
                "data": {
                    "effect_id": effect.get("effect_id"),
                    "action": action,
                    "target_ref": effect.get("target_ref"),
                    "result": effect.get("result") or {},
                },
            }
            await self._event(turn, "formal_effect_applied", {
                "effect_id": effect.get("effect_id"), "action": action,
                "target_ref": effect.get("target_ref"),
            }, execution_id=turn.execution_id)
            return {
                **state, "phase": "decided",
                "decision": {
                    "kind": "finish", "text": text,
                    "artifact_type": "formal_effect", "artifact_status": "validated",
                    "artifact": artifact,
                },
            }
        message = str(effect.get("error_message") or "正式命令未执行")
        code = str(effect.get("error_code") or ErrorCode.INTERNAL.value)
        await self._event(turn, "formal_effect_failed", {
            "effect_id": effect.get("effect_id"), "action": effect.get("action"),
            "status": effect.get("status"), "error_code": code,
        }, execution_id=turn.execution_id)
        # 失败也保留效果摘要，刷新快照后仍可看到原命令、状态和公开错误。
        turn.result = {**dict(turn.result or {}), "formal_effect": effect}
        await self.db.commit()
        return {
            **state, "phase": "failed",
            "error": {"code": code, "message": message[:300]},
        }

    async def node_finish(self, state: RuntimeGraphState) -> RuntimeGraphState:
        result = await super().node_finish(state)
        effect = state.get("formal_effect")
        if effect:
            turn = await self._turn(state["student_id"], state["turn_id"])
            turn.result = {**dict(turn.result or {}), "formal_effect": effect}
            await self.db.commit()
        return result

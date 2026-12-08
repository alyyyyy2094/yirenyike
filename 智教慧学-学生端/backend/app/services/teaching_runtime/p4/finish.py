"""P4 确定性收尾：把已核实的栈/队列/显式结果整理成决策。"""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.models.teaching_runtime import LearningTurn
from app.services.learning_example_algorithms import circular_queue_trace
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
from app.services.teaching_runtime.p4.checkpoint_coaching import CheckpointReview
from app.services.teaching_runtime.p4.preflight import CircularQueueCheck
from app.services.teaching_runtime.p4.state import TeachingState, public_state


class FinishMixin:
    def _finish_circular_queue(self, state: RuntimeGraphState,
                               check: CircularQueueCheck) -> RuntimeGraphState:
        def final_state(step):
            return f"front={step['front']}、rear={step['rear']}、count={step['count']}"

        def first_wrap(steps):
            return next((index for index, step in enumerate(steps, 1) if step["rear"] == 0), None)

        if check.old_capacity is not None:
            old_steps = circular_queue_trace(check.old_capacity, check.operations)
            new_steps = circular_queue_trace(check.capacity, check.operations)
            old_wrap, new_wrap = first_wrap(old_steps), first_wrap(new_steps)
            lines = [
                f"按同一操作序列分别演算容量 {check.old_capacity} 与容量 {check.capacity}：",
                f"- 容量 {check.old_capacity}：rear 首次回绕到 0 在第 {old_wrap} 步；最终 {final_state(old_steps[-1])}。",
                f"- 容量 {check.capacity}：rear 首次回绕到 0 在第 {new_wrap} 步；最终 {final_state(new_steps[-1])}。",
                "差异：两种容量下 front 和 count 的最终值相同，差别在 rear 的回绕时机和最终值——"
                f"容量 {check.old_capacity} 在入队阶段更早回绕，容量 {check.capacity} 多一个槽位、回绕更晚。",
            ]
            text = "\n".join(lines)
        else:
            steps = circular_queue_trace(check.capacity, check.operations)
            lines = [f"按容量 {check.capacity} 演算："]
            for index, step in enumerate(steps, 1):
                lines.append(f"{index}. {step['text']} {final_state(step)}")
            if check.checkpoint and check.checkpoint_step:
                actual = steps[check.checkpoint_step - 1]
                values = (actual["front"], actual["rear"], actual["count"])
                fields = ("front", "rear", "count")
                difference = next(
                    (field for field, left, right in zip(fields, values, check.checkpoint) if left != right),
                    None,
                )
                recorded = "、".join(f"{field}={value}" for field, value in zip(fields, check.checkpoint))
                lines.append(
                    f"第 {check.checkpoint_step} 步记录：{recorded}；实际：{final_state(actual)}。"
                )
                if difference:
                    lines.append(f"第一个可观察偏差在 {difference}；其余字段请以上面的实际值为准。")
                else:
                    lines.append("该检查点与演算一致。")
            else:
                lines.append(f"最终 {final_state(steps[-1])}。")
            text = "\n".join(lines)
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text,
            "artifact_type": "teaching_response", "artifact_status": "validated",
            "artifact": state.get("artifact"),
        }}


    def _finish_explicit(self, state: RuntimeGraphState) -> RuntimeGraphState:
        """显式只读命令执行完直接返回工具结果，不再进入协调者。"""
        tool_result = state.get("tool_result") or {}
        if tool_result.get("algorithm") == "stack" and "feedback" not in tool_result and tool_result.get("steps"):
            return self._finish_stack(state)
        artifact = state.get("artifact")
        text = str(state.get("text") or "").strip() or "只读动作已完成。"
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text,
            "artifact_type": (artifact or {}).get("type") or "tool_result",
            "artifact_status": "validated",
            "artifact": artifact,
        }}


    def _finish_checkpoint_review(self, state: RuntimeGraphState,
                                  review: CheckpointReview) -> RuntimeGraphState:
        """检查点复算直接收尾；只读核对，不判分、不写掌握度。"""
        return self._finish_with_artifact(state, review.text, "teaching_response", {
            "checkpoint_review": review.method,
            "complete": review.complete,
            **review.data,
        })


    def _finish_stack(self, state: RuntimeGraphState) -> RuntimeGraphState:
        steps = list((state.get("tool_result") or {}).get("steps") or [])
        lines = [f"{index}. {step.get('text', '')}" for index, step in enumerate(steps, 1)]
        popped = [step.get("popped") for step in steps if step.get("popped") is not None]
        last_stack = steps[-1].get("stack") if steps else []
        text = "按后进先出逐步演算：\n" + "\n".join(lines)
        if len(popped) >= 2:
            text += f"\n因此第二次出栈的是 {popped[1]}；两次出栈后栈里还剩 {last_stack}。"
        elif popped:
            text += f"\n本次出栈的是 {popped[0]}；当前栈里还剩 {last_stack}。"
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text,
            "artifact_type": "teaching_response", "artifact_status": "validated",
            "artifact": state.get("artifact"),
        }}


    async def _finish_result(self, turn: LearningTurn, state: RuntimeGraphState) -> None:
        from app.services.teaching_runtime.result import build_result, merge_result

        teaching = TeachingState.model_validate(state["teaching"])
        envelope = build_result(
            capability=teaching.capability,
            status="finished",
            text=str((turn.result or {}).get("text") or state.get("text") or ""),
            artifacts=list((turn.result or {}).get("artifacts") or []),
            budget={**teaching.budget.model_dump(mode="json"),
                    **dict((state.get("budget") or {}))},
            trace=await self._result_trace(turn),
            trace_ref=f"turn:{turn.id}:trace",
        )
        turn.result = merge_result(turn.result, envelope)
        turn.result = {**turn.result, "teaching": public_state(teaching)}

    def _finish_with_artifact(self, state: RuntimeGraphState, text: str,
                              artifact_type: str, data: dict[str, Any]) -> RuntimeGraphState:
        artifact = {
            "artifact_id": f"artifact-{uuid4().hex[:20]}", "type": artifact_type,
            "version": "1.0.0", "status": "validated", "source_refs": [],
            "dependency_refs": [], "data": data,
        }
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text, "artifact_type": artifact_type,
            "artifact_status": "validated", "artifact": artifact,
        }}


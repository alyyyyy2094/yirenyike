"""P3 LangGraph 节点：决策、工具、等待、成品与失败。"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit
from app.models.learning_run import LearnerCourseState
from app.models.teaching_runtime import LearningEvent, LearningExecution, LearningTurn
from app.services.teaching_runtime.catalog import (
    ExistingFactCardPort,
    ExistingLearningEvidencePort,
    ExistingLearningHistoryPort,
    ExistingLearningMemoryPort,
    ExistingPrerequisiteGapPort,
    ExistingResumableRunsPort,
    ExistingReviewDuePort,
    ExistingStudyPlanPort,
    ExistingVisibleSourcePort,
    MaterialQuoteAdapter,
    OpenReviewAdapter,
    build_readonly_executor,
)
from app.services.teaching_runtime.contracts import (
    CONTRACT_VERSION,
    ErrorCode,
    ToolCall,
    ToolContext,
    ToolResult,
    TurnStatus,
    WaitKind,
    WaitStatus,
)
from app.services.teaching_runtime.model_step import ModelStepDecision
from app.services.teaching_runtime.p3.common import (
    ExecutionLost,
    RuntimeGraphState,
    utcnow,
)


logger = logging.getLogger(__name__)


class NodesMixin:
    async def node_decide(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        resume = state.get("resume")
        if resume and (checkpoint := (resume.get("wait_payload") or {}).get("frame_checkpoint")):
            return await self._resume_frame_checkpoint(turn, state, checkpoint,
                                                       str(resume.get("answer") or ""),
                                                       str(resume.get("selected_option") or ""))
        # P3 回退路径同样提供快排帧级检查点：确定性复算，不依赖模型步。
        if not resume and not state.get("steps"):
            from app.services.teaching_runtime import frame_checkpoint
            user_message = str((turn.input or {}).get("message") or "")
            if frame_checkpoint.looks_like_quick_sort_guess(user_message):
                try:
                    problem = frame_checkpoint.parse_quick_partition(user_message)
                except ValueError:
                    problem = None
                if problem is not None and await self._checkpoint_pilot_allowed(turn, state):
                    return await self._start_frame_checkpoint(
                        turn, state, problem.model_dump(),
                        field=frame_checkpoint.field_for(user_message),
                    )
        if focus := (state.get("task_context") or {}).get("reading_focus"):
            return await self._reading_fallback(state, focus)
        if state.get("tool_result") is not None:
            return await self._decide_after_tool(state)
        command = state.get("command") or {"kind": "auto", "arguments": {}}
        resume = state.get("resume")
        if resume:
            merged = self._merge_resume(command, resume)
            if merged.get("kind") == "wait_more":
                return await self._wait_state(turn, state, merged)
            command = merged
        kind = command.get("kind") or "auto"
        if kind == "note":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": str(command.get("arguments", {}).get("text") or state.get("message") or "已记录。"),
                "artifact_type": "note", "artifact_status": "validated",
            }}
        if kind == "auto":
            if not settings.TEACHING_RUNTIME_MODEL_STEP_ENABLED:
                return {**state, "phase": "decided", "decision": {
                    "kind": "finish",
                    "text": "教学运行时 P3 只读骨架已接收这条消息。开放教学策略将在 P4 接入；"
                            "当前可用只读动作验证事件、等待和恢复，不会创建任务或写学习账本。",
                    "artifact_type": "runtime_note", "artifact_status": "draft",
                }}
            await self.renew_lease(
                turn.id, owner=str(state.get("lease_owner") or turn.lease_owner or ""),
                generation=int(state.get("generation", 0)),
            )
            try:
                decision = await asyncio.wait_for(
                    self.model_step.decide(
                        student=state["student_id"], course_id=state["course_id"],
                        message=state.get("message", ""), command=command,
                    ),
                    timeout=self._call_timeout(state, settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS),
                )
            except TimeoutError:
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_UNAVAILABLE.value,
                    "message": "模型步超过本次回合剩余时间，已保留已完成结果，请稍后重试。",
                }}
            except Exception as exc:  # 模型不可用不伪装成教学结论
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_UNAVAILABLE.value,
                    "message": f"模型步暂不可用：{str(exc)[:200]}",
                }}
            return await self._decision_state(turn, state, decision)
        if kind == "finish":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": str(command.get("arguments", {}).get("text") or "已结束本轮。"),
                "artifact_type": "note", "artifact_status": "validated",
            }}
        decision = self._tool_decision(kind, dict(command.get("arguments") or {}), state)
        return await self._decision_state(turn, state, decision)

    async def _decision_state(
        self, turn: LearningTurn, state: RuntimeGraphState, decision: ModelStepDecision
    ) -> RuntimeGraphState:
        if decision.kind == "wait":
            return await self._wait_state(turn, state, {
                "wait_kind": decision.wait_kind or WaitKind.CLARIFICATION.value,
                "prompt": decision.prompt or "请补充继续所需的信息。",
                "binding": decision.binding or {},
                "wait_payload": decision.wait_payload or {},
            })
        if decision.kind == "fail":
            return {**state, "phase": "failed", "error": {
                "code": decision.error_code or ErrorCode.INTERNAL.value,
                "message": decision.message or "模型步失败",
            }}
        if decision.kind == "finish":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": decision.text or "本轮已结束。",
                "artifact_type": "model_note", "artifact_status": "draft",
            }}
        return {**state, "phase": "decided", "decision": {
            "kind": "tool", "name": decision.tool, "arguments": decision.arguments or {},
            "tool_call_id": f"call-{uuid4().hex[:16]}",
        }}

    def _tool_decision(self, kind: str, arguments: dict[str, Any], state: RuntimeGraphState) -> ModelStepDecision:
        missing = self._missing_fields(kind, arguments)
        if missing:
            return ModelStepDecision(
                kind="wait", wait_kind=WaitKind.CLARIFICATION.value,
                prompt=self._missing_prompt(missing),
                binding={"tool": kind, "arguments": arguments, "missing": missing},
                wait_payload={"tool": kind, "arguments": arguments, "missing": missing},
            )
        return ModelStepDecision(kind="tool", tool=kind, arguments=arguments)

    @staticmethod
    def _missing_fields(kind: str, arguments: dict[str, Any]) -> list[str]:
        required = {
            "read_learning_evidence": ["section_uid"],
            "read_visible_source": ["section_uid"],
            "find_reference": ["query"],
            "find_exercise": ["section_code"],
            "list_resumable_runs": [],
            "simulate_example": ["algorithm"],
            "compare_trace": ["algorithm"],
        }.get(kind, [])
        missing = [key for key in required if not arguments.get(key)]
        if kind in {"simulate_example", "compare_trace"} and not missing:
            algorithm = arguments.get("algorithm")
            if algorithm == "huffman" and not arguments.get("weights"):
                missing.append("weights")
            elif algorithm == "bfs" and (not arguments.get("edges") or not arguments.get("start")):
                missing.append("edges" if not arguments.get("edges") else "start")
            elif algorithm == "circular_queue" and (
                arguments.get("capacity") is None or arguments.get("operations") is None
            ):
                missing.append("capacity" if arguments.get("capacity") is None else "operations")
            elif algorithm == "stack" and not arguments.get("stack_operations"):
                missing.append("stack_operations")
            elif algorithm == "quick_partition" and not arguments.get("values"):
                missing.append("values")
            elif algorithm in {"tree_inorder", "tree_traversal"} and (
                not arguments.get("root") or not arguments.get("children")
            ):
                missing.append("root" if not arguments.get("root") else "children")
            elif algorithm == "binary_search" and (
                not arguments.get("values") or arguments.get("target") is None
            ):
                missing.append("values" if not arguments.get("values") else "target")
            elif algorithm == "sequential_list" and (
                not arguments.get("values") or not arguments.get("list_operations")
            ):
                missing.append("values" if not arguments.get("values") else "list_operations")
            elif algorithm == "complexity_growth" and not arguments.get("values"):
                missing.append("values")
            elif algorithm == "kruskal" and not arguments.get("weighted_edges"):
                missing.append("weighted_edges")
            elif algorithm == "bst" and not arguments.get("values"):
                missing.append("values")
            elif algorithm == "shortest_path" and (
                not arguments.get("weighted_edges") or not arguments.get("start")
            ):
                missing.append("weighted_edges" if not arguments.get("weighted_edges") else "start")
            if kind == "compare_trace" and not arguments.get("checkpoints"):
                missing.append("checkpoints")
        return missing

    @staticmethod
    def _missing_prompt(missing: list[str]) -> str:
        names = {
            "section_uid": "小节稳定 UID（例如 6.3 节点）",
            "query": "检索关键词",
            "section_code": "小节编号（例如 6.3）",
            "algorithm": "演算类型（huffman、bfs、circular_queue、tree_inorder、tree_traversal、stack、quick_partition、binary_search、shortest_path）",
            "weights": "3～6 个正整数权值，例如 [5,7,10]",
            "edges": "无向边表，例如 [[\"A\",\"B\"],[\"B\",\"C\"]]",
            "weighted_edges": "带权边表，例如 [[\"A\",\"B\",2],[\"B\",\"D\",4]]",
            "start": "起点字母",
            "target": "折半查找目标值",
            "target_vertex": "最短路径终点字母（可选）",
            "capacity": "循环队列容量",
            "operations": "操作序列，正整数入队、null 出队",
            "stack_operations": '栈操作序列，如 ["push:A","push:B","pop"]',
            "values": "有序/待划分数组，如 [5,3,8,4,2]",
            "list_operations": "顺序表操作，如 insert:2:25、delete:3、append:9、get:1",
            "root": "二叉树根节点",
            "children": "每个节点的左右孩子，如 {\"A\":{\"left\":\"B\",\"right\":\"C\"}}",
            "checkpoints": "学生已记录的检查点，如 [{\"step\":3,\"queue\":[\"D\"]}]",
        }
        return "请补充" + "、".join(names.get(key, key) for key in missing) + "。"

    async def _result_trace(self, turn: LearningTurn) -> list[dict[str, Any]]:
        from app.services.teaching_runtime.trace import trace_entries

        rows = (await self.db.execute(
            select(LearningEvent).where(LearningEvent.turn_id == turn.id)
            .order_by(LearningEvent.seq.desc()).limit(200)
        )).scalars().all()
        return trace_entries([{"type": row.type, "data": row.payload} for row in reversed(rows)])

    async def _wait_state(
        self, turn: LearningTurn, state: RuntimeGraphState, wait_decision: dict[str, Any]
    ) -> RuntimeGraphState:
        await self._ensure_execution_right(
            turn, int(state.get("generation", 0)),
            owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            execution_id=turn.execution_id,
        )
        wait_id = f"wait-{uuid4().hex[:20]}"
        wait_kind = str(wait_decision.get("wait_kind") or WaitKind.CLARIFICATION.value)
        provisional = list(state.get("provisional_views") or [])
        if provisional and wait_kind == WaitKind.LEARNER_ANSWER.value:
            for artifact_id in provisional:
                await self._event(turn, "lesson_view_retracted", {
                    "artifact_id": artifact_id, "reason": "learner_answer_wait",
                }, commit=False)
            state = {**state, "provisional_views": []}
        binding = dict(wait_decision.get("binding") or {})
        payload = dict(wait_decision.get("wait_payload") or {})
        if state.get("pending_actions"):
            payload["pending_actions"] = state["pending_actions"]
        if state.get("current_action"):
            payload["current_action"] = state["current_action"]
        if state.get("plan_hints_only"):
            payload["plan_hints_only"] = True
        if state.get("hints_only"):
            payload["hints_only"] = True
        prompt = str(wait_decision.get("prompt") or "请补充继续所需的信息。")
        options = [dict(item) for item in (wait_decision.get("options") or []) if isinstance(item, dict)]
        allow_free_text = bool(wait_decision.get("allow_free_text", True))
        free_text_label = str(wait_decision.get("free_text_label") or "以上都不合适，自己说")[:80]
        turn.wait_id = wait_id
        turn.wait_kind = wait_kind
        turn.wait_status = WaitStatus.OPEN.value
        turn.wait_payload = {
            "prompt": prompt, "binding": binding, **payload,
            "options": options[:4], "allow_free_text": allow_free_text,
            "free_text_label": free_text_label,
        }
        turn.wait_expires_at = utcnow() + timedelta(hours=1)
        turn.status = TurnStatus.WAITING.value
        from app.services.teaching_runtime.result import build_result, merge_result

        turn.updated_at = utcnow()
        await self._event(
            turn, "wait",
            {"wait_id": wait_id, "kind": turn.wait_kind, "prompt": prompt,
             "binding": binding, "options": options[:4],
             "allow_free_text": allow_free_text, "free_text_label": free_text_label},
            commit=False,
        )
        artifacts = list(state.get("artifacts") or [])
        envelope = build_result(
            capability=str(state.get("capability") or "tutor"), status="waiting",
            text="\n\n".join(state.get("partial_replies") or []), artifacts=artifacts,
            budget=state.get("budget"), trace=await self._result_trace(turn), trace_ref=f"turn:{turn.id}:trace",
        )
        turn.result = merge_result({"artifacts": artifacts}, envelope)
        await checkpoint_or_commit(self.db)
        return {**state, "phase": "waiting", "wait_id": wait_id, "status": TurnStatus.WAITING.value}

    def _merge_resume(self, command: dict[str, Any], resume: dict[str, Any]) -> dict[str, Any]:
        wait_payload = dict(resume.get("wait_payload") or {})
        tool = wait_payload.get("tool")
        arguments = dict(wait_payload.get("arguments") or {})
        missing = list(wait_payload.get("missing") or [])
        if not tool or not missing:
            return {"kind": "note", "arguments": {"text": str(resume.get("answer") or "已补充。")}}
        answer = str(resume.get("answer") or "").strip()
        if not answer:
            return {"kind": "wait_more", "prompt": self._missing_prompt(missing), "binding": wait_payload,
                    "wait_payload": wait_payload}
        field = missing[0]
        if field in ("weights", "edges", "operations"):
            try:
                arguments[field] = json.loads(answer)
            except json.JSONDecodeError:
                return {"kind": "wait_more", "prompt": "请用 JSON 数组补充该字段。", "binding": wait_payload,
                        "wait_payload": wait_payload}
        elif field in ("capacity", "limit"):
            try:
                arguments[field] = int(answer)
            except ValueError:
                return {"kind": "wait_more", "prompt": "请补充一个整数。", "binding": wait_payload,
                        "wait_payload": wait_payload}
        else:
            arguments[field] = answer
        remaining = [key for key in missing[1:] if not arguments.get(key)]
        if remaining:
            payload = {**wait_payload, "arguments": arguments, "missing": remaining}
            return {"kind": "wait_more", "prompt": self._missing_prompt(remaining), "binding": payload,
                    "wait_payload": payload}
        return {"kind": tool, "arguments": arguments}

    async def _decide_after_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        error = state.get("tool_error")
        if error:
            return {**state, "phase": "failed", "error": error}
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": state.get("text") or "只读动作已完成。",
            "artifact_type": state.get("artifact", {}).get("type") if state.get("artifact") else "tool_result",
            "artifact_status": "validated", "artifact": state.get("artifact"),
        }}

    def _tool_result_differences(self, state, name, arguments, data) -> list[str]:
        return []

    async def _reject_mismatched_tool(self, turn, state, name, arguments, data, differences):
        await self._event(turn, "tool_error", {"name": name, "code": "DEMO_INTENT_MISMATCH",
                                               "fields": differences}, commit=False)
        return {**state, "phase": "tool_done", "tool_result": None, "artifact": None, "text": "",
                "tool_error": {"code": "DEMO_INTENT_MISMATCH", "fields": differences,
                               "actual": {"algorithm": (data or arguments).get("algorithm"),
                                          "method": (data or arguments).get("method"), "arguments": arguments}},
                "steps": int(state.get("steps", 0)) + 1}

    async def node_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        decision = state.get("decision") or {}
        name = decision.get("name")
        arguments = dict(decision.get("arguments") or {})
        if not name:
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.INTERNAL.value, "message": "运行时缺少动作名"}}
        if name in {"read_learning_evidence", "read_visible_source", "read_fact_card",
                    "list_resumable_runs", "read_learning_history", "read_learning_memory",
                    "read_review_due", "read_study_plan"}:
            arguments.setdefault("course_id", state["course_id"])
        if name == "read_learning_memory":
            task_section = str((state.get("task_context") or {}).get("section_uid") or "")
            if task_section:
                arguments.setdefault("section_uid", task_section)
        if name == "trace_prerequisite_gap":
            arguments.setdefault("course_id", state["course_id"])
            task = state.get("task_context") or {}
            if task.get("section_uid"):
                arguments.setdefault("section_uid", task["section_uid"])
            if task.get("node_uid"):
                arguments.setdefault("node_uid", task["node_uid"])
            if not arguments.get("node_uid"):
                goal = (state.get("teaching") or {}).get("goal") or {}
                scope = str(goal.get("scope") or "")
                node_uid = goal.get("node_uid") or (
                    scope[5:] if scope.startswith("node:") else "")
                if node_uid:
                    arguments["node_uid"] = node_uid
        if differences := self._tool_result_differences(state, name, arguments, None):
            return await self._reject_mismatched_tool(turn, state, name, arguments, None, differences)
        section_uid = arguments.get("section_uid")
        personalization = await self._personalization(state["student_id"], state["course_id"])
        independent_check = await self._independent_check(state["student_id"], state["course_id"], state=state)
        ctx = ToolContext(
            student_id=state["student_id"], course_id=state["course_id"],
            subject_id=str(state.get("subject_id") or "data_structures"),
            section_uid=str(section_uid) if section_uid else None,
            personalization_enabled=personalization,
            independent_check_active=independent_check,
            turn_id=turn.id, execution_id=turn.execution_id,
            trace_id=turn.id, revision=int(turn.revision or 0),
            generation=int(state.get("generation", 0)), schema_version=CONTRACT_VERSION,
        )
        executor = build_readonly_executor(
            ExistingLearningEvidencePort(self.db, state["student_id"]),
            ExistingVisibleSourcePort(self.db, state["student_id"]),
            ExistingResumableRunsPort(self.db, state["student_id"]),
            history_port=ExistingLearningHistoryPort(self.db, state["student_id"]),
            memory_port=ExistingLearningMemoryPort(self.db, state["student_id"]),
            review_port=ExistingReviewDuePort(self.db, state["student_id"]),
            study_plan_port=ExistingStudyPlanPort(self.db, state["student_id"]),
            material_quote_adapter=MaterialQuoteAdapter(self.db, turn),
            open_review_adapter=OpenReviewAdapter(self.db, turn),
            fact_card_port=ExistingFactCardPort(self.db, state["student_id"]),
            prerequisite_gap_port=ExistingPrerequisiteGapPort(self.db, state["student_id"]),
        )
        call = ToolCall(
            tool_call_id=str(decision.get("tool_call_id") or f"call-{uuid4().hex[:16]}"),
            name=name, version="1.0.0", arguments=arguments,
        )
        await self._event(turn, "tool_started", {"name": name, "arguments": arguments}, commit=True)
        if not await self.renew_lease(
            turn.id, owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            generation=int(state.get("generation", 0)),
        ):
            raise ExecutionLost("租约续期失败，执行权已转移")
        try:
            result: ToolResult = await asyncio.wait_for(
                executor.execute(call, ctx),
                timeout=self._call_timeout(state, settings.TEACHING_RUNTIME_TOOL_TIMEOUT_SECONDS),
            )
        except TimeoutError:
            await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
            error = {"code": ErrorCode.TOOL_TIMEOUT.value, "message": "工具调用超过本次回合剩余时间"}
            await self._event(turn, "tool_error", {"name": name, **error}, commit=False)
            return {**state, "phase": "tool_done", "tool_error": error,
                    "steps": int(state.get("steps", 0)) + 1}
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        if not result.ok:
            error = result.error.model_dump(mode="json") if result.error else {
                "code": ErrorCode.INTERNAL.value, "message": "工具失败"}
            await self._event(turn, "tool_error", {"name": name, **error}, commit=False)
            return {**state, "phase": "tool_done", "tool_error": error, "steps": int(state.get("steps", 0)) + 1}
        data = result.data or {}
        if differences := self._tool_result_differences(state, name, arguments, data):
            return await self._reject_mismatched_tool(turn, state, name, arguments, data, differences)
        text, artifact = self._artifact(name, data, state, decision)
        if (name == "simulate_example" and arguments.get("mode", "demonstrate") == "demonstrate"
                and not arguments.get("comparison")):
            from app.services.learning_interactive_examples import public_parameters
            artifact["data"] = {**data, "parameters": public_parameters(arguments)}
        await self._event(turn, "tool_finished", {
            "name": name, "duration_ms": result.duration_ms,
            "source_count": 1 if name == "read_visible_source" else len(data.get("sources") or []),
        }, commit=False)
        await self._event(turn, "artifact_validated", {
            "artifact_id": artifact["artifact_id"], "type": artifact["type"],
            "status": artifact["status"], "data": artifact.get("data", {}),
        }, commit=False)
        if (name == "simulate_example" and arguments.get("mode", "demonstrate") == "demonstrate"
                and turn.conversation_id.startswith("chat-")
                and state.get("capability") in {"demo", "tutor"}
                and not state.get("hints_only") and not state.get("plan_hints_only")
                and not state.get("current_action") and not state.get("pending_actions")
                and re.search(r"演示|画|过程|演算", str(state.get("message") or ""))):
            from app.services.teaching_runtime.lesson import event_visual
            if visual := event_visual(artifact):
                await self._event(turn, "lesson_view_ready", {
                    "visual": visual, "provisional": True,
                }, commit=False)
                state["provisional_views"] = [
                    *(state.get("provisional_views") or []), artifact["artifact_id"],
                ]
        await checkpoint_or_commit(self.db)
        return {
            **state, "phase": "tool_done", "tool_result": data, "tool_error": None,
            "text": text, "artifact": artifact, "steps": int(state.get("steps", 0)) + 1,
        }

    async def _personalization(self, student: int, course_id: int) -> bool:
        row = await self.db.get(LearnerCourseState, (student, course_id))
        return bool(row.personalization) if row is not None else True

    async def _independent_check(self, student: int, course_id: int, *, state: RuntimeGraphState | None = None) -> bool:
        """当前是否有未受助独立验证；与工作台共用同一守卫。"""
        from app.services.learning_tool_registry import guard_independent

        ordinary = bool(state and str(state.get("conversation_id") or "").startswith("chat-")
                        and state.get("task_context_provided") and not (state.get("task_context") or {}).get("run_id"))
        try:
            await guard_independent(self.db, student, course_id, exposed_only=ordinary)
        except HTTPException as exc:
            if exc.status_code == 409:
                return True
            raise
        return False

    async def _checkpoint_pilot_allowed(self, turn, state: RuntimeGraphState) -> bool:
        """对话检查点开关与范围守卫；P3/P4 共用。"""
        return (
            settings.TEACHING_RUNTIME_CHECKPOINT_PILOT != "off"
            and turn.conversation_id.startswith("chat-")
            and not (state.get("task_context") or {}).get("run_id")
            and not state.get("current_action")
            and not state.get("pending_actions")
            and not (turn.input or {}).get("material")
            and not await self._independent_check(turn.stu_id, state["course_id"], state=state)
        )

    async def _start_frame_checkpoint(self, turn, state, arguments, field=None):
        """在快排视图上出单题预测：作答前只给初态，答案由服务端复算。"""
        from app.services import learning_interactive_examples as interactive
        from app.services.teaching_runtime import frame_checkpoint

        if not await self._checkpoint_pilot_allowed(turn, state):
            return await self._wait_state(turn, state, {
                "wait_kind": WaitKind.CLARIFICATION.value,
                "prompt": "当前活动不开放检查点；可以继续原有学习流程。",
                "binding": {"capability": "practice"},
                "wait_payload": {"frame_checkpoint_input": True},
            })
        try:
            checkpoint, data = frame_checkpoint.build_checkpoint(arguments, field=field)
        except (KeyError, TypeError, ValueError) as exc:
            return await self._wait_state(turn, state, {
                "wait_kind": WaitKind.CLARIFICATION.value,
                "prompt": (str(exc) or "请补充待划分的数组和枢轴。")[:350],
                "binding": {"capability": "practice"},
                "wait_payload": {"frame_checkpoint_input": True},
            })
        _, artifact = self._artifact("simulate_example", data, state, {})
        artifact["data"] = {
            **data, "parameters": interactive.public_parameters(checkpoint["parameters"]),
        }
        state = {**state, "capability": "practice",
                 "artifacts": [*(state.get("artifacts") or []), artifact]}
        return await self._frame_checkpoint_wait(
            turn, state, checkpoint, "先想一想，再点选或填写答案。",
        )

    async def _frame_checkpoint_wait(self, turn, state, checkpoint, feedback):
        return await self._wait_state(turn, {**state, "capability": "practice", "partial_replies": [feedback]}, {
            "wait_kind": WaitKind.LEARNER_ANSWER.value,
            "prompt": f"{feedback}\n\n{checkpoint['prompt']}"[:500],
            "binding": {"capability": "practice", "frame_checkpoint": "先想一想"},
            "wait_payload": {"frame_checkpoint": checkpoint},
            "options": checkpoint.get("options") or [],
            "allow_free_text": True,
            "free_text_label": "输入数值或「无」，也可以点选",
        })

    async def _resume_frame_checkpoint(self, turn, state, checkpoint, answer, selected):
        from app.services import learning_interactive_examples as interactive
        from app.services.teaching_runtime import frame_checkpoint

        raw = str(selected or answer or "").strip()
        try:
            graded = frame_checkpoint.grade_checkpoint(checkpoint, raw)
        except (KeyError, TypeError, ValueError):
            text = "这道检查点的版本已变化，请重新发起一次。"
            return {**state, "phase": "decided", "capability": "practice", "text": text, "decision": {
                "kind": "finish", "text": text, "artifact_type": "teaching_response", "artifact_status": "draft",
            }}
        if graded is None:
            return await self._frame_checkpoint_wait(
                turn, state, checkpoint, "请点选一个选项，或只填写一个数值/「无」。",
            )
        expected, data, correct = graded["expected"], graded["data"], graded["correct"]
        reply = ("这一步答对了：" if correct else "先核对这一步：")
        reply += f"复算得到 {'、'.join(expected)}。" + (
            "下面是完整一趟划分。" if correct else "对照完整一趟划分，看看差异从哪一步开始。"
        )
        _, artifact = self._artifact("simulate_example", data, state, {})
        artifact["data"] = {
            **data, "parameters": interactive.public_parameters(graded["parameters"]),
        }
        return {**state, "phase": "decided", "capability": "practice", "text": reply,
                "artifact": artifact,
                "artifacts": [*(state.get("artifacts") or []), artifact],
                "decision": {"kind": "finish", "text": reply, "artifact_type": artifact["type"],
                             "artifact_status": "validated", "artifact": artifact}}

    def _artifact(
        self, name: str, data: dict[str, Any], state: RuntimeGraphState, decision: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        artifact_id = f"artifact-{uuid4().hex[:20]}"
        source_refs = [f"tool:{name}:1.0.0"]
        if name == "read_learning_evidence":
            text = (
                f"本人小节证据：{data.get('section_name', '')}（{data.get('status', '')}）。"
                f"最近错题 {len(data.get('recent_errors') or [])} 条，"
                f"卡点 {len(data.get('stuck_points') or [])} 条。"
            )
        elif name == "find_reference":
            sources = data.get("sources") or []
            titles = "、".join(item["title"] for item in sources[:5] if item.get("title"))
            text = f"公开资料索引\n\n{titles}" if titles else (
                data.get("clarification") or "没有找到匹配的公开资料。"
            )
            if data.get("online_status") == "unavailable":
                text += "\n\n在线检索暂时连不上。" + ("可先打开已登记的资料。" if sources else "可以稍后重试。")
            elif data.get("online_status") == "empty":
                text += "\n\n在线暂未找到匹配的原站入口。"
            elif data.get("online_status") == "disabled":
                text += "\n\n当前环境未开启在线检索。"
            elif data.get("online_status") == "no_topic" and not sources:
                text = "请补充想查的算法、具体问题或教材小节，例如“快速排序的双指针交换”。"
        elif name == "find_exercise":
            exercises = data.get("exercises") or []
            collections = data.get("collections") or []
            text = f"找到 {len(exercises)} 条题库记录和 {len(collections)} 个外部练习入口。"
        elif name == "demonstrate_method":
            text = f"用一道固定例子演示{data.get('label', '')}。\n\n{data.get('summary', '')}"
        elif name == "demonstrate_process":
            text = "可以逐步查看下方的算法过程。"
        elif name == "analyze_quantitative":
            text = str(data.get("summary") or "")
        elif name == "verify_material_quotes":
            source_refs.append(f"attachment:{data['source_turn']}")
            found = sum(item["found"] for item in data["findings"])
            text = f"在附件摘录中逐字核对了 {len(data['findings'])} 条引文，其中 {found} 条能定位。"
        elif name == "review_open_answer":
            source_refs.append(f"learner-answer:{data['source_turn']}")
            text = "根据你的作答给出了逐项修改建议，供你修改和复核。"
        elif name == "simulate_example" and data.get("process_steps"):
            text = str(data.get("description") or "") + "\n\n可在下方逐步查看拆分和合并。"
        elif name == "simulate_example":
            feedback = data.get("feedback")
            feedback_text = ""
            if isinstance(feedback, dict):
                feedback_text = (
                    "回答正确。" if feedback.get("correct")
                    else f"回答不正确，应为 {feedback.get('expected')}。"
                )
            if data.get("algorithm") == "tree_inorder":
                lines = []
                for index, step in enumerate((data.get("steps") or [])[:8], 1):
                    lines.append(
                        f"{index}. {step.get('action', '')} {step.get('node', '')}；"
                        f"栈={step.get('stack', [])}；已访问={step.get('visited', [])}"
                    )
                text = f"{data.get('description', '')}\n\n" + "\n".join(lines)
            elif data.get("algorithm") == "circular_queue":
                lines = []
                for index, step in enumerate((data.get("steps") or [])[:8], 1):
                    lines.append(
                        f"{index}. {step.get('text', '')}；front={step.get('front')}、"
                        f"rear={step.get('rear')}、count={step.get('count')}"
                    )
                text = f"{data.get('description', '')}\n\n" + "\n".join(lines)
            elif data.get("algorithm") == "tree_traversal":
                text = (
                    f"{data.get('description', '')}\n\n"
                    f"先序：{'、'.join(data.get('preorder') or [])}\n"
                    f"中序：{'、'.join(data.get('inorder') or [])}\n"
                    f"后序：{'、'.join(data.get('postorder') or [])}"
                )
                first = data.get("first_difference")
                if first:
                    text += f"\n首个差异：第 {first.get('index') + 1} 位，先序 {first.get('preorder')}，中序 {first.get('inorder')}。"
            elif data.get("algorithm") == "binary_search":
                lines = []
                for index, step in enumerate((data.get("steps") or [])[:8], 1):
                    lines.append(f"{index}. {step.get('text', '')}")
                text = f"{data.get('description', '')}\n\n" + "\n".join(lines)
            elif data.get("algorithm") == "shortest_path":
                lines = [
                    f"第 {index} 步：{step.get('label', '')}；" +
                    "、".join(f"{vertex}={step.get('distances', {}).get(vertex)}" for vertex in (data.get("nodes") or []))
                    for index, step in enumerate((data.get("steps") or [])[:8])
                ]
                route = data.get("routes", {}).get(data.get("target") or "", [])
                text = (
                    f"{data.get('description', '')}\n\n" + "\n".join(lines) +
                    f"\n目标 {data.get('target')}：{' → '.join(route) if route else '不可达'}；距离 {data.get('distance')}。"
                )
            elif data.get("algorithm") == "critical_path":
                times = "、".join(f"{node}（{data['earliest'][node]} / {data['latest'][node]}）"
                                 for node in data["order"])
                activities = "、".join(f"{start}→{end}（{duration}）"
                                     for start, end, duration in data["critical_edges"])
                text = (
                    f"{data['description']}\n\n按拓扑序正推最早时间，逆拓扑序倒推最迟时间。"
                    f"各事件的最早 / 最迟时间为 {times}。\n\n"
                    f"零时差的关键活动为 {activities}。关键活动的工期延误会推迟整个工程。"
                )
            elif data.get("algorithm") == "huffman":
                text = (
                    f"{data.get('description', '')}\n\nWPL={data.get('wpl')}；编码："
                    + "、".join(f"{key}={value}" for key, value in (data.get("codes") or {}).items())
                )
            else:
                text = f"{data.get('description', '')}\n\n" + "\n".join(
                    f"{index}. {step.get('text', '')}" for index, step in enumerate((data.get("steps") or [])[:8], 1)
                )
            if feedback_text:
                text = feedback_text + "\n\n" + text
        elif name == "compare_trace":
            status = data.get("status")
            if status == "difference":
                text = (
                    f"检查点核对：第 {data.get('step')} 步的 {data.get('field')} 不一致；"
                    f"你记录 {data.get('chosen')}，应为 {data.get('expected')}。"
                )
            elif status == "observed_match":
                text = "检查点核对：已记录步骤均一致。"
            else:
                text = "检查点核对：还没有可核对的步骤，请补充步号、队列或栈内容。"
        elif name == "read_visible_source":
            text = str(data.get("content") or "")
        elif name == "read_fact_card":
            concept = str(data.get("concept") or "")
            cards = data.get("cards") or []
            for item in data.get("evidence") or []:
                if item.get("chunk_id") is not None:
                    source_refs.append(f"chunk:{item['chunk_id']}")
            if not data.get("found"):
                text = str(data.get("message") or "图谱中没有该概念的事实卡。")
                suggestions = data.get("suggestions") or []
                if suggestions:
                    text += "候选：" + "、".join(suggestions[:6])
            elif not cards:
                text = f"{concept} 暂无事实卡；请改用教材切片，不要补造。"
            else:
                card = cards[0]
                complexity = card.get("complexity") or {}
                evidence = data.get("evidence") or []
                evidence_text = "\n".join(
                    f"[课程讲义 chunk {item.get('chunk_id')}] {str(item.get('quote') or '')[:300]}"
                    for item in evidence[:3]
                ) or "无逐字证据"
                def _clip(items, limit: int) -> str:
                    values = [str(item)[:80] for item in (items or [])[:limit]]
                    return "；".join(values) or "无"
                text = (
                    f"{concept} 事实卡（{data.get('review_status') or 'unreviewed'}）："
                    f"{card.get('summary', '')}\n"
                    f"【课程讲义原文，仅以下 quote 可逐字引用；不是出版教材】\n{evidence_text}\n"
                    f"【事实卡字段，不是教材原文】\n"
                    f"条件：{_clip(card.get('conditions'), 3)}\n"
                    f"步骤：{_clip(card.get('steps'), 4)}\n"
                    f"不变量：{_clip(card.get('invariants'), 3)}\n"
                    f"常见错误：{_clip(card.get('common_errors'), 3)}\n"
                    f"时间：{complexity.get('time', '')}；空间：{complexity.get('space', '')}\n"
                    "引用时须同时给出 chunk_id 和原文；只能引用 quote 中实际出现的文字，不得把事实卡字段标成课程讲义原文。"
                )
        elif name == "list_resumable_runs":
            text = f"本人可续接任务 {len(data.get('runs') or [])} 条。"
        elif name == "read_learning_history":
            session = data.get("session") or {}
            profile = data.get("profile") or {}
            text = (
                f"本人最近 {session.get('turn_count', 0)} 个回合；"
                f"薄弱概念 {len(profile.get('weak_concepts') or [])} 个；"
                f"教学备注 {len(profile.get('teaching_notes') or [])} 条。"
            )
        elif name == "read_learning_memory":
            items = data.get("items") or []
            anchor = data.get("anchor") or {}
            if items:
                text = (f"本人该检查点记忆 {len(items)} 条（匹配层级 {anchor.get('matched_level', 'none')}）；"
                        "这些是学生个人教学记忆，不是教材证据或掌握度结论。")
            else:
                text = "本人该检查点暂无记录；无记录不代表学生不会，不据此推断掌握或缺口。"
        elif name == "read_review_due":
            text = f"本人到期复习项 {int(data.get('due') or len(data.get('items') or []))} 条。"
        elif name == "read_study_plan":
            text = f"本人当前学习路线 {len(data.get('plans') or [])} 条；只读，不创建任务。"
        else:
            text = str(data)
        artifact = {
            "artifact_id": artifact_id, "type": name, "version": "1.0.0",
            "status": "draft" if name in {"review_open_answer", "demonstrate_process"} else "validated",
            "source_refs": source_refs, "dependency_refs": [],
            "data": data,
        }
        return text, artifact

    async def node_finish(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        decision = state.get("decision") or {}
        text = str(decision.get("text") or state.get("text") or "本轮已结束。")
        if state.get("partial_replies"):
            text = "\n\n".join([*state["partial_replies"], text])
        artifact = decision.get("artifact") or state.get("artifact")
        artifacts = list(state.get("artifacts") or [])
        if artifact and artifact.get("artifact_id") not in {item.get("artifact_id") for item in artifacts}:
            artifacts.append(artifact)
        elif not artifact and decision.get("artifact_type"):
            artifacts.append({
                "artifact_id": f"artifact-{uuid4().hex[:20]}",
                "type": decision.get("artifact_type"), "version": "1.0.0",
                "status": decision.get("artifact_status", "draft"),
                "source_refs": [], "dependency_refs": [], "data": {},
            })
        turn.result = {"text": text, "artifacts": artifacts, "submitted": False}
        from app.services.teaching_runtime.result import build_result, merge_result

        envelope = build_result(
            capability=str(state.get("capability") or "tutor"),
            status="finished", text=text, artifacts=artifacts,
            budget=dict(state.get("budget") or {}),
            trace_ref=f"turn:{turn.id}:trace",
        )
        turn.result = merge_result(turn.result, envelope)
        turn.status = TurnStatus.FINISHED.value
        turn.finished_at = utcnow()
        turn.updated_at = utcnow()
        await self._event(turn, "text_delta", {"text": text}, commit=False)
        if decision.get("artifact_type") == "model_note":
            await self._event(turn, "artifact_draft", {"type": decision.get("artifact_type"), "text": text}, commit=False)
        from app.services.teaching_runtime.lesson import lesson_anchors, project_lesson
        projected = project_lesson(
            turn.result, str((turn.input or {}).get("message") or ""),
            (turn.input or {}).get("visual_focus"),
        )
        lesson = (projected.get("render_hints") or {}).get("lesson")
        visuals = lesson.get("visuals") if isinstance(lesson, dict) else None
        if visuals and isinstance(visuals[0], dict) and not state.get("provisional_views"):
            await self._event(turn, "lesson_view_ready", {
                "visual": visuals[0],
                "visuals": visuals,
                "anchors": lesson_anchors(lesson, visuals),
                "lesson_version": lesson.get("version"),
                "provisional": False,
            }, commit=False)
        await self._event(turn, "capability_finished", {
            "capability": str(state.get("capability") or "tutor"),
            "status": "finished",
        }, commit=False)
        await self._event(turn, "turn_finished", {"status": "finished"}, commit=False)
        await self._finish_result(turn, state)
        await checkpoint_or_commit(self.db)
        return {**state, "phase": "finished", "status": TurnStatus.FINISHED.value, "text": text, "artifacts": artifacts}

    async def _finish_result(self, turn: LearningTurn, state: RuntimeGraphState) -> None:
        """子运行时在同一事务内补齐终态字段，供事件订阅方立即读取。"""

    async def node_fail(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        error = state.get("error") or {"code": ErrorCode.INTERNAL.value, "message": "运行时失败"}
        execution = await self.db.get(LearningExecution, turn.execution_id) if turn.execution_id else None
        await self._finalize_failed(
            turn, execution, error.get("code", ErrorCode.INTERNAL.value), error.get("message", "运行时失败"), state=state,
            expected_generation=int(state.get("generation", 0)),
            owner=str(state.get("lease_owner") or turn.lease_owner or ""),
        )
        return {**state, "phase": "failed", "status": TurnStatus.FAILED.value, "error": error}

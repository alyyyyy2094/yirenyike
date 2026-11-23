"""P4 教学运行时：在 P3 持久回合上增加教学状态、协调者多步循环与专家节点。

只使用一个根图；工具/专家返回后统一回到协调者，不复制第二套循环。
写入仍只发生在运行时表、教学状态和工作状态，不提交正式学习命令。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.core.config import settings
from app.models.consolidation import UserPreference
from app.models.teaching_runtime import LearningExecution, LearningExpertCall
from app.schemas.teaching_runtime import ResumeRuntimeWait, RuntimeTurnSnapshot
from app.services.teaching_runtime.contracts import ErrorCode, WaitKind
from app.services.teaching_runtime.p3.runtime import (
    RuntimeGraphState,
    TeachingRuntime,
    TurnCancelled,
    iso,
    utcnow,
)
from app.services.teaching_runtime.p4.coordinator import (
    CoordinatorError,
    TeachingStepClient,
    build_step_input,
    make_repair_error,
    normalize_decision,
    validate_decision,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.experts import ExpertPort, LiveExpertPort
from app.services.learning_example_algorithms import circular_queue_trace
from app.services.teaching_runtime.p4.preflight import (
    CircularQueueCheck,
    bfs_drawing_check_from_message,
    circular_queue_check_from_message,
    graph_algorithm_check_from_message,
    shortest_path_check_from_message,
    stack_operations_from_message,
)
from app.services.teaching_runtime.p4.state import (
    TeachingState,
    add_artifact,
    add_evidence,
    apply_condition_update,
    dump_state,
    empty_state,
    load_state,
    now_iso,
    public_state,
    set_strategy,
    upsert_hypothesis,
)
from app.services.teaching_runtime.p4.strategies import ACTION_CATALOG


def _hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class P4TeachingRuntime(TeachingRuntime):
    runtime_version = "p4"

    def __init__(self, db, *, coordinator: TeachingStepClient | None = None,
                 experts: ExpertPort | None = None, section_uid: str | None = None):
        super().__init__(db)
        self.coordinator = coordinator or TeachingStepClient()
        self.experts = experts or LiveExpertPort(db)
        # 小节由目标/证据解析，不在 HTTP 层让模型伪造。
        self._section_uid = section_uid

    # ------------------------------------------------------------------ 接收

    async def accept_turn(self, student: int, body):
        if body.expected_teaching_version is not None:
            context = await self._context(student, body.course_id or self.parse_conversation(body.conversation_id or "", student), lock=False)
            if int(context.teaching_version or 0) != int(body.expected_teaching_version):
                from app.services.teaching_runtime.p3.runtime import problem
                from app.services.teaching_runtime.contracts import ErrorCode

                raise problem(409, ErrorCode.CONFLICT_STALE_REVISION, "教学状态版本已变化，请刷新后重试")
        return await super().accept_turn(student, body)

    # ------------------------------------------------------------------ 状态

    async def _initial_state(self, turn) -> RuntimeGraphState:
        state = await super()._initial_state(turn)
        context = await self._context(turn.stu_id, self._course_id(turn), lock=False)
        teaching = load_state(context.teaching_state)
        payload = dict(turn.input or {})
        resume = state.get("resume")
        if resume:
            resume = dict(resume)
            resume["answer_kind"] = payload.get("answer_kind", "text")
            resume["structured_answer"] = payload.get("structured_answer")
        state.update({
            "teaching": dump_state(teaching),
            "teaching_version": int(context.teaching_version or 0),
            "budget": state.get("budget") or {"model_calls": 0, "expert_calls": 0, "tool_calls": 0,
                                              "tokens": 0, "wall_ms": 0, "started": time.monotonic()},
            "steps": int(state.get("steps") or 0),
            "last_observation": state.get("last_observation"),
            "resume": resume,
        })
        return state

    def _build_graph(self):
        from app.services.teaching_runtime.p4.graph import build_p4_graph

        return build_p4_graph(self)

    async def _save_teaching(self, turn, state: RuntimeGraphState, *, event: dict[str, Any] | None = None) -> None:
        context = await self._context(turn.stu_id, self._course_id(turn), lock=True)
        teaching = TeachingState.model_validate(state["teaching"])
        started = float((state.get("budget") or {}).get("started") or time.monotonic())
        teaching.budget.wall_ms = max(teaching.budget.wall_ms, int((time.monotonic() - started) * 1000))
        teaching.version = int(context.teaching_version or 0) + 1
        context.teaching_state = dump_state(teaching)
        context.teaching_version = teaching.version
        context.teaching_schema_version = teaching.schema_version
        state["teaching"] = dump_state(teaching)
        state["teaching_version"] = teaching.version
        if event:
            await self._event(turn, "teaching_state_updated", {
                **event, "version": teaching.version,
                "strategy": teaching.strategy.model_dump(mode="json"),
                "evidence_count": len(teaching.evidence),
                "hypothesis_count": len(teaching.hypotheses),
            }, commit=False)
        await self.db.commit()

    def _remaining(self, state: RuntimeGraphState) -> dict[str, int]:
        used = state.get("budget") or {}
        return {
            "model_calls": settings.TEACHING_RUNTIME_COORDINATOR_MODEL_CALLS - int(used.get("model_calls", 0)),
            "expert_calls": settings.TEACHING_RUNTIME_EXPERT_CALLS - int(used.get("expert_calls", 0)),
            "tool_calls": settings.TEACHING_RUNTIME_TOOL_CALLS - int(used.get("tool_calls", 0)),
            "steps": settings.TEACHING_RUNTIME_STEP_LIMIT - int(state.get("steps", 0)),
        }

    def _bump(self, state: RuntimeGraphState, key: str, *, tokens: int = 0) -> None:
        budget = dict(state.get("budget") or {})
        teaching = TeachingState.model_validate(state["teaching"])
        if key == "tokens":
            budget["tokens"] = int(budget.get("tokens", 0)) + tokens
            teaching.budget.tokens += tokens
        else:
            budget[key] = int(budget.get(key, 0)) + 1
            setattr(teaching.budget, key, int(getattr(teaching.budget, key, 0)) + 1)
        state["budget"] = budget
        state["teaching"] = dump_state(teaching)

    async def _partial_finish(self, turn, state: RuntimeGraphState, reason: str) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        last = state.get("last_observation") or {}
        summary = str(last.get("summary") or last.get("text") or "").strip()
        text = f"已达到本次只读边界（{reason}）。已保留当前教学状态和已核实结果；没有创建任务、判分或写掌握度。"
        if summary:
            text += f" 已核实内容：{summary[:400]}"
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text, "artifact_type": "teaching_partial",
            "artifact_status": "draft",
            "artifact": {
                "artifact_id": f"artifact-{uuid4().hex[:20]}", "type": "teaching_partial",
                "version": "1.0.0", "status": "draft", "source_refs": [],
                "dependency_refs": [], "data": {
                    "strategy": teaching.strategy.intent,
                    "budget": state.get("budget") or {},
                    "remaining": self._remaining(state),
                },
            },
        }}

    # ------------------------------------------------------------------ 决策

    async def _sync_task_context(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        """把当前 run/section 同步为教学状态权威范围；切换任务时清空旧主题。"""
        if not state.get("task_context_provided"):
            return state
        task = dict(state.get("task_context") or {})
        run_id = str(task.get("run_id") or "")
        section_uid = str(task.get("section_uid") or "")
        goal_text = str(task.get("goal") or "")
        teaching = TeachingState.model_validate(state["teaching"])
        reset = False
        if run_id:
            if teaching.run_id != run_id:
                reset = True
            elif section_uid and teaching.section_uid and teaching.section_uid != section_uid:
                reset = True
        elif teaching.run_id:
            # 从任务回到无任务对话：不沿用上一任务的 BFS/Dijkstra 目标与证据。
            reset = True

        changed = False
        if reset:
            budget = teaching.budget
            teaching = empty_state()
            teaching.budget = budget
            teaching.run_id = run_id or None
            teaching.section_uid = section_uid or None
            if run_id:
                teaching.goal.text = goal_text
                teaching.goal.scope = f"node:{section_uid}" if section_uid else ""
                teaching.goal.status = "confirmed"
                teaching.goal.confirmed_at = now_iso()
                teaching.goal.version = 1
            changed = True
        elif run_id:
            if section_uid and teaching.section_uid != section_uid:
                teaching.section_uid = section_uid
                changed = True
            desired_scope = f"node:{section_uid}" if section_uid else teaching.goal.scope
            if goal_text and (teaching.goal.text != goal_text or teaching.goal.scope != desired_scope):
                teaching.goal.text = goal_text
                teaching.goal.scope = desired_scope
                teaching.goal.status = "confirmed"
                teaching.goal.confirmed_at = teaching.goal.confirmed_at or now_iso()
                changed = True

        if changed:
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state, event={
                "kind": "task_context_reset" if reset else "task_context_synced",
                "run_id": run_id or None,
                "section_uid": section_uid or None,
            })
        return state

    async def _ensure_goal_scope(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        """目标范围为空时做一次只读目标解析；只填工作状态，不创建任务。"""
        teaching = TeachingState.model_validate(state["teaching"])
        if teaching.goal.scope:
            return state
        from app.schemas.learning_target import ResolveTarget
        from app.services.learning_target_service import LearningTargetService

        message = str(state.get("message") or "").strip()[:400]
        if not message:
            return state
        try:
            resolution = await LearningTargetService().resolve(
                self.db, int(state["student_id"]),
                ResolveTarget(course_id=int(state["course_id"]), goal=message),
            )
        except Exception:
            return state
        candidate = next((item for item in getattr(resolution, "candidates", []) or []
                          if getattr(item, "section_uid", None)), None)
        if candidate is None:
            return state
        teaching.goal.text = message
        teaching.goal.scope = f"node:{candidate.section_uid}"
        teaching.goal.node_uid = getattr(candidate, "node_uid", None)
        teaching.goal.status = "draft"
        teaching.goal.source_turn_id = turn.id
        state["teaching"] = dump_state(teaching)
        await self._save_teaching(turn, state, event={
            "kind": "goal_scope_resolved", "scope": teaching.goal.scope,
        })
        return state

    async def node_decide(self, state: RuntimeGraphState) -> RuntimeGraphState:
        if not settings.TEACHING_RUNTIME_TEACHING_ENABLED:
            return await super().node_decide(state)
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        state = await self._sync_task_context(turn, state)
        if state.get("tool_result") is not None or state.get("expert_result") is not None or state.get("tool_error") is not None:
            if state.get("explicit_command"):
                if state.get("tool_error") is not None:
                    return {**state, "phase": "failed", "error": state["tool_error"]}
                return self._finish_explicit(state)
            return await self._decide_after_observation(turn, state)
        command = state.get("command") or {"kind": "auto", "arguments": {}}
        resume = state.get("resume")
        wait_payload = dict((resume or {}).get("wait_payload") or {})
        if resume and wait_payload.get("tool"):
            merged = self._merge_resume(command, resume)
            if merged.get("kind") == "wait_more":
                return await self._wait_state(turn, state, merged)
            command = merged
            state = {**state, "command": command, "resume": None, "explicit_command": True}
        kind = command.get("kind") or "auto"
        # note/显式工具命令不需要目标范围解析；只有 auto 教学回合才解析，
        # 避免把“记录一条备注”也变成一次目标服务查询。
        if kind == "note":
            return {**state, "phase": "decided", "decision": {
                "kind": "finish", "text": str(command.get("arguments", {}).get("text") or state.get("message") or "已记录。"),
                "artifact_type": "note", "artifact_status": "validated",
            }}
        if kind != "auto":
            decision = self._tool_decision(kind, dict(command.get("arguments") or {}), state)
            return await self._decision_state(turn, state, decision)
        state = await self._ensure_goal_scope(turn, state)
        resume = state.get("resume")
        if resume:
            observation = {
                "kind": "learner_answer",
                "text": str(resume.get("answer") or "")[:4000],
                "answer_kind": resume.get("answer_kind", "text"),
                "structured_answer": resume.get("structured_answer"),
                "wait": dict(resume.get("wait_payload") or {}),
            }
            return await self._coordinator_decision(turn, {
                **state, "resume": None, "last_observation": observation,
                "steps": int(state.get("steps", 0)) + 1,
            })
        message = str(state.get("message") or "")
        queue_check = circular_queue_check_from_message(message)
        if queue_check:
            # 循环队列计数/容量更正直接确定性演算，不交给模型挑工具或搬用前序记录。
            return self._finish_circular_queue(state, queue_check)
        stack_operations = stack_operations_from_message(message)
        if stack_operations:
            # 具体 push/pop 序列不交给模型自由选择；先确定性演算，再让协调者基于观测收尾。
            decision = self._tool_decision(
                "simulate_example",
                {"algorithm": "stack", "stack_operations": stack_operations},
                state,
            )
            return await self._decision_state(turn, state, decision)
        graph_draw = graph_algorithm_check_from_message(message)
        if graph_draw:
            # DFS/Prim/拓扑/关键路径先于“带权图”最短路径判断，避免 Prim 被误判成 Dijkstra。
            state = {**state, "explicit_command": True}
            graph_arguments: dict[str, Any] = {"algorithm": graph_draw.algorithm}
            if graph_draw.weighted_edges is not None:
                graph_arguments["weighted_edges"] = [list(edge) for edge in graph_draw.weighted_edges]
            if graph_draw.edges is not None:
                graph_arguments["edges"] = [list(edge) for edge in graph_draw.edges]
            if graph_draw.start:
                graph_arguments["start"] = graph_draw.start
            if graph_draw.algorithm == "dfs":
                graph_arguments["directed"] = graph_draw.directed
            decision = self._tool_decision("simulate_example", graph_arguments, state)
            return await self._decision_state(turn, state, decision)
        shortest = shortest_path_check_from_message(message)
        if shortest:
            # 带权图 + 起点 + 画图/演示：确定性 Dijkstra，不让模型凭口算或沿用旧主题。
            state = {**state, "explicit_command": True}
            decision = self._tool_decision(
                "simulate_example",
                {
                    "algorithm": "shortest_path",
                    "weighted_edges": [list(edge) for edge in shortest.weighted_edges],
                    "start": shortest.start,
                    "target_vertex": shortest.target,
                    "path_method": "dijkstra",
                    "directed": shortest.directed,
                },
                state,
            )
            return await self._decision_state(turn, state, decision)
        bfs_draw = bfs_drawing_check_from_message(message)
        if bfs_draw:
            state = {**state, "explicit_command": True}
            arguments: dict[str, Any] = {
                "algorithm": "bfs",
                "edges": [list(edge) for edge in bfs_draw.edges],
                "start": bfs_draw.start,
            }
            if bfs_draw.late_marking:
                arguments["comparison"] = "late_marking"
            decision = self._tool_decision("simulate_example", arguments, state)
            return await self._decision_state(turn, state, decision)
        return await self._coordinator_decision(turn, {
            **state, "steps": int(state.get("steps", 0)) + 1,
        })

    async def _decide_after_observation(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        # 具体栈序列已有确定性演算：直接收尾，避免模型再选择“让学生预测”而空转。
        if (state.get("decision") or {}).get("name") == "simulate_example":
            tool_result = state.get("tool_result") or {}
            if tool_result.get("algorithm") == "stack":
                return self._finish_stack(state)
        observation = state.get("last_observation")
        if observation is None:
            if state.get("tool_error") is not None:
                observation = {"kind": "tool_error", "name": (state.get("decision") or {}).get("name"),
                               "error": state.get("tool_error")}
            elif state.get("tool_result") is not None:
                observation = {"kind": "tool", "name": (state.get("decision") or {}).get("name"),
                               "result": state.get("tool_result")}
            elif state.get("expert_result") is not None:
                observation = {"kind": "expert", "result": state.get("expert_result")}
        remaining = self._remaining(state)
        if remaining["steps"] <= 0:
            return await self._partial_finish(turn, state, "回合步数")
        if remaining["model_calls"] <= 0:
            return await self._partial_finish(turn, state, "模型调用")
        return await self._coordinator_decision(turn, {
            **state, "tool_result": None, "expert_result": None, "tool_error": None,
            "last_observation": observation,
        })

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
        artifact = state.get("artifact")
        text = str(state.get("text") or "").strip() or "只读动作已完成。"
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text,
            "artifact_type": (artifact or {}).get("type") or "tool_result",
            "artifact_status": "validated",
            "artifact": artifact,
        }}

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

    async def _personalization_enabled(self, student: int) -> bool:
        preference = await self.db.get(UserPreference, student)
        return not (preference is not None and preference.personalization is False)

    async def _coordinator_decision(self, turn, state: RuntimeGraphState,
                                    *, repair_error: str | None = None,
                                    model_attempts: int = 0) -> RuntimeGraphState:
        remaining = self._remaining(state)
        if remaining["model_calls"] <= 0 or remaining["steps"] < 0:
            return await self._partial_finish(turn, state, "协调者预算")
        finalize_only = remaining["model_calls"] <= 1
        teaching = TeachingState.model_validate(state["teaching"])
        message = str(state.get("message") or "")
        if state.get("last_observation") and isinstance(state["last_observation"], dict):
            text = state["last_observation"].get("text")
            if isinstance(text, str) and text:
                message = text
        independent_check = await self._independent_check(int(state["student_id"]), int(state["course_id"]))
        personalization = await self._personalization_enabled(int(state["student_id"]))
        task_section = str((state.get("task_context") or {}).get("section_uid") or "")
        section_uid = task_section or self._section_uid or (
            teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None)
        payload = build_step_input(
            state=teaching, message=message, last_observation=state.get("last_observation"),
            student_id=int(state["student_id"]), course_id=int(state["course_id"]),
            section_uid=section_uid,
            independent_check=independent_check, remaining=remaining, repair_error=repair_error,
            personalization_enabled=personalization, finalize_only=finalize_only,
        )
        self._bump(state, "model_calls")
        try:
            decision, usage = await self.coordinator.decide(student_id=int(state["student_id"]), payload=payload)
        except CoordinatorError as exc:
            if exc.code == "MODEL_UNAVAILABLE":
                # 瞬时 5xx/超时只重试一次；预算不足或收尾调用保持失败，避免无限重试。
                if (not finalize_only and model_attempts < 1
                        and self._remaining(state)["model_calls"] > 0):
                    self._bump(state, "model_calls")
                    await asyncio.sleep(0.5)
                    return await self._coordinator_decision(
                        turn, state, model_attempts=model_attempts + 1)
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_UNAVAILABLE.value, "message": str(exc)[:200]}}
            if finalize_only:
                return await self._partial_finish(turn, state, "协调者收尾")
            if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                self._bump(state, "model_calls")
                return await self._coordinator_decision(
                    turn, state, repair_error=make_repair_error(exc), model_attempts=model_attempts + 1)
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.MODEL_OUTPUT_INVALID.value, "message": str(exc)[:300]}}
        token_count = sum(value for value in (usage.get("prompt_tokens"), usage.get("completion_tokens"))
                          if isinstance(value, int) and value >= 0)
        if token_count:
            self._bump(state, "tokens", tokens=token_count)
        last = state.get("last_observation") or {}
        if (decision.kind == "tool" and decision.action is not None
                and last.get("kind") == "tool" and last.get("name") == decision.action.name
                and last.get("arguments") == decision.action.arguments):
            if finalize_only:
                return await self._partial_finish(turn, state, "协调者收尾")
            if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                self._bump(state, "model_calls")
                return await self._coordinator_decision(
                    turn, state, repair_error="相同工具参数不能重复调用；请直接核对已有结果、追问或收尾。",
                    model_attempts=model_attempts + 1)
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.MODEL_OUTPUT_INVALID.value, "message": "协调者重复调用相同工具参数"}}
        try:
            validate_decision(
                normalize_decision(decision), state=teaching, message=message,
                available_tool_names=set(ACTION_CATALOG),
                remaining=self._remaining(state), independent_check=independent_check,
                section_uid=section_uid,
                finalize_only=finalize_only,
            )
        except CoordinatorError as exc:
            if finalize_only:
                return await self._partial_finish(turn, state, "协调者收尾")
            if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                self._bump(state, "model_calls")
                return await self._coordinator_decision(
                    turn, state, repair_error=make_repair_error(exc), model_attempts=model_attempts + 1)
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.MODEL_OUTPUT_INVALID.value, "message": str(exc)[:300]}}
        return await self._apply_decision(turn, state, decision)

    async def _apply_decision(self, turn, state: RuntimeGraphState,
                              decision: TeachingDecision) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        stale: dict[str, list[str]] = {"hypotheses": [], "artifacts": []}
        condition_result: dict[str, Any] | None = None
        if decision.condition_update:
            update = decision.condition_update
            condition_result = apply_condition_update(teaching, update.model_dump(), turn_id=turn.id)
            stale = {"hypotheses": condition_result.get("hypotheses", []),
                     "artifacts": condition_result.get("artifacts", [])}
        for update in decision.hypothesis_updates:
            if update.hypothesis_id in {item.id for item in teaching.hypotheses}:
                target = next(item for item in teaching.hypotheses if item.id == update.hypothesis_id)
                target.status = update.status
                target.supporting_evidence_ids = list(dict.fromkeys(
                    [*target.supporting_evidence_ids, *update.evidence_refs]))[:12]
                target.last_tested_turn_id = turn.id
            elif update.claim:
                upsert_hypothesis(
                    teaching, hypothesis_id=update.hypothesis_id, claim=update.claim,
                    status=update.status, supporting_evidence_ids=update.evidence_refs,
                    scope=teaching.goal.scope,
                )
        set_strategy(
            teaching, intent=decision.strategy, rationale=decision.rationale,
            expected_observation=decision.expected_observation, turn_id=turn.id,
        )
        artifact = None
        if decision.artifact:
            artifact = add_artifact(
                teaching, artifact_type=decision.artifact.type, data=decision.artifact.data,
                source_refs=decision.artifact.source_refs,
                dependency_refs=decision.artifact.dependency_refs, status="draft",
            )
        state["teaching"] = dump_state(teaching)
        await self._save_teaching(turn, state, event={
            "kind": "decision", "strategy": decision.strategy,
            "kind_of_action": decision.kind,
        })
        if decision.condition_update:
            await self._event(turn, "condition_updated", {
                "constraint_id": (condition_result or {}).get("constraint_id"),
                "text": (condition_result or {}).get("text"),
                "stale": stale,
            })
        for update in decision.hypothesis_updates:
            await self._event(turn, "hypothesis_updated", {
                "hypothesis_id": update.hypothesis_id, "status": update.status,
                "note": update.note[:240],
            })
        await self._event(turn, "strategy_selected", {
            "intent": decision.strategy, "rationale": decision.rationale[:300],
            "expected_observation": decision.expected_observation[:300],
        })
        for artifact_id in stale.get("artifacts", []):
            await self._event(turn, "artifact_stale", {"artifact_id": artifact_id})
        await self._event(turn, "budget_updated", self._remaining(state))
        if decision.kind == "wait" and decision.wait:
            return await self._wait_state(turn, state, {
                "wait_kind": decision.wait.kind, "prompt": decision.wait.prompt,
                "binding": {
                    "strategy": decision.strategy,
                    "expected_fields": decision.wait.expected_fields,
                    "evidence_refs": decision.evidence_refs,
                    **(decision.wait.binding or {}),
                },
                "wait_payload": {
                    "strategy": decision.strategy,
                    "expected_fields": decision.wait.expected_fields,
                    "evidence_refs": decision.evidence_refs,
                },
            })
        if decision.kind == "tool" and decision.action:
            arguments = dict(decision.action.arguments)
            section_uid = self._section_uid or (
                teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None)
            if decision.action.name in {"read_learning_evidence", "read_visible_source"} and section_uid:
                arguments["section_uid"] = section_uid
            return {**state, "phase": "decided", "decision": {
                "kind": "tool", "name": decision.action.name,
                "arguments": arguments,
                "tool_call_id": f"call-{uuid4().hex[:16]}",
            }}
        if decision.kind == "expert" and decision.expert:
            return {**state, "phase": "decided", "decision": {
                "kind": "expert", "role": decision.expert.role,
                "purpose": decision.expert.purpose,
                "input_refs": list(decision.expert.input_refs),
                "question": decision.expert.question,
                "expert_call_id": f"expert-{uuid4().hex[:20]}",
            }}
        text = decision.reply or "本轮已完成。"
        if decision.kind == "propose":
            text = decision.reply or "已生成学习建议草案。"
        result_artifact = None
        if artifact:
            result_artifact = {
                "artifact_id": artifact.artifact_id, "type": artifact.type,
                "version": artifact.version, "status": artifact.status,
                "source_refs": artifact.source_refs, "dependency_refs": artifact.dependency_refs,
                "data": artifact.data,
            }
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text,
            "artifact_type": artifact.type if artifact else
            ("teaching_response" if decision.kind in ("respond", "refuse") else "teaching_finish"),
            "artifact_status": "draft", "artifact": result_artifact,
        }}

    # ------------------------------------------------------------------ 工具/专家

    async def node_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        result = await super().node_tool(state)
        if result.get("tool_error"):
            self._bump(result, "tool_calls")
            result["last_observation"] = {
                "kind": "tool_error", "name": (result.get("decision") or {}).get("name"),
                "error": result.get("tool_error"),
            }
            await self._save_teaching(turn=await self._turn(result["student_id"], result["turn_id"]),
                                      state=result, event={"kind": "tool_error"})
            return result
        if result.get("phase") == "failed":
            return result
        await self._absorb_tool_result(result)
        return result

    async def _absorb_tool_result(self, state: RuntimeGraphState) -> None:
        turn = await self._turn(state["student_id"], state["turn_id"])
        self._bump(state, "tool_calls")
        teaching = TeachingState.model_validate(state["teaching"])
        name = str((state.get("decision") or {}).get("name") or "tool")
        data = state.get("tool_result") or {}
        summary = str(state.get("text") or "")
        task = state.get("task_context") or {}
        run_id = str(task.get("run_id") or "") or None
        section_uid = str(task.get("section_uid") or data.get("section_uid") or "") or None
        ref = f"tool:{name}:{section_uid or 'course'}:{state.get('steps', 0)}"
        add_evidence(teaching, kind=name, ref=ref, summary=summary[:1200], data={
            key: value for key, value in data.items()
            if key in {
                "section_uid", "section_name", "status", "source_count", "step_count",
                "algorithm", "wpl", "target", "distance", "found", "rule",
            }
        }, run_id=run_id, section_uid=section_uid)
        if name == "read_learning_evidence":
            errors = data.get("recent_errors") or []
            if errors and errors[0].get("attempt_id"):
                teaching.focus_attempt_id = str(errors[0]["attempt_id"])[:64]
            learner = data.get("learner_evidence") or {}
            if isinstance(learner, dict):
                facts = learner.get("facts") or []
                hypotheses = learner.get("hypotheses") or []
                add_evidence(
                    teaching, kind="learner.fact", ref=f"learner:{turn.id}:facts",
                    summary=f"本人事实证据 {len(facts)} 条；已验证方法 "
                            f"{(learner.get('counts') or {}).get('verified_methods', 0)} 个。",
                    data={"facts": facts[:8], "counts": learner.get("counts") or {},
                          "personalization_enabled": learner.get("personalization_enabled", True)},
                    run_id=run_id, section_uid=section_uid,
                )
                add_evidence(
                    teaching, kind="learner.observation", ref=f"learner:{turn.id}:hypotheses",
                    summary=f"观察假设 {len(hypotheses)} 条；这些不是掌握度结论。",
                    data={"hypotheses": hypotheses[:8], "unknowns": (learner.get("unknowns") or [])[:8]},
                    run_id=run_id, section_uid=section_uid,
                )
        state["teaching"] = dump_state(teaching)
        state["last_observation"] = {
            "kind": "tool", "name": name, "ok": True, "summary": summary[:1200],
            "arguments": dict((state.get("decision") or {}).get("arguments") or {}),
            "algorithm": data.get("algorithm"),
            "status": data.get("status"),
            "artifact_id": (state.get("artifact") or {}).get("artifact_id"),
        }
        await self._save_teaching(turn, state, event={"kind": "tool", "name": name})

    async def node_expert(self, state: RuntimeGraphState) -> RuntimeGraphState:
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        decision = state.get("decision") or {}
        role = str(decision.get("role") or "")
        purpose = str(decision.get("purpose") or "")
        if not role or not purpose:
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.INTERNAL.value, "message": "专家决策缺少角色或用途"}}
        step_no = int(state.get("steps", 0))
        existing = (await self.db.execute(
            select(LearningExpertCall).where(
                LearningExpertCall.turn_id == turn.id,
                LearningExpertCall.step_no == step_no,
                LearningExpertCall.role == role,
            )
        )).scalars().first()
        if existing is not None:
            # 崩溃/重试时只复用已落结果；未知结果不盲重试。
            if existing.status == "completed":
                proposal = dict(existing.output or {})
                state["expert_result"] = {
                    "expert_call_id": existing.id, "role": role, "purpose": purpose,
                    "status": "completed", "proposal": proposal,
                }
                state["last_observation"] = {
                    "kind": "expert", "role": role, "status": "completed",
                    "summary": str(proposal.get("summary") or proposal.get("answer") or "")[:600],
                }
                state["steps"] = step_no + 1
                return {**state, "phase": "tool_done"}
            existing.status = "unknown"
            existing.error_code = existing.error_code or "EXPERT_OUTCOME_UNKNOWN"
            existing.finished_at = utcnow()
            await self.db.commit()
            await self._event(turn, "expert_error", {
                "expert_call_id": existing.id, "role": role,
                "status": "unknown", "error_code": "EXPERT_OUTCOME_UNKNOWN",
            }, execution_id=turn.execution_id)
            state["expert_result"] = {
                "expert_call_id": existing.id, "role": role, "purpose": purpose,
                "status": "failed", "error_code": "EXPERT_OUTCOME_UNKNOWN",
            }
            state["last_observation"] = {
                "kind": "expert", "role": role, "status": "failed",
                "summary": "专家调用结果未知，未采纳任何结论。",
            }
            state["steps"] = step_no + 1
            return {**state, "phase": "tool_done"}
        self._bump(state, "expert_calls")
        teaching = TeachingState.model_validate(state["teaching"])
        call_id = str(decision.get("expert_call_id") or f"expert-{uuid4().hex[:20]}")
        row = LearningExpertCall(
            id=call_id, stu_id=turn.stu_id, conversation_id=turn.conversation_id,
            turn_id=turn.id, execution_id=turn.execution_id,
            step_no=step_no, role=role, purpose=purpose,
            request_hash=_hash({"role": role, "purpose": purpose,
                                "refs": decision.get("input_refs") or [],
                                "question": decision.get("question") or ""}),
            status="reserved", created_at=utcnow(),
            input_digest={"refs": (decision.get("input_refs") or [])[:12]},
        )
        self.db.add(row)
        await self._event(turn, "expert_started", {"expert_call_id": call_id, "role": role, "purpose": purpose},
                          execution_id=turn.execution_id, commit=False)
        row.status = "running"
        await self.db.commit()
        try:
            task_section = str((state.get("task_context") or {}).get("section_uid") or "")
            result = await self.experts.run(
                student_id=turn.stu_id, course_id=self._course_id(turn),
                section_uid=task_section or self._section_uid or (
                    teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None),
                turn_id=turn.id, execution_id=turn.execution_id, step_no=int(state.get("steps", 0)),
                role=role, purpose=purpose, input_refs=list(decision.get("input_refs") or []),
                question=str(decision.get("question") or ""), state=teaching,
            )
        except Exception:
            row.status = "failed"
            row.error_code = "EXPERT_UNAVAILABLE"
            row.finished_at = utcnow()
            await self.db.commit()
            await self._event(turn, "expert_error", {
                "expert_call_id": call_id, "role": role, "status": "failed",
                "error_code": "EXPERT_UNAVAILABLE",
            }, execution_id=turn.execution_id)
            state["expert_result"] = {
                "expert_call_id": call_id, "role": role, "purpose": purpose,
                "status": "failed", "error_code": "EXPERT_UNAVAILABLE",
            }
            state["last_observation"] = {
                "kind": "expert", "role": role, "status": "failed",
                "summary": "专家调用失败，未采纳任何结论。",
            }
            state["steps"] = int(state.get("steps", 0)) + 1
            await self._save_teaching(turn, state, event={"kind": "expert", "role": role})
            return {**state, "phase": "tool_done"}
        row.status = "completed" if result.status == "completed" else "failed"
        row.output = result.proposal
        row.usage = result.usage.model_dump(mode="json")
        row.latency_ms = result.latency_ms
        row.error_code = result.error_code
        row.finished_at = utcnow()
        await self.db.commit()
        event_type = "expert_finished" if result.status == "completed" else "expert_error"
        await self._event(turn, event_type, {
            "expert_call_id": result.expert_call_id, "role": result.role,
            "status": result.status, "error_code": result.error_code,
        }, execution_id=turn.execution_id)
        proposal = result.proposal or {}
        summary = str(proposal.get("summary") or proposal.get("answer") or "")
        task = state.get("task_context") or {}
        add_evidence(teaching, kind=f"expert:{role}", ref=f"expert:{result.expert_call_id}",
                     summary=summary[:600], data={"status": result.status},
                     run_id=str(task.get("run_id") or "") or None,
                     section_uid=str(task.get("section_uid") or "") or None)
        for item in (proposal.get("hypotheses") or [])[:3]:
            if isinstance(item, dict) and item.get("claim"):
                upsert_hypothesis(
                    teaching, claim=str(item["claim"])[:300], status="proposed",
                    supporting_evidence_ids=[str(x) for x in item.get("supporting_evidence_ids", []) if isinstance(x, str)],
                    scope=teaching.goal.scope,
                )
        state["teaching"] = dump_state(teaching)
        state["expert_result"] = result.model_dump(mode="json")
        state["last_observation"] = {
            "kind": "expert", "role": role, "status": result.status,
            "summary": summary[:600], "citations": result.citations[:6],
        }
        state["steps"] = int(state.get("steps", 0)) + 1
        await self._save_teaching(turn, state, event={"kind": "expert", "role": role})
        return {**state, "phase": "tool_done"}

    # ------------------------------------------------------------------ 结束与快照

    async def node_finish(self, state: RuntimeGraphState) -> RuntimeGraphState:
        result = await super().node_finish(state)
        turn = await self._turn(state["student_id"], state["turn_id"])
        teaching = TeachingState.model_validate(state["teaching"])
        turn.result = {**dict(turn.result or {}), "teaching": public_state(teaching)}
        await self.db.commit()
        return result

    async def snapshot(self, student: int, turn_id: str) -> RuntimeTurnSnapshot:
        base = await super().snapshot(student, turn_id)
        turn = await self._turn(student, turn_id)
        context = await self._context(student, self._course_id(turn), lock=False)
        teaching = load_state(context.teaching_state)
        execution = (await self.db.execute(
            select(LearningExecution).where(LearningExecution.turn_id == turn_id)
            .order_by(LearningExecution.attempt_no.desc()).limit(1)
        )).scalars().first()
        turn_budget = dict((execution.snapshot or {}).get("budget") or {}) if execution else {}
        rows = (await self.db.execute(
            select(LearningExpertCall).where(LearningExpertCall.turn_id == turn_id)
            .order_by(LearningExpertCall.created_at.asc()).limit(8)
        )).scalars().all()
        return base.model_copy(update={
            "teaching_state_version": int(context.teaching_version or 0),
            "strategy": teaching.strategy.intent,
            "hypotheses": [item.model_dump(mode="json") for item in teaching.hypotheses],
            "budget": teaching.budget.model_dump(mode="json"),
            "turn_budget": turn_budget,
            "expert_calls": [
                {"id": row.id, "role": row.role, "purpose": row.purpose, "status": row.status,
                 "latency_ms": row.latency_ms, "error_code": row.error_code}
                for row in rows
            ],
        })

    async def teaching_state(self, student: int, course_id: int) -> dict[str, Any]:
        await self._course(student, course_id)
        context = await self._context(student, course_id, lock=False)
        teaching = load_state(context.teaching_state)
        return {**public_state(teaching), "version": int(context.teaching_version or 0)}

    # ------------------------------------------------------------------ 等待恢复

    async def resume_wait(self, student: int, wait_id: str, body: ResumeRuntimeWait):
        return await super().resume_wait(student, wait_id, body)

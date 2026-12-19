"""P4 教学运行时：在 P3 持久回合上增加教学状态、协调者多步循环与专家节点。

只使用一个根图；工具/专家返回后统一回到协调者，不复制第二套循环。
写入仍只发生在运行时表、教学状态和工作状态，不提交正式学习命令。
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import re
import time
import unicodedata
from dataclasses import asdict, replace
from datetime import timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit
from app.models.consolidation import UserPreference
from app.models.teaching_runtime import LearningExecution, LearningExpertCall, LearningTurn
from app.schemas.teaching_runtime import ResumeRuntimeWait, RuntimeTurnSnapshot
from app.services.teaching_runtime.contracts import ErrorCode, WaitKind
from app.services.teaching_runtime.p3.runtime import (
    ExecutionLost,
    RuntimeGraphState,
    TeachingRuntime,
    TurnCancelled,
    TurnDeadlineExceeded,
    iso,
    utcnow,
)
from app.services.teaching_runtime.p4.coordinator import (
    CoordinatorError,
    TeachingStepClient,
    build_step_input,
    make_repair_error,
    normalize_decision,
    student_reply_prefix,
    validate_decision,
)
from app.services.teaching_runtime.p4.common import (
    _ACTION_BOUNDARY,
    _AFTER_ANSWER,
    _DATA_DECLARATION,
    _DRAW_ACTION,
    _DRAW_REQUEST,
    _EXERCISE_CARD_REQUEST,
    _EXERCISE_ONLINE,
    _GENERIC_PRACTICE,
    _HINT_ONLY,
    _HINT_REQUEST,
    _NEXT_PRACTICE,
    _PLAN_WIDE_HINT,
    _PRACTICE_REQUEST,
    _QUICK_PIVOT,
    _QUICK_PIVOT_VALUE,
    _QUICK_VARIANT,
    _REUSE_GRAPH,
    _TOPIC_SWITCH,
    drawing_from_wait_prompt as _drawing_from_wait_prompt,
    legacy_wait_capability as _legacy_wait_capability,
)
from app.services.teaching_runtime.p4.coaching import CoachingMixin
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.demo import DemoMixin
from app.services.teaching_runtime.p4.finish import FinishMixin
from app.services.teaching_runtime.p4.personalization import PersonalizationMixin
from app.services.teaching_runtime.p4.practice import PracticeMixin
from app.services.teaching_runtime.p4.roles import RolesMixin
from app.services.teaching_runtime.p4.routing import RoutingMixin
from app.services.teaching_runtime.p4.experts import ExpertPort, LiveExpertPort
from app.services.learning_online_search import public_query
from app.services.learning_example_algorithms import circular_queue_trace
from app.services.learning_external_exercises import exercise_reference, inline_exercise_reference
from app.services import learning_skill_diagnostics as skills, learning_interactive_examples as interactive
from app.services.teaching_runtime.p4.intent import LONGER_ARRAY, PROCESS_REQUEST, demo_discrepancy, explanation_only
from app.services.teaching_runtime.p4.turn_context import (
    REFERENCE_REQUEST, build_turn_context, public_reference, public_wait,
)
from app.services.learning_examples.catalog import (
    ExampleSpec,
    get_example,
    practice_arguments,
    select_example,
)
from app.services.learning_tool_service import ExampleInput, simulate_example
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_goal_plan import METHOD_SECTION
from app.services.learning_tool_topics import algorithm_id, method_id, topic_from_message as _topic_from_message
from app.services.learning_method_support import SUPPORTS
from app.services.learning_materials import read_chat_material
from app.services.learning_capabilities import CAPABILITY_BY_SECTION
from app.services.learning_preview_exposure import record_preview_exposure
from app.services.learning_questions.multistage import grade_question
from app.services.learning_reviewed_questions import by_section, practice_variants
from app.services.security import sanitize_assistant_reply, wrap_untrusted
from app.services.learning_reading_guide import quick_reading_answer
from app.services.teaching_runtime.capabilities import (
    FREE_TEXT_OPTION,
    get_capability,
    route_capability,
    tools_for,
)
from app.services.teaching_runtime.capabilities.live import LiveCapabilityRouter
from app.services.teaching_runtime.frame_checkpoint import field_for, looks_like_quick_sort_guess
from app.services.teaching_runtime.p4 import course_checkpoints, pilot, practice_selection
from app.services.learning_exercise_features import partition_case
from app.services.learning_two_evidence import evidence_family, form_key
from app.services.teaching_runtime.p4.bfs_coaching import (
    BFS_COACH_REQUEST, BFS_SKILL_HELP, bfs_probe, bfs_shape, observed_queue, verification_question,
)
from app.services.teaching_runtime.p4.checkpoint_coaching import (
    CheckpointReview,
    checkpoint_review_from_message,
)
from app.services.teaching_runtime.p4.preflight import (
    GRAPH_ALGORITHMS,
    CircularQueueCheck,
    binary_search_arguments,
    bfs_drawing_check_from_message,
    circular_queue_check_from_message,
    graph_algorithm_check_from_message,
    graph_data_supplied,
    graph_edges_supplied,
    graph_input_question,
    integer_array,
    replace_array_in_problem,
    unweighted_critical_activities,
    shortest_path_check_from_message,
    stack_operations_from_message,
)
from app.services.teaching_runtime.p4.practice_intent import practice_intent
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
    set_capability,
    set_strategy,
    upsert_hypothesis,
)
from app.services.teaching_runtime.p4.scaffold import apply_outcome
from app.services.teaching_runtime.p4.strategies import ACTION_CATALOG
from app.services.learning_strategy_attempts import LearningStrategyAttemptService


def _hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


_SECTION_CODE = re.compile(r"\d+\.\d+")
_PLAN_TIME_CHANGE = re.compile(
    r"(?:我)?(?:现在|今晚|时间|时长)?\s*(?:只剩|只有|还剩|改成|改为|缩到|缩成)\s*"
    r"(?:[1-9]\d{0,2}|[一二两三四五六七八九十百]{1,4})\s*分钟[。！ ]*"
)
_PLAN_STEP_CHANGE = re.compile(r"(?:把)?第\s*([1-7])\s*步(?:改成|改为)\s*(.{1,400})")
_REFERENCE_REQUEST = re.compile(
    r"(?:找|查|搜|推荐)[^。！？]{0,25}(?:资料|教材|讲义|参考书|出处)|"
    r"(?:更多|一些|相关|详细|外部|网上|公开)[^。！？]{0,24}(?:资料|讲义|参考|教程)|"
    r"(?:资料|教程|讲义)[^。！？]{0,12}(?:有哪些|还有吗|推荐|链接)|"
    r"(?:用|参考|根据)(?:可信|公开|中文|英文)?(?:资料|教材|讲义)|"
    r"^(?:那[，, ]*)?(?:有没有|还有|有|给点|给我)?(?:相关)?(?:资料|来源|出处)"
    r"(?:吗|呢|在哪|有哪些)?[？?。！!]*$"
)
_PUBLIC_EXERCISE = re.compile(r"(?:外部|外站|网上|在线|原站)[^。！？]{0,22}(?:练习|题源|题目)|"
                              r"(?:找|查|搜|推荐)[^。！？]{0,16}(?:外部|外站|网上|在线|原站)[^。！？]{0,16}题")
_REFERENCE_EXPLANATION = re.compile(r"讲讲|讲解|解释|对照|说明|比较|怎么|为什么|理解|什么是")
_CRITICAL_PATH_GUIDE = (
    "关键路径用 AOE 网说明：顶点表示事件，有向边表示活动，边权是活动耗时。"
    "从工程源点到汇点耗时最长的路径决定最短完工时间，可以同时有多条关键路径。"
    "例如两条并行路径分别耗时 7 天和 5 天，工程要等两条都完成，所以最早第 7 天完工。"
    "AOV 网用顶点表示活动，两种表示的含义需要区分。"
)
_DEMO_ACTION = re.compile(r"演示|演练|跑一遍|走一遍|逐步展示|看.{0,6}(?:流程|过程)|流程图")
_TOPIC_CONTINUATION = re.compile(
    r"(?:能|可以|请)?(?:给我?|来|出|换|做|练|再来|随机来|随机出)(?:一)?道(?:题|练习)?(?:吗|吧|呢)?[？?。！!]*"
)
_OPEN_REVIEW_REQUEST = re.compile(
    r"按.{0,6}量表|开放题.{0,12}(?:反馈|点评|评价)|"
    r"(?:点评|评价|批改|评析|看一下|看看|给.{0,9}反馈)[^。！？]{0,18}(?:作答|回答|解答|解法|证明|论证|作文|报告|写作|推导|代码|附件)|"
    r"(?:作答|回答|解答|解法|证明|论证|作文|报告|写作|推导|代码|附件)[^。！？]{0,18}(?:点评|评价|批改|给.{0,9}反馈)"
)
_MATERIAL_FOLLOWUP = re.compile(r"附件|原文|这份材料|刚才.{0,6}(?:文件|题图|表格)|(?:这张|这个)表格")
_FOLLOWUP_REFERENCE = re.compile(r"刚才.{0,8}(?:例子|图|题目)|(?:这|那)(?:个|张|道)(?:例子|图|题)|沿用原(?:图|题)")
# 短追问延续上一轮主题，不按“新草稿目标”清空教学状态；只影响上下文连续性。
_FOLLOWUP = re.compile(
    r"^(?:那|这|它|其中|还有|然后|所以|为什么|怎么|如何|具体|相关|资料|来源|"
    r"例子|继续|再|那如果|如果|真的|可以|好|嗯|对|是|有|能|呢|吗)"
)
def _defer_goal_scope(message: str, section_name: str) -> bool:
    """泛化的“带我做一道 BFS 题”不锁定具体小节，避免误锁到最短路径。"""
    if not _GENERIC_PRACTICE.search(message) or _SECTION_CODE.search(message):
        return False
    core = re.sub(r"^\s*\d+(?:\.\d+)?\s*", "", section_name or "")
    return not core or core not in message


def memory_observation(data: dict, fallback: str, limit: int = 1200) -> dict:
    """把记忆工具结果压缩成协调者可见的断言；无记录也不推断学生不会。"""
    items = [item for item in (data.get("items") or []) if isinstance(item, dict)][:8]
    claims = "；".join(
        f"{item.get('node_type') or '记录'}：{item.get('claim') or ''}"
        for item in items if item.get("claim")
    )
    return {
        "summary": claims[:limit] or str(fallback or "")[:limit],
        "found": bool(data.get("found")),
        "no_record": bool(data.get("no_record")),
        "anchor": data.get("anchor") or {},
        "memory_items": [{
            key: item.get(key) for key in
            ("id", "node_type", "claim", "confidence", "status", "evidence_refs")
        } for item in items],
        "boundary": data.get("boundary"),
    }


class P4TeachingRuntime(CoachingMixin, PracticeMixin, DemoMixin, RolesMixin, PersonalizationMixin,
                        RoutingMixin, FinishMixin, TeachingRuntime):
    runtime_version = "p4"

    def __init__(self, db, *, coordinator: TeachingStepClient | None = None,
                 experts: ExpertPort | None = None, section_uid: str | None = None,
                 capability_router=None):
        super().__init__(db)
        self.coordinator = coordinator or TeachingStepClient()
        self.experts = experts or LiveExpertPort(db)
        self.capability_router = capability_router or LiveCapabilityRouter()
        # 小节由目标/证据解析，不在 HTTP 层让模型伪造。
        self._section_uid = section_uid

    # ------------------------------------------------------------------ 状态

    async def _knowledge_pack_bundle(
        self,
        turn,
        state: RuntimeGraphState,
        message: str,
        *,
        node_uid: str | None = None,
        section_uid: str | None = None,
        focus: str | None = None,
        capability: str | None = None,
        diagnostic: bool = False,
        step: int | None = None,
        field: str | None = None,
        chosen: str | None = None,
        expected: str | None = None,
        allowed_action_names: list[str] | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """本轮知识小包只算一次；独立验证/提示受限时完全不提供小包。"""
        if state.get("hints_only"):
            return None, None
        try:
            independent = await self._independent_check(
                int(state["student_id"]), int(state["course_id"]), state=state,
            )
        except Exception:  # noqa: BLE001 — 独立验证判定异常按不泄露处理
            independent = True
        if independent:
            return None, None
        task_context = state.get("task_context") or {}
        teaching = TeachingState.model_validate(state["teaching"])
        resolved_node = (
            node_uid
            or str(task_context.get("node_uid") or "").strip()
            or str(teaching.goal.node_uid or "").strip()
            or (teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else "")
        ) or None
        resolved_section = (
            section_uid
            or task_context.get("section_uid")
            or self._section_uid
            or (teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None)
        )
        cache_key = (
            getattr(turn, "id", None) or state.get("turn_id"),
            str(focus or ""),
            step,
            field,
            chosen,
            expected,
            diagnostic,
        )
        cached = state.get("_knowledge_pack_bundle")
        if isinstance(cached, dict) and cached.get("key") == cache_key:
            cached_pack = cached.get("pack")
            if isinstance(cached_pack, dict) and capability is not None:
                from app.services.kg_knowledge_pack_pure import allowed_actions_for
                cached_pack = {
                    **cached_pack,
                    "allowed_actions": allowed_actions_for(capability, allowed_action_names),
                }
            return cached_pack, cached.get("gap")
        from app.services.kg_knowledge_pack import KnowledgePackService
        from app.services.kg_knowledge_pack_pure import empty_knowledge_pack

        course_id = int(state["course_id"])
        try:
            pack, gap = await KnowledgePackService().build_with_gap(
                self.db, int(state["student_id"]), course_id=course_id,
                node_uid=resolved_node, section_uid=resolved_section, focus=focus,
                message=message, step=step, field=field, chosen=chosen, expected=expected,
                capability=capability, allowed_action_names=allowed_action_names, max_depth=2,
            )
        except Exception:  # noqa: BLE001 — 任何小包异常都降级为 graph_unavailable，不阻断回合
            pack, gap = empty_knowledge_pack(course_id, "graph_unavailable"), None
        state["_knowledge_pack_bundle"] = {"key": cache_key, "pack": pack, "gap": gap}
        try:
            graph = pack.get("graph") if isinstance(pack.get("graph"), dict) else {}
            await self._event(turn, "knowledge_pack_built", {
                "schema_version": pack.get("schema_version"),
                "status": pack.get("status"),
                "snapshot_version": graph.get("snapshot_version") or "",
                "stale": bool(graph.get("stale")),
                "prerequisites": len(pack.get("prerequisites") or []),
                "neighbors": len(pack.get("neighbors") or []),
                "counterparts": len(pack.get("counterparts") or []),
                "actions": len(pack.get("allowed_actions") or []),
                "evidence_refs": len(pack.get("evidence_refs") or []),
                "node_uid": (pack.get("current") or {}).get("node_uid")
                if isinstance(pack.get("current"), dict) else None,
                "node_name": (pack.get("current") or {}).get("node_name")
                if isinstance(pack.get("current"), dict) else None,
            }, commit=False)
        except Exception:  # noqa: BLE001 — 测试替身/无事件通道时不阻断
            pass
        return pack, gap

    async def _initial_state(self, turn) -> RuntimeGraphState:
        state = await super()._initial_state(turn)
        context = await self._turn_context(turn, lock=False)
        teaching = load_state(context.teaching_state)
        payload = dict(turn.input or {})
        resume = state.get("resume")
        if resume:
            resume = dict(resume)
            resume["answer_kind"] = payload.get("answer_kind", "text")
            resume["structured_answer"] = payload.get("structured_answer")
            wait_payload = dict(resume.get("wait_payload") or {})
            state["pending_actions"] = list(wait_payload.get("pending_actions") or [])
            state["hints_only"] = bool(wait_payload.get("hints_only"))
            state["plan_hints_only"] = bool(wait_payload.get("plan_hints_only"))
            state["current_action"] = wait_payload.get("current_action")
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
        owner = str(state.get("lease_owner") or turn.lease_owner or "")
        generation = int(state.get("generation", 0))
        await self._ensure_execution_right(
            turn, generation, owner=owner, execution_id=turn.execution_id,
        )
        if not await self.renew_lease(turn.id, owner=owner, generation=generation):
            raise ExecutionLost("租约续期失败，教学状态不再写入")
        context = await self._turn_context(turn)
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
        await checkpoint_or_commit(self.db)

    async def _coordinator_decide(self, *, student_id: int, payload: dict[str, Any],
                                  timeout: float) -> tuple[TeachingDecision, dict[str, Any]]:
        """兼容测试替身：只对声明 timeout 的端口传递统一回合剩余时间。"""
        parameters = inspect.signature(self.coordinator.decide).parameters
        if "timeout" in parameters:
            return await self.coordinator.decide(
                student_id=student_id, payload=payload, timeout=timeout,
            )
        return await self.coordinator.decide(student_id=student_id, payload=payload)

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

    def _record_tokens(self, state: RuntimeGraphState, usage: dict[str, Any]) -> None:
        budget = dict(state.get("budget") or {})
        total = 0
        for key in ("prompt_tokens", "completion_tokens"):
            value = usage.get(key)
            if type(value) is int and value >= 0:
                budget[key] = int(budget.get(key, 0)) + value
                total += value
        state["budget"] = budget
        if total:
            self._bump(state, "tokens", tokens=total)

    async def _partial_finish(self, turn, state: RuntimeGraphState, reason: str,
                              *, headline: str = "已达到本次只读边界") -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        last = state.get("last_observation") or {}
        summary = sanitize_assistant_reply(
            str(last.get("summary") or last.get("text") or "")
        ).strip()
        text = f"{headline}（{reason}）。已保留当前教学状态和已核实结果；没有创建任务、判分或写掌握度。"
        if summary:
            text += f" 已核实内容：{summary[:400]}"
        remaining_actions = [state.get("current_action"), *state.get("pending_actions", [])]
        unfinished = [str(item["instruction"])[:160] for item in remaining_actions if item]
        if unfinished:
            text += "\n\n还未完成：" + "；".join(unfinished) + "。你可以继续其中任一步。"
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
                    "unfinished_instructions": unfinished,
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
        message = str(state.get("message") or "").strip()
        command_kind = str((state.get("command") or {}).get("kind") or "auto")
        teaching = TeachingState.model_validate(state["teaching"])
        # 无任务的普通新消息不能沿用上一轮草稿目标（例如旧的“邻接矩阵是啥”）；
        # 恢复回合保留原目标，避免把补充回答当成新主题。
        fresh_draft = bool(
            not state.get("resume") and not state.get("explicit_command")
            and int(state.get("steps", 0)) == 0
            and command_kind == "auto" and message
            and not run_id and not teaching.run_id
            and teaching.goal.status != "confirmed"
            and not (_FOLLOWUP.search(message) or _FOLLOWUP_REFERENCE.search(message)
                     or PROCESS_REQUEST.search(message) or LONGER_ARRAY.search(message) or practice_intent(message)
                     or _TOPIC_CONTINUATION.fullmatch(message) or _NEXT_PRACTICE.fullmatch(message)
                     or (_REFERENCE_REQUEST.search(message) and not public_query(message, None))
                     or (_QUICK_VARIANT.search(message) and teaching.topic.get("algorithm") == "quick_partition"
                         and not _topic_from_message(message).get("algorithm")))
        )
        reset = False
        if run_id:
            if teaching.run_id != run_id:
                reset = True
            elif section_uid and teaching.section_uid and teaching.section_uid != section_uid:
                reset = True
        elif teaching.run_id:
            # 从任务回到无任务对话：不沿用上一任务的 BFS/Dijkstra 目标与证据。
            reset = True
        elif fresh_draft:
            reset = True

        changed = False
        if reset:
            budget = teaching.budget
            capability = teaching.capability
            example = teaching.example_arguments if fresh_draft else {}
            teaching = empty_state()
            teaching.budget = budget
            teaching.capability = capability
            teaching.example_arguments = example
            teaching.run_id = run_id or None
            teaching.section_uid = section_uid or None
            if run_id:
                teaching.goal.text = goal_text
                teaching.goal.scope = f"node:{section_uid}" if section_uid else ""
                teaching.goal.status = "confirmed"
                teaching.goal.confirmed_at = now_iso()
                teaching.goal.version = 1
            elif fresh_draft:
                teaching.goal.text = message[:400]
                teaching.goal.status = "draft"
                teaching.goal.source_turn_id = turn.id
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
        if state.get("resume"):
            # 恢复回合的 message 是补充答案，不是新目标；沿用原目标。
            return state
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
        section_name = str(getattr(candidate, "section_name", "") or "")
        if _defer_goal_scope(message, section_name):
            # 泛化练习请求只保留目标文本，不锁定小节；等学生给出具体图/章节再定位。
            teaching.goal.text = message[:400]
            teaching.goal.scope = ""
            teaching.goal.node_uid = None
            teaching.goal.status = "draft"
            teaching.goal.source_turn_id = turn.id
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state, event={
                "kind": "goal_scope_deferred", "scope": "",
            })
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
        proposed = await self._node_decide(state)
        pending = list(proposed.get("pending_actions") or [])
        decision = dict(proposed.get("decision") or {})
        if (proposed.get("phase") != "decided" or decision.get("kind") != "finish"
                or decision.get("artifact_type") == "teaching_partial"):
            return proposed
        action = proposed.get("current_action") or {}
        if pending or (action.get("step_id") or 0) > 1:
            turn = await self._turn(proposed["student_id"], proposed["turn_id"])
            await self._ensure_not_cancelled(turn, int(proposed.get("generation", 0)))
            artifact = decision.get("artifact") or proposed.get("artifact") or {}
            await self._event(turn, "action_completed", {
                "step_id": action.get("step_id"),
                "planned": action.get("capability"),
                "executed": proposed.get("capability"),
                "artifact_id": artifact.get("artifact_id"),
                "artifact_type": artifact.get("type") or decision.get("artifact_type"),
                "status": "blocked" if decision.get("artifact_type") == "practice_constraint_unmet" else "completed",
            })
        if not pending:
            return proposed
        reply = str(decision.get("text") or proposed.get("text") or "").strip()
        previous = list(proposed.get("partial_replies") or [])
        if reply:
            previous.append(reply)
            await self._event(turn, "text_preview", {"text": "\n\n".join(previous)[:8000]})
        artifacts = list(proposed.get("artifacts") or [])
        artifact = decision.get("artifact") or proposed.get("artifact")
        if artifact and artifact not in artifacts:
            artifacts.append(artifact)
        action = pending.pop(0)
        if action.get("after_answer"):
            feedback = (proposed.get("tool_result") or {}).get("feedback")
            artifact_data = (artifact or {}).get("data") or {}
            if not isinstance(feedback, dict) and not (
                (artifact or {}).get("type") == "practice_feedback" and type(artifact_data.get("correct")) is bool
            ):
                turn = await self._turn(proposed["student_id"], proposed["turn_id"])
                return await self._partial_finish(turn, {
                    **proposed, "partial_replies": previous, "artifacts": artifacts,
                }, "需要先完成对应作答")
        return {
            **proposed, "phase": "decided", "decision": {"kind": "next_action"},
            "pending_actions": pending, "current_action": action, "partial_replies": previous,
            "hints_only": bool(proposed.get("plan_hints_only") or action.get("hints_only")),
            "tool_history": [],
            "capability": action["capability"], "capability_source": "plan",
            "message": action["instruction"], "resume": None, "visual_spec": None, "example_id": None,
            "explicit_command": False, "tool_result": None, "tool_error": None,
            "expert_result": None, "last_observation": None, "artifact": None, "text": "", "artifacts": artifacts,
            "steps": int(proposed.get("steps", 0)) + 1,
            "demo_expectation": None, "demo_repair_attempted": False,
        }

    async def _node_decide(self, state: RuntimeGraphState) -> RuntimeGraphState:
        if not settings.TEACHING_RUNTIME_TEACHING_ENABLED:
            return await super().node_decide(state)
        if self._remaining_seconds(state) <= 0:
            raise TurnDeadlineExceeded("本次回合已到统一截止时间")
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        state = await self._sync_task_context(turn, state)
        user_message = str((turn.input or {}).get("message") or "")
        if (not state.get("resume") and not state.get("steps")
                and looks_like_quick_sort_guess(user_message)):
            try:
                problem = pilot.parse_prompt("quick_partition", user_message)
            except ValueError:
                problem = None
            if problem is not None:
                checkpoint_state = {**state, "current_action": None, "pending_actions": [],
                                    "message": user_message}
                if await self._checkpoint_pilot_allowed(turn, checkpoint_state):
                    return await self._start_frame_checkpoint(
                        turn, checkpoint_state, problem.model_dump(),
                        field=field_for(user_message),
                    )
        if (focus := (state.get("task_context") or {}).get("reading_focus")) and not (
            _REFERENCE_REQUEST.search(str(state.get("message") or ""))
            or (state.get("decision") or {}).get("name") == "find_reference"
        ):
            if (quick_reading_answer(focus, state["message"])
                    or await self._independent_check(state["student_id"], state["course_id"], state=state)):
                return await self._reading_fallback(state, focus)
            return await self._coordinator_decision(turn, state)
        if (mismatch := state.get("tool_error")) and mismatch.get("code") == "DEMO_INTENT_MISMATCH":
            if state.get("demo_repair_attempted") or not self._remaining(state)["model_calls"]:
                return await self._partial_finish(turn, state, "演算结果与要求不一致", headline="本次演示未能完成")
            original = (state.get("current_action") or {}).get("source_message") or (turn.input or {}).get("message")
            return await self._coordinator_decision(turn, {
                **state, "tool_error": None, "decision": None, "demo_repair_attempted": True,
                "last_observation": {"kind": "demo_mismatch", "text": original or state.get("message"),
                                     "expected": state.get("demo_expectation"), **mismatch},
            }, model_attempts=1, repair_error="演示结果被拦截。按预期条件重新选择演算，或只追问缺少的条件。")
        if state.get("tool_result") is not None or state.get("expert_result") is not None or state.get("tool_error") is not None:
            if lookup := (state.get("decision") or {}).get("adaptive_practice"):
                data = state.get("tool_result") or {}
                sources = {item["id"] for item in data.get("sources", ()) if item.get("id")}
                state = {**state, "decision": None, "tool_result": None, "tool_error": None,
                         "artifact": None, "text": "", "explicit_command": False}
                return await self._adaptive_chat_practice(
                    turn, state, practice_selection.NextPractice(**lookup), sources=sources,
                )
            if request := (state.get("decision") or {}).get("practice_request"):
                status = (state.get("tool_result") or {}).get("online_status")
                notice = {
                    "searched": "检索到的站外资料列在来源卡。若有匹配的站内题，将另行展示。",
                    "empty": "联网检索没有找到可用题源。",
                    "disabled": "在线检索已关闭。",
                    "no_topic": "当前主题没有可用的联网题源。",
                }.get(status, "在线检索暂不可用。")
                return await self._reviewed_practice(
                    turn, {**state, "explicit_command": False, "decision": None,
                           "tool_result": None, "tool_error": None, "artifact": None,
                           "partial_replies": [*(state.get("partial_replies") or []), notice]},
                    **request,
                )
            if lookup := (state.get("decision") or {}).get("external_practice"):
                data = state.get("tool_result") or {}
                status = data.get("online_status", "unavailable")
                state = {**state, "decision": None, "tool_result": None, "tool_error": None,
                         "artifact": None, "text": "", "explicit_command": False}
                return await self._start_external_practice(turn, state, **lookup, online_status=status)
            if label := (state.get("decision") or {}).get("practice_lookup"):
                data = state.get("tool_result") or {}
                sources = data.get("sources") or []
                if any(source.get("kind") != "exercise_collection" for source in sources):
                    text = f"站内暂时没有可用的{label}练习。可以打开下面的原站练习，或把题面带回来一起做。"
                elif sources:
                    text = f"暂时没有找到匹配的{label}单题。下面是可以自行查找的课程练习目录。"
                    if data.get("online_status") == "unavailable":
                        text += "在线检索暂时连不上。"
                elif data.get("online_status") == "unavailable" or state.get("tool_error"):
                    text = f"站内暂时没有可用的{label}练习，外部检索暂时连不上。可以把题面发给我。"
                else:
                    text = f"暂时没有找到匹配的{label}练习。可以把题面发给我，或换一个知识点。"
                return self._finish_explicit({**state, "text": text})
            if state.get("explicit_command"):
                if state.get("tool_error") is not None:
                    if state.get("pending_actions"):
                        return await self._partial_finish(turn, state, "当前步骤的工具未完成")
                    return {**state, "phase": "failed", "error": state["tool_error"]}
                data = state.get("tool_result") or {}
                attempted = (state.get("decision") or {}).get("arguments") or {}
                feedback = data.get("feedback") or {}
                if attempted.get("mode") == "practice" and type(feedback.get("correct")) is bool:
                    rung = int(state.get("practice_hint_rung") or 0)
                    await self._record_scaffold(
                        turn, state, outcome=("assisted" if rung else "independent") +
                        ("_correct" if feedback["correct"] else "_incorrect"),
                        evidence_ref=f"example:{turn.id}", observed_rung=rung,
                    )
                if (data.get("algorithm") == "bfs" and data.get("feedback", {}).get("correct") is False
                        and attempted.get("mode") == "practice" and turn.conversation_id.startswith("chat-")
                        and not state.get("pending_actions")
                        and not await self._independent_check(turn.stu_id, state["course_id"], state=state)):
                    return await self._start_bfs_coaching(
                        turn, state, attempted, str(attempted.get("prediction") or ""), wrong_answer=True,
                    )
                return self._finish_explicit(state)
            return await self._decide_after_observation(turn, state)
        # KMP next / 哈希线性探测的核对请求在能力路由之前确定性收尾，
        # 避免为了“定位第一个差异”再调用模型；数据不全时也只做追问。
        if (turn.conversation_id.startswith("chat-") and not state.get("resume")
                and not state.get("hints_only") and not state.get("current_action")
                and not state.get("pending_actions") and not state.get("plan_hints_only")
                and (state.get("command") or {}).get("kind") in (None, "auto")):
            review = checkpoint_review_from_message(str(state.get("message") or ""))
            if review is not None:
                return self._finish_checkpoint_review(state, review)
        command = state.get("command") or {"kind": "auto", "arguments": {}}
        resume = state.get("resume")
        wait_payload = dict((resume or {}).get("wait_payload") or {})
        resume_selected = str((resume or {}).get("selected_option") or "")
        learner_text = str((resume or {}).get("answer") or state.get("message") or "")
        if resume and (revision := wait_payload.get("example_comparison")):
            return await self._resume_example_comparison(turn, state, revision, learner_text)
        if resume and (checkpoint := wait_payload.get("frame_checkpoint")):
            return await self._resume_frame_checkpoint(
                turn, state, checkpoint, learner_text, resume_selected,
            )
        if resume and (practice := wait_payload.get("scenario_practice")):
            return await self._resume_scenario_practice(turn, state, practice, learner_text, resume_selected)
        if resume and (probe := wait_payload.get("prerequisite_probe")):
            return await self._resume_prerequisite_probe(turn, state, resume, probe)
        if resume and (misconception := wait_payload.get("misconception_probe")):
            return await self._resume_misconception_probe(turn, state, resume, misconception)
        if not resume and command.get("kind") == "practice_example":
            options = command.get("arguments") or {}
            return await self._start_scenario_practice(
                turn, state, options.get("base_turn_id"), options.get("form"),
                focus=state.get("visual_focus"),
            )
        if not resume and command.get("kind") == "skill_practice":
            options = command.get("arguments") or {}
            return await self._start_skill_practice(turn, state, options.get("skill_id"))
        if not resume and command.get("kind") == "edit_example":
            options = command.get("arguments") or {}
            if options.get("restore_baseline") is True:
                return await self._restore_example_baseline(
                    turn, state, options.get("base_turn_id"), focus=state.get("visual_focus"),
                )
            return await self._start_example_comparison(
                turn, state, options.get("changes"), options.get("base_turn_id"),
                apply=options.get("apply") is True, focus=state.get("visual_focus"),
            )
        if (not resume and command.get("kind") in (None, "auto") and not state.get("visual_spec")
                and not state.get("current_action") and not state.get("pending_actions")
                and not (turn.input or {}).get("material")
                and turn.conversation_id.startswith("chat-")
                and (teaching_state := TeachingState.model_validate(state["teaching"])).example_arguments):
            base = teaching_state.example_arguments
            last_changes = next((
                artifact.data.get("changes") for artifact in reversed(teaching_state.artifacts)
                if artifact.type == "example_comparison" and isinstance(artifact.data.get("changes"), dict)
            ), {})
            student_text = str((turn.input or {}).get("message") or learner_text)
            if not _DEMO_ACTION.search(student_text) and (changes := interactive.spoken_change(
                    student_text, base, comparison_only=False, last_changes=last_changes)):
                return await self._start_example_comparison(
                    turn, state, changes, base=base, focus=state.get("visual_focus"),
                )
            if form := interactive.spoken_practice(student_text):
                return await self._start_scenario_practice(
                    turn, state, None, form, base=base, focus=state.get("visual_focus"),
                )
        if practice_resume := await self._resume_practice_intent(turn, state, learner_text):
            return practice_resume
        if (resume and not resume_selected and _EXERCISE_ONLINE.search(learner_text)
                and _EXERCISE_CARD_REQUEST.search(learner_text) and not _ACTION_BOUNDARY.search(learner_text)
                and not (wait_payload.get("checkpoint_pilot") or {}).get("standalone")
                and not wait_payload.get("pending_actions") and (turn.input or {}).get("wait_kind") == "learner_answer"):
            scope = self._active_topic(state, learner_text)
            if ((topic_key := course_checkpoints.exercise_topic(scope, learner_text))
                    and not self._problem_data_supplied(learner_text, topic_algorithm=scope.get("algorithm", ""))
                    and await self._checkpoint_pilot_allowed(turn, state)):
                return await self._request_external_practice(turn, state, topic_key, learner_text)
        if resume and "checkpoint_pilot" in wait_payload:
            return await self._resume_checkpoint_pilot(turn, state, learner_text, wait_payload["checkpoint_pilot"])
        if resume and "checkpoint_course_topics" in wait_payload:
            if await self._checkpoint_pilot_allowed(turn, state):
                selection = learner_text.strip()
                options = wait_payload["checkpoint_course_topics"]
                if selection in options:
                    return await self._checkpoint_course_entry(
                        turn, state, (wait_payload["checkpoint_course_action"], (selection,), False),
                    )
            return self._finish_with_artifact(
                state, "本次未选定知识点。你也可以输入小节号加「带练」，例如「4.3 带练」。",
                "teaching_response", {},
            )
        if resume and "checkpoint_pilot_input" in wait_payload:
            method = wait_payload["checkpoint_pilot_input"]
            if await self._checkpoint_pilot_allowed(turn, state):
                return await self._checkpoint_pilot_entry(
                    turn, state, f"{pilot.TOPICS[method]}核对 {learner_text}", clarification_retry=True,
                )
            return self._checkpoint_pilot_result(state, "已结束题面补充，可以继续原有学习流程。", method)
        if (not resume and command.get("kind") in (None, "auto")
                and turn.conversation_id.startswith("chat-")
                and not state.get("current_action") and not state.get("pending_actions")
                and not state.get("hints_only")
                and re.search(r"易错点|常见错误|误区|错因检查|易混淆", learner_text)
                and (state.get("capability") in (None, "auto", "practice", "tutor")
                     or re.search(r"检查|一道|出题|考考", learner_text))):
            probe_state = await self._issue_misconception_probe(
                turn, {**state, "capability": "practice", "capability_source": "explicit"},
                learner_text,
            )
            if probe_state is not None:
                return probe_state
        if (not resume and command.get("kind") in (None, "auto")
                and state.get("capability") in ("auto", "practice")
                and turn.conversation_id.startswith("chat-") and _NEXT_PRACTICE.fullmatch(learner_text.strip())
                and not self._has_started_task(state)
                and not ((turn.input or {}).get("material") or state.get("visual_spec") or state.get("example_id"))):
            if last := await self._last_graded_chat_practice(turn):
                question, grade, recent = last
                replacement = await self._replace_chat_practice(turn, state, question, grade=grade, recent=recent)
                if replacement is not None:
                    return replacement
        if (not resume and command.get("kind") in (None, "auto")
                and state.get("capability") in (None, "auto", "tutor", "practice", "diagnose")
                and not (_ACTION_BOUNDARY.search(learner_text) or practice_intent(learner_text))):
            topic = self._active_topic(state, learner_text)
            if (_EXERCISE_ONLINE.search(learner_text) and _EXERCISE_CARD_REQUEST.search(learner_text)
                    and not state.get("pending_actions") and not state.get("current_action")
                    and not course_checkpoints.exercise_topic(_topic_from_message(learner_text), learner_text)
                    and (related := course_checkpoints.related_exercise_topics(learner_text))
                    and await self._checkpoint_pilot_allowed(turn, state)):
                return await self._checkpoint_course_entry(turn, state, ("外部带练", related, True))
            method = course_checkpoints.exercise_topic(topic, learner_text)
            if (method and (method in course_checkpoints.EXERCISE_TOPICS or _EXERCISE_ONLINE.search(learner_text))
                    and _EXERCISE_CARD_REQUEST.search(learner_text)
                    and not state.get("pending_actions") and not state.get("current_action")
                    and not _REUSE_GRAPH.search(learner_text) and not _OPEN_REVIEW_REQUEST.search(learner_text)
                    and not ((turn.input or {}).get("material") or state.get("visual_spec") or state.get("example_id"))
                    and not self._problem_data_supplied(learner_text, topic_algorithm=topic.get("algorithm", ""))
                    and await self._checkpoint_pilot_allowed(turn, state)):
                return await self._request_external_practice(turn, state, method, learner_text)
            legacy_entry = pilot.ENTRY.match(learner_text) or pilot.QUICK_PRACTICE.fullmatch(learner_text)
            course_entry = course_checkpoints.request(learner_text) if not legacy_entry else None
            if (legacy_entry or course_entry) and await self._checkpoint_pilot_allowed(turn, state):
                if course_entry:
                    return await self._checkpoint_course_entry(turn, state, course_entry)
                return await self._checkpoint_pilot_entry(turn, state, learner_text)
        if not state.get("current_action") and _HINT_ONLY.search(learner_text):
            state = {**state, "hints_only": True}
        if (resume and not resume_selected and turn.conversation_id.startswith("chat-")
                and (wait_payload.get("reviewed_id") or wait_payload.get("missing") == ["prediction"])
                and _TOPIC_SWITCH.search(learner_text)
                and (self._reviewed_section(learner_text) or _topic_from_message(learner_text).get("method"))):
            # 输入框也用于恢复待答。明确换主题时结束原带练，避免把切换请求当答案判分。
            state = await self._switch_capability(turn, state, "practice")
            state.update(message=learner_text, pending_actions=[], partial_replies=[], plan_hints_only=False,
                         hints_only=False, current_action=None, visual_spec=None, example_id=None)
            return await self._practice_turn(turn, state, learner_text, force_random=True)
        if resume and not resume_selected and (turn.input or {}).get("wait_kind") != "approval":
            if _PLAN_TIME_CHANGE.fullmatch(learner_text.strip()):
                return await self._keep_plan_wait(
                    turn, state, {**wait_payload, "time_preference": learner_text[:80]},
                    "已记下新的可用时间。当前题和剩余步骤都保留，可以先完成眼前这一步，之后再继续。",
                )
            if revision := _PLAN_STEP_CHANGE.fullmatch(learner_text.strip()):
                pending = list(state.get("pending_actions") or [])
                for index, action in enumerate(pending):
                    if action.get("step_id") == int(revision[1]):
                        instruction = revision[2]
                        topic = _topic_from_message(instruction)["method"]
                        capability = ("practice" if _GENERIC_PRACTICE.search(instruction) else
                                      "demo" if topic and _DRAW_ACTION.search(instruction) else action["capability"])
                        is_hint = bool(_HINT_ONLY.search(instruction) or action.get("hints_only"))
                        pending[index] = {**action, "capability": capability, "instruction": instruction,
                                          "method": topic or None,
                                          "reuse_example": bool(_REUSE_GRAPH.search(instruction)),
                                          "start": None, "directed": None, "hints_only": is_hint}
                        return await self._keep_plan_wait(
                            turn, {**state, "pending_actions": pending}, wait_payload,
                            f"已改第 {revision[1]} 步，当前等待内容保留。",
                        )
                return await self._keep_plan_wait(
                    turn, state, wait_payload, "只能在这里修改尚未开始的步骤，当前等待内容已保留。",
                )
        if (resume and resume_selected in {"", FREE_TEXT_OPTION}
                and turn.conversation_id.startswith("chat-") and _NEXT_PRACTICE.fullmatch(learner_text.strip())):
            replacement = await self._replace_chat_practice(turn, state, wait_payload)
            if replacement is not None:
                return replacement
        if resume and wait_payload.get("bfs_coaching"):
            return await self._resume_bfs_coaching(turn, state, resume, wait_payload["bfs_coaching"])
        if resume and wait_payload.get("reviewed_id"):
            return await self._resume_reviewed_question(turn, state, resume, wait_payload)
        if (resume and turn.conversation_id.startswith("chat-") and not state.get("pending_actions")
                and wait_payload.get("tool") == "simulate_example" and wait_payload.get("missing") == ["prediction"]
                and (bfs_args := wait_payload.get("arguments") or {}).get("algorithm") == "bfs"
                and BFS_COACH_REQUEST.search(learner_text)
                and not await self._independent_check(turn.stu_id, state["course_id"], state=state)):
            return await self._start_bfs_coaching(turn, state, bfs_args, learner_text)
        practice_action = resume_selected in {"change_example", "demo", "random_example"}
        if (resume and resume_selected in ("", FREE_TEXT_OPTION) and wait_payload.get("tool") == "simulate_example"
                and wait_payload.get("missing") == ["prediction"]
                and (_HINT_REQUEST.search(str(resume.get("answer") or ""))
                     or _HINT_ONLY.search(str(resume.get("answer") or "")))):
            prompt = str(wait_payload.get("prompt") or "")
            args = dict(wait_payload.get("arguments") or {})
            hint = self._example_hint(str(args.get("algorithm") or ""))
            await self._record_scaffold(turn, state, outcome="hint_requested", observed_rung=1,
                                        evidence_ref=f"example:{turn.id}")
            return await self._wait_state(turn, {
                **state, "hints_only": True, "partial_replies": [hint],
            }, {
                "wait_kind": "learner_answer", "prompt": prompt,
                "binding": dict(wait_payload.get("binding") or {}),
                "wait_payload": {**wait_payload, "practice_hint_rung": 1},
                "options": wait_payload.get("options"), "allow_free_text": True,
                "free_text_label": wait_payload.get("free_text_label"),
            })
        if resume and wait_payload.get("tool") and not practice_action:
            if wait_payload.get("critical_activities"):
                _, supplied = unweighted_critical_activities(learner_text)
                expected = {tuple(edge) for edge in wait_payload["critical_activities"]}
                if {tuple(edge[:2]) for edge in supplied} == expected:
                    arguments = dict(wait_payload["arguments"])
                    arguments["weighted_edges"] = [*arguments.get("weighted_edges", []), *supplied]
                    return await self._demo_from_arguments(turn, state, arguments)
                return await self._wait_state(turn, state, {
                    "wait_kind": "clarification", "prompt": wait_payload["prompt"],
                    "binding": dict(wait_payload.get("binding") or {}), "wait_payload": wait_payload,
                    "allow_free_text": True,
                })
            if wait_payload["tool"] == "simulate_example" and wait_payload.get("missing") == ["start"]:
                vertex = re.match(r"^\s*(?:从|起点(?:是|设为|改成)?)?\s*([A-Za-z])(?![A-Za-z])", learner_text)
                if vertex:
                    resume = {**resume, "answer": vertex[1].upper()}
            merged = self._merge_resume(command, resume)
            if merged.get("kind") == "wait_more":
                return await self._wait_state(turn, state, merged)
            arguments = dict(merged.get("arguments") or {})
            if (state.get("hints_only") and merged.get("kind") == "simulate_example"
                    and arguments.get("mode") != "practice"):
                try:
                    example = ExampleInput.model_validate(arguments)
                except ValueError as exc:
                    return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
                teaching = TeachingState.model_validate(state["teaching"])
                teaching.example_arguments = example.model_dump(
                    mode="json", exclude_unset=True, exclude={"mode", "prediction", "challenge", "comparison"},
                )
                state["teaching"] = dump_state(teaching)
                await self._save_teaching(turn, state)
                return self._finish_with_artifact(
                    state, self._example_hint(example.algorithm), "teaching_response", {},
                )
            command = merged
            state = {**state, "command": command, "resume": None, "explicit_command": True,
                     "practice_hint_rung": int(wait_payload.get("practice_hint_rung") or 0)}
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
        state = await self._resolve_capability(turn, state)
        capability = str(state.get("capability") or "tutor")
        resume = state.get("resume")
        if resume:
            return await self._resume_capability(turn, state, resume)
        message = str(state.get("message") or "")
        is_chat = turn.conversation_id.startswith("chat-")
        if is_chat:
            action = state.get("current_action") or {}
            pending = list(state.get("pending_actions") or [])
            scoped_action = bool(pending or (action.get("step_id") or 0) > 1)
            original = str(action.get("source_message") if scoped_action else (turn.input or {}).get("message") or "")
            if scoped_action and not action.get("source_message"):
                original = message
            if (not pending and not state.get("partial_replies")
                    and (_PUBLIC_EXERCISE.search(original) or _FOLLOWUP_REFERENCE.search(original)
                         or self._problem_data_supplied(original, topic_algorithm=_topic_from_message(message)["algorithm"])
                         or _REFERENCE_REQUEST.search(original) or any(_topic_from_message(original).values()))):
                # 单动作的明确主题及出站要求以学生原话为准，不用模型改写覆盖。
                message = original
                state["message"] = message
            if (capability == "tutor" and _REFERENCE_REQUEST.search(message)
                    and _REFERENCE_REQUEST.search(original) and _REFERENCE_EXPLANATION.search(original)):
                # 路由器有时只保留了检索指令。把需要讲解的剩余要求交回同一轮。
                if pending and pending[0]["capability"] == "tutor":
                    message = f"{message} {pending.pop(0)['instruction']}"
                    state["pending_actions"] = pending
                elif not pending and not state.get("partial_replies"):
                    message = original
                state["message"] = message
            topic = await self._remember_topic(turn, state, message)
            if (((capability in {"tutor", "practice"})
                 or (capability == "diagnose" and re.search(r"卡在|卡哪|错在|错哪|核对|定向补练", message)))
                    and topic.get("algorithm") == "bfs"
                    and BFS_COACH_REQUEST.search(message)
                    and not await self._independent_check(turn.stu_id, state["course_id"], state=state)):
                teaching = TeachingState.model_validate(state["teaching"])
                bfs_args = _drawing_from_wait_prompt(message) or teaching.example_arguments
                return await self._start_bfs_coaching(turn, state, bfs_args, message)
        if (is_chat and state.get("capability_source") != "explicit" and capability in {"tutor", "practice", "demo"}
                and practice_intent(original)):
            if capability != "practice":
                state = await self._switch_capability(turn, state, "practice")
            return await self._practice_turn(turn, state, original)
        if is_chat and _OPEN_REVIEW_REQUEST.search(message):
            if capability != "tutor":
                state = await self._switch_capability(turn, state, "tutor")
            return await self._coordinator_decision(turn, {
                **state, "steps": int(state.get("steps", 0)) + 1,
            })
        if turn.conversation_id.startswith("chat-") and _PUBLIC_EXERCISE.search(message):
            topic = self._active_topic(state, message)
            query = message if public_query(message, None) else f"{message} {self._topic_label(topic, '')}"
            arguments = {"query": query[:120], "kind": "exercise", "online": "expand"}
            if (section := topic.get("section_code")) and not topic.get("method"):
                arguments["section_code"] = section
            return await self._decision_state(turn, {**state, "explicit_command": True},
                                              self._tool_decision("find_reference", arguments, state))
        scoped_source = is_chat and _REFERENCE_REQUEST.search(message)
        if scoped_source:
            topic = self._active_topic(state, message)
            section = topic.get("section_code") or None
            label = self._topic_label(topic, "")
            query = message if public_query(message, None) or not label else f"{message[:80]} {label}"
            arguments = {"query": query[:120], "online": "expand"}
            if section:
                arguments["section_code"] = section
            state = await self._switch_capability(turn, state, "tutor")
            state["explicit_command"] = not bool(_REFERENCE_EXPLANATION.search(message))
            return await self._decision_state(turn, state, self._tool_decision(
                "find_reference", arguments, state))
        if is_chat and capability in {"tutor", "demo"} and explanation_only(original):
            if capability != "tutor":
                state = await self._switch_capability(turn, state, "tutor")
            return await self._coordinator_decision(
                turn, {**state, "message": original, "steps": int(state.get("steps", 0)) + 1},
            )
        if (is_chat and not scoped_source and capability in {"tutor", "demo"} and not state.get("hints_only")
                and not (scoped_action and capability == "tutor" and action.get("intent_explicit"))
                and not (turn.input or {}).get("material") and not _GENERIC_PRACTICE.search(message)
                and not _PRACTICE_REQUEST.search(message)):
            topic = self._active_topic(state, message)
            algorithm = topic.get("algorithm")
            if algorithm and (LONGER_ARRAY.search(original) or (
                PROCESS_REQUEST.search(original) and _DEMO_ACTION.search(original)
            )):
                state = await self._switch_capability(turn, state, "demo")
                return await self._demo_turn(turn, state, message)
            quick_topic = (algorithm == "quick_partition"
                           or (state.get("task_context") or {}).get("method") == "quick_partition")
            variant_request = quick_topic and _QUICK_VARIANT.search(message)
            if _DEMO_ACTION.search(message) and (
                variant_request or (algorithm and self._problem_data_supplied(message, topic_algorithm=algorithm))
            ):
                state = await self._switch_capability(turn, state, "demo")
                return await self._demo_turn(turn, state, message)
            if algorithm == "critical_path" and re.search(r"算|演示|画|绘图", message):
                missing, known = unweighted_critical_activities(message)
                if missing:
                    activities = "、".join(f"{start}→{end}" for start, end in missing)
                    return await self._wait_state(turn, state, {
                        "wait_kind": "clarification",
                        "prompt": f"请补上活动 {activities} 的持续时间，格式如 A-B(3)、B-C(4)。",
                        "wait_payload": {
                            "tool": "simulate_example", "critical_activities": missing,
                            "arguments": {"algorithm": "critical_path", "weighted_edges": known},
                        },
                        "allow_free_text": True,
                    })
                if known:
                    return await self._demo_from_arguments(
                        turn, state, {"algorithm": "critical_path", "weighted_edges": known},
                    )
            if algorithm and _DRAW_ACTION.search(message) and select_example(algorithm=algorithm, seed=0):
                state = await self._switch_capability(turn, state, "demo")
                return await self._demo_turn(turn, state, message)
        short_practice = (is_chat and capability == "practice" and _TOPIC_CONTINUATION.fullmatch(message)
                          and any(self._active_topic(state, message).values()))
        if (state.get("capability_needs_clarification") and not (turn.input or {}).get("material")
                and not scoped_source and not short_practice):
            if turn.conversation_id.startswith("chat-"):
                if question := state.get("clarification"):
                    return await self._apply_decision(turn, state, TeachingDecision(
                        kind="wait", strategy="clarify",
                        wait=WaitDirective(kind="clarification", prompt=question,
                                           expected_fields=["condition"], allow_free_text=True),
                    ))
                return await self._coordinator_decision(turn, {
                    **state, "steps": int(state.get("steps", 0)) + 1,
                })
            return await self._apply_decision(turn, state, self._capability_choice(state, capability))
        only_hint = state.get("hints_only") and not (
            _GENERIC_PRACTICE.search(message) or _PRACTICE_REQUEST.search(message)
        )
        if state.get("hints_only") and (capability == "demo" or (capability == "practice" and only_hint)):
            state = await self._switch_capability(turn, state, "tutor")
            capability = "tutor"
        if capability == "practice":
            return await self._practice_turn(turn, state, message)
        if capability == "demo":
            return await self._demo_turn(turn, state, message)
        if capability == "diagnose":
            return await self._diagnose_turn(turn, state, message)
        if capability == "plan":
            return await self._plan_turn(turn, state, message)
        if capability == "review":
            return await self._review_turn(turn, state, message)
        if capability == "task":
            return self._task_chat(turn, state)
        # tutor：保留“学生明确给出数据并要求计算/演示”的确定性前置；
        # 这不是“练习还是演示”的意图判断，而是工具参数抽取。
        if state.get("hints_only"):
            try:
                example = (self._visual_spec_arguments(state) or self._explicit_arguments(message)
                           or _drawing_from_wait_prompt(message)
                           or self._reused_example(state, allow_missing=True))
            except ValueError as exc:
                return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
            if example:
                return self._finish_with_artifact(state, self._example_hint(str(example.get("algorithm") or "")),
                                                  "teaching_response", {})
        explicit = None if state.get("hints_only") else await self._explicit_drawing_decision(turn, state, message)
        if explicit is not None:
            return explicit
        return await self._coordinator_decision(turn, {
            **state, "steps": int(state.get("steps", 0)) + 1,
        })


    async def _recent_chat_turns(self, turn) -> list[LearningTurn]:
        if not turn.conversation_id.startswith("chat-"):
            return []
        rows = await self.db.scalars(select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.input["course_id"].as_integer() == (turn.input or {}).get("course_id"),
            LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
            LearningTurn.status == "finished",
        ).order_by(LearningTurn.revision.desc()).limit(4))
        return list(rows)


    @staticmethod
    def _format_route_history(rows: list[LearningTurn]) -> list[str]:
        history = []
        for row in reversed(rows):
            message = str((row.input or {}).get("display_message") or (row.input or {}).get("message") or "")[:350]
            result = str((row.result or {}).get("response_text") or (row.result or {}).get("text") or "")[:450]
            if message:
                history.append(f"学生：{message}")
            if result:
                history.append(f"助教：{result}")
        return history


    async def _decide_after_observation(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        if (state.get("decision") or {}).get("name") == "review_open_answer" and state.get("tool_result"):
            return self._finish_explicit(state)
        # 具体栈序列已有确定性演算：直接收尾，避免模型再选择“让学生预测”而空转。
        if (state.get("decision") or {}).get("name") == "simulate_example":
            tool_result = state.get("tool_result") or {}
            if tool_result.get("algorithm") == "stack" and "feedback" not in tool_result and tool_result.get("steps"):
                from app.services.visual_fit import conflicts
                if not conflicts(str((turn.input or {}).get("message") or ""),
                                 state["decision"].get("arguments") or {}, tool_result):
                    return self._finish_stack(state)
                state = {**state, "tool_result": None, "last_observation": None,
                         "tool_error": {"code": "DEMO_INTENT_MISMATCH"}}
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





    # ------------------------------------------------------------------ Capability
    _ACCEPT_DEFAULT = re.compile(
        r"随便|随机|你定|你决定|都可以|都行|按你|用你的例子|来一个|开始吧|"
        r"^好(?:的)?$|^可以$|^同意$|^行$|没问题"
    )
    _CAPABILITY_CHOICES = {
        "practice": (
            {"id": "random_example", "label": "随机示例（推荐）", "recommended": True,
             "description": "随机抽一道预置题，先给题，你作答后判分"},
            {"id": "canvas", "label": "我在画布上画",
             "description": "自己加顶点、边、权值、起点，再出题或演示"},
            {"id": "paste", "label": "粘贴题目/边表",
             "description": "贴原题或 A-B、A-C，先确认再继续"},
            {"id": "demo", "label": "先完整演示",
             "description": "随机抽一个示例，直接展示全过程"},
        ),
        "demo": (
            {"id": "random_example", "label": "随机示例（推荐）", "recommended": True,
             "description": "随机抽一个预置示例，直接演示完整步骤"},
            {"id": "canvas", "label": "我自己画", "description": "用画布输入顶点、边、权值和起点"},
            {"id": "paste", "label": "粘贴题目/边表", "description": "贴边表或题目，确认后演示"},
            {"id": "practice", "label": "改成出题带练", "description": "先给题，你作答后判分"},
        ),
        "tutor": (
            {"id": "tutor", "label": "先讲解", "recommended": True, "description": "解释概念、步骤或教材依据"},
            {"id": "practice", "label": "出题带练", "description": "先给题，你作答后判分"},
            {"id": "demo", "label": "看演示", "description": "直接看确定性步骤和图示"},
            {"id": "diagnose", "label": "做诊断", "description": "读取本人证据，分析错因和卡点"},
        ),
    }

    @staticmethod








    @staticmethod
    def _clarification_wait(message: str) -> WaitDirective:
        text = message or ""
        if "bfs" in text.lower() or "广度" in text or "图" in text:
            return WaitDirective(
                kind="clarification",
                prompt=(
                    "我需要先确认题目信息：请给出图的顶点、边和起点"
                    "（例如 A-B、A-C，从 A 开始），以及你要写访问顺序、队列变化还是最短路径。"
                ),
                expected_fields=["vertices", "edges", "start", "question_type"],
            )
        return WaitDirective(
            kind="clarification",
            prompt="我需要先确认你的具体问题：请补充题目、范围，或你希望我先核对哪一部分。",
            expected_fields=["question", "scope"],
        )

    async def _coordinator_decision(self, turn, state: RuntimeGraphState,
                                    *, repair_error: str | None = None,
                                    model_attempts: int = 0) -> RuntimeGraphState:
        remaining = self._remaining(state)
        if remaining["model_calls"] <= 0 or remaining["steps"] < 0:
            return await self._partial_finish(turn, state, "协调者预算")
        focus = (state.get("task_context") or {}).get("reading_focus")
        generic_demo = (state.get("last_observation") or {}).get("kind") == "process_demo_request"
        repair_demo = (state.get("last_observation") or {}).get("kind") == "demo_mismatch"
        unavailable_kind = (state.get("last_observation") or {}).get("kind")
        reference_unavailable = unavailable_kind == "demo_reference_unavailable"
        practice_unavailable = unavailable_kind == "practice_constraint_unmet"
        clarification_only = reference_unavailable or practice_unavailable
        finalize_only = (remaining["model_calls"] <= 1 and not (
            generic_demo or repair_demo or clarification_only
        )) or bool(focus)
        teaching = TeachingState.model_validate(state["teaching"])
        message = str(state.get("message") or "")
        if state.get("last_observation") and isinstance(state["last_observation"], dict):
            text = state["last_observation"].get("text")
            if isinstance(text, str) and text:
                message = text
        independent_check = await self._independent_check(int(state["student_id"]), int(state["course_id"]), state=state)
        personalization = await self._personalization_enabled(int(state["student_id"]))
        personalization_context = await self._personalization_context(state, personalization)
        task_section = str((state.get("task_context") or {}).get("section_uid") or "")
        section_uid = task_section or self._section_uid or (
            teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None)
        capability = str(state.get("capability") or teaching.capability or "tutor")
        observation = dict(state.get("last_observation") or {})
        if "wait" in observation:
            observation["wait"] = public_wait(observation["wait"], (turn.input or {}).get("wait_kind"))
        if focus:
            if independent_check:
                return await self._reading_fallback(state, focus)
            prior = await self.db.scalar(select(LearningTurn).where(
                LearningTurn.stu_id == turn.stu_id,
                LearningTurn.conversation_id == turn.conversation_id,
                LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
                LearningTurn.status == "finished",
            ).order_by(LearningTurn.revision.desc()).limit(1))
            previous = ((prior.input or {}).get("task_context") or {}).get("reading_focus") if prior else None
            observation["reading_focus"] = {
                "label": focus["label"],
                "excerpt": wrap_untrusted("reading_focus", focus["excerpt"], ref=focus["focus_id"], limit=1800),
            }
            if previous == focus:
                observation["reading_focus"]["previous_question"] = wrap_untrusted(
                    "previous_question", str((prior.input or {}).get("message") or ""), limit=400)
                observation["reading_focus"]["previous_answer"] = wrap_untrusted(
                    "previous_answer", str((prior.result or {}).get("response_text") or ""), limit=900)
        if action := state.get("current_action"):
            observation["current_step"] = {
                "number": action.get("step_id"),
                "instruction": action["instruction"][:400],
                "pending_count": len(state.get("pending_actions", [])),
            }
        critical_path_intro = (
            not independent_check and not state.get("hints_only") and observation.get("name") == "find_reference"
            and teaching.topic.get("method") == "critical_path" and _REFERENCE_EXPLANATION.search(message)
        )
        if critical_path_intro:
            observation["course_facts"] = _CRITICAL_PATH_GUIDE
        learner_input = turn.input or {}
        review_prompt = (learner_input.get("wait_payload") or {}).get("source_message", "")
        review_instruction = state.get("message") if state.get("current_action") else learner_input.get("message")
        allow_open_review = any(_OPEN_REVIEW_REQUEST.search(str(text or "")) for text in (
            review_instruction, review_prompt,
        ))
        material_source = None if independent_check else await read_chat_material(
            self.db, turn, allow_previous=bool(_MATERIAL_FOLLOWUP.search(message)),
        )
        if material_source:
            source_turn, material = material_source
            observation["learner_material"] = {
                "kind": material["kind"],
                "excerpt": wrap_untrusted("learner_material", material["text"], ref=source_turn),
            }
        if observation.get("kind") == "tool" and state.get("scaffold_processed_turn") != turn.id:
            data = observation.get("result") if isinstance(observation.get("result"), dict) else {}
            feedback = data.get("feedback") if isinstance(data.get("feedback"), dict) else {}
            correct = feedback.get("correct") if type(feedback.get("correct")) is bool else data.get("correct")
            if type(correct) is bool:
                await self._record_scaffold(
                    turn, state,
                    outcome="independent_correct" if correct else "independent_incorrect",
                    evidence_ref=f"tool:{observation.get('name') or 'tool'}",
                )
                state["scaffold_processed_turn"] = turn.id
                teaching = TeachingState.model_validate(state["teaching"])
        addons = None
        if settings.TEACHING_RUNTIME_CONTEXT_ENRICHMENT_ENABLED:
            raw = str((state.get("current_action") or {}).get("source_message") or learner_input.get("message") or message)
            protected = independent_check or bool(state.get("hints_only"))
            reference = public_reference(await self._recent_chat_turns(turn), teaching, raw) if (
                not protected and REFERENCE_REQUEST.search(raw)
            ) else {}
            addons = build_turn_context(
                state=state, teaching=teaching, turn_input=learner_input, message=message,
                reference=reference, phase="coordinate", observation=observation, remaining=remaining,
                protected=protected, personalization=personalization, section_uid=section_uid,
            )
            addons["remaining_seconds"] = int(max(0, min(300, self._remaining_seconds(state))))
        allowed_action_names = (
            set() if focus or clarification_only else
            {"demonstrate_process"} if generic_demo else {"simulate_example"} if repair_demo else None
        )
        knowledge_pack = None
        builder = getattr(self, "_knowledge_pack_bundle", None)
        if builder is None:
            from app.services.kg_knowledge_pack import KnowledgePackService
            try:
                knowledge_pack, _ = await KnowledgePackService().build_with_gap(
                    self.db, int(state["student_id"]), course_id=int(state["course_id"]),
                    node_uid=str((state.get("task_context") or {}).get("node_uid") or "") or None,
                    section_uid=section_uid, focus=focus, message=message,
                    capability=capability,
                    allowed_action_names=sorted(allowed_action_names) if allowed_action_names is not None else None,
                )
            except Exception:  # noqa: BLE001
                knowledge_pack = None
        else:
            try:
                knowledge_pack, _ = await builder(
                    turn, state, message, node_uid=str(
                        (state.get("task_context") or {}).get("node_uid") or ""
                    ) or None, section_uid=section_uid, focus=focus,
                    capability=capability,
                    allowed_action_names=sorted(allowed_action_names) if allowed_action_names is not None else None,
                )
            except Exception:  # noqa: BLE001 — 小包异常不阻断协调者
                knowledge_pack = None
        payload = build_step_input(
            state=teaching, message=message, last_observation=observation,
            student_id=int(state["student_id"]), course_id=int(state["course_id"]),
            section_uid=section_uid,
            independent_check=independent_check, remaining=remaining, repair_error=repair_error,
            personalization_enabled=personalization,
            personalization_context=personalization_context,
            finalize_only=finalize_only,
            capability=capability,
            hints_only=bool(state.get("hints_only")),
            has_material=bool(material_source),
            allow_open_review=allow_open_review,
            allowed_action_names=allowed_action_names,
            allow_experts=not (focus or generic_demo or repair_demo or clarification_only),
            turn_context=addons,
            knowledge_pack=knowledge_pack,
        )
        if payload["context_budget"].get("fits") is False:
            if focus:
                return await self._reading_fallback(state, focus)
            return await self._partial_finish(turn, state, "当前题面与必要约束超出上下文预算")
        self._bump(state, "model_calls")
        completed = "\n\n".join(state.get("partial_replies") or [])
        await self._event(turn, "model_started", {"retry": bool(model_attempts), "completed_text": completed[:8000], **(
            {"context_sections": sorted(payload["turn_context"])} if payload.get("turn_context") else {}
        )})
        if not await self.renew_lease(
            turn.id, owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            generation=int(state.get("generation", 0)),
        ):
            raise ExecutionLost("租约续期失败，协调者调用已停止")
        model_timeout = self._call_timeout(
            state, settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS,
        )
        started = time.monotonic()
        try:
            if (isinstance(self.coordinator, TeachingStepClient) and capability == "tutor"
                    and turn.conversation_id.startswith("chat-") and not state.get("task_context")
                    and not (independent_check or state.get("hints_only") or material_source
                             or _HINT_REQUEST.search(message) or allow_open_review or critical_path_intro
                             or model_attempts)):
                decision, usage = await self._stream_student_reply(
                    turn, state, payload, teaching, message, completed, section_uid, finalize_only,
                    timeout=model_timeout,
                )
            else:
                decision, usage = await self._coordinator_decide(
                    student_id=int(state["student_id"]), payload=payload, timeout=model_timeout,
                )
        except CoordinatorError as exc:
            if focus:
                return await self._reading_fallback(state, focus)
            if reference_unavailable:
                return await self._problem_data_wait(
                    turn, state, message, observation["prompt"], input_mode="example_reference",
                )
            if practice_unavailable:
                return self._finish_with_artifact(state, observation["prompt"], unavailable_kind, observation)
            if state.get("stream_published"):
                # 预览已经发给学生，不再自动重生成，避免同一回合出现两段互相矛盾的正文。
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_OUTPUT_INVALID.value,
                    "message": "回复已开始发布，未自动重生成；请以已显示内容为准或稍后重试。"}}
            if exc.code == "MODEL_UNAVAILABLE":
                # 瞬时 5xx/超时只重试一次；预算不足或收尾调用保持失败，避免无限重试。
                if (not finalize_only and model_attempts < 1
                        and self._remaining(state)["model_calls"] > 0):
                    await asyncio.sleep(0.5)
                    return await self._coordinator_decision(
                        turn, state, model_attempts=model_attempts + 1)
                if state.get("current_action") and (state.get("artifacts") or state.get("partial_replies")):
                    return await self._partial_finish(
                        turn, state, "模型服务暂时不可用",
                        headline="本次回答未能完整生成",
                    )
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_UNAVAILABLE.value, "message": str(exc)[:200]}}
            if "practice" in str(exc) and "证据" in str(exc):
                # 模型在缺证据时误选练习：即使只剩收尾预算，也转成澄清等待，
                # 不把回合直接判失败，也不执行无证据的练习工具。
                fallback = TeachingDecision(
                    kind="wait", strategy="clarify",
                    rationale="缺少题目证据，先澄清再练习。",
                    expected_observation="学生补充图的顶点、边、起点或题型。",
                    wait=self._clarification_wait(message),
                )
                return await self._apply_decision(turn, state, fallback)
            if finalize_only:
                return await self._partial_finish(turn, state, "协调者收尾")
            if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                return await self._coordinator_decision(
                    turn, state, repair_error=make_repair_error(exc), model_attempts=model_attempts + 1)
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.MODEL_OUTPUT_INVALID.value, "message": str(exc)[:300]}}
        self._record_tokens(state, usage)
        if reference_unavailable:
            prompt = decision.wait.prompt if decision.kind == "wait" and decision.wait else observation["prompt"]
            return await self._problem_data_wait(turn, state, message, prompt, input_mode="example_reference")
        if practice_unavailable:
            question = decision.wait.prompt if decision.kind == "wait" and decision.wait else ""
            text = "\n\n".join(dict.fromkeys(filter(None, (observation["prompt"], question))))
            return self._finish_with_artifact(state, text, unavailable_kind, observation)
        if repair_demo and decision.kind not in {"wait", "tool"}:
            return await self._partial_finish(turn, state, "演算结果与要求不一致", headline="本次演示未能完成")
        if (critical_path_intro and decision.kind in {"respond", "finish"}
                and re.search(r"(?:AOV\s*[/／、或]\s*AOE|AOE\s*[/／、或]\s*AOV)\s*网", decision.reply or "", re.I)):
            decision = decision.model_copy(update={"reply": _CRITICAL_PATH_GUIDE, "artifact": None})
        if generic_demo and decision.kind == "wait" and decision.wait:
            decision.wait.binding["process_demo"] = True
        if repair_demo and decision.kind == "wait" and decision.wait:
            decision.wait.binding.update(capability="demo", input_mode="problem_data")
        if (not repair_demo and decision.kind == "tool" and decision.action is not None
                and _hash({"name": decision.action.name, "arguments": decision.action.arguments})
                in state.get("tool_history", [])):
            if finalize_only:
                return await self._partial_finish(turn, state, "协调者收尾")
            if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                return await self._coordinator_decision(
                    turn, state, repair_error="相同工具参数不能重复调用；请直接核对已有结果、追问或收尾。",
                    model_attempts=model_attempts + 1)
            return await self._partial_finish(turn, state, "重复查找未获得新结果")
        try:
            allowed_tools = set(tools_for(capability, independent=independent_check))
            if not material_source:
                allowed_tools.discard("verify_material_quotes")
            if not allow_open_review:
                allowed_tools.discard("review_open_answer")
            if state.get("hints_only"):
                allowed_tools.difference_update({"simulate_example", "demonstrate_method", "demonstrate_process",
                                                 "analyze_quantitative"})
            if generic_demo:
                allowed_tools.intersection_update({"demonstrate_process"})
            if repair_demo:
                allowed_tools.intersection_update({"simulate_example"})
            validate_decision(
                normalize_decision(decision), state=teaching, message=message,
                available_tool_names=allowed_tools,
                remaining=self._remaining(state),
                independent_check=independent_check or bool(state.get("hints_only")),
                section_uid=section_uid,
                finalize_only=finalize_only,
                knowledge_pack=knowledge_pack,
                answer_basis_message=str((turn.input or {}).get("message") or message),
            )
        except CoordinatorError as exc:
            if str(exc).startswith("ANSWER_BASIS:"):
                if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                    return await self._coordinator_decision(
                        turn, state, repair_error=make_repair_error(exc),
                        model_attempts=model_attempts + 1)
                await self._event(turn, "answer_basis_degraded", {
                    "reason": "validation_failure",
                    "error": str(exc)[:300],
                }, commit=False)
                return await self._apply_decision(turn, state, TeachingDecision(
                    kind="wait", strategy="clarify",
                    rationale="图谱依据声明不合法，降级为澄清，不展示假的图谱依据。",
                    expected_observation="学生补充具体知识点或问题后，再用可核验依据回答。",
                    wait=WaitDirective(
                        kind="clarification",
                        prompt="图上暂时没有可核验的依据，我先不展开关系判断。请补充你指的是哪两个知识点或具体问题。",
                        expected_fields=["question"],
                    ),
                ))
            if focus:
                return await self._reading_fallback(state, focus)
            if state.get("stream_published"):
                return {**state, "phase": "failed", "error": {
                    "code": ErrorCode.MODEL_OUTPUT_INVALID.value,
                    "message": "回复已开始发布，未自动重生成；请以已显示内容为准或稍后重试。"}}
            if "practice" in str(exc) and "证据" in str(exc):
                fallback = TeachingDecision(
                    kind="wait", strategy="clarify",
                    rationale="缺少题目证据，先澄清再练习。",
                    expected_observation="学生补充图的顶点、边、起点或题型。",
                    wait=self._clarification_wait(message),
                )
                return await self._apply_decision(turn, state, fallback)
            if finalize_only:
                return await self._partial_finish(turn, state, "协调者收尾")
            if model_attempts < 1 and self._remaining(state)["model_calls"] > 0:
                return await self._coordinator_decision(
                    turn, state, repair_error=make_repair_error(exc), model_attempts=model_attempts + 1)
            return {**state, "phase": "failed", "error": {
                "code": ErrorCode.MODEL_OUTPUT_INVALID.value, "message": str(exc)[:300]}}
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        await self._event(turn, "model_finished", {"duration_ms": int((time.monotonic() - started) * 1000)})
        return await self._apply_decision(turn, state, decision)

    async def _stream_student_reply(
        self, turn, state: RuntimeGraphState, payload: dict[str, Any], teaching: TeachingState,
        message: str, completed: str, section_uid: str | None, finalize_only: bool,
        *, timeout: float | None = None,
    ) -> tuple[TeachingDecision, dict[str, Any]]:
        """从已授权的普通讲解提取公开正文，终态仍以完整校验结果为准。"""
        document = ""
        published = ""
        last_publish = 0.0
        authorized = False

        async def publish(chunk: str) -> None:
            nonlocal document, published, last_publish, authorized
            document += chunk
            now = time.monotonic()
            if now - last_publish < 0.15:
                return
            parsed = student_reply_prefix(document)
            if parsed is None:
                return
            metadata, prefix = parsed
            if len(prefix) - len(published) < 24 or len(prefix) > 3000:
                return
            if not authorized:
                try:
                    validate_decision(
                        TeachingDecision.model_validate({**metadata, "reply": prefix}),
                        state=teaching, message=message, available_tool_names=set(),
                        remaining=self._remaining(state), independent_check=False,
                        section_uid=section_uid, finalize_only=finalize_only,
                        knowledge_pack=payload.get("knowledge_pack"),
                    )
                except ValueError:
                    return
                authorized = True
            await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
            text = "\n\n".join(part for part in (completed, sanitize_assistant_reply(prefix)) if part)
            await self._event(turn, "text_preview", {"text": text[:8000]})
            state["stream_published"] = True
            published, last_publish = prefix, now

        return await self.coordinator.decide_streaming(
            student_id=int(state["student_id"]), payload=payload, on_chunk=publish, timeout=timeout,
        )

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
            **({"answer_basis": decision.answer_basis.model_dump(mode="json")}
               if decision.answer_basis is not None else {}),
        })
        if decision.answer_basis is not None:
            await self._event(turn, "answer_basis_selected", {
                "mode": decision.answer_basis.mode,
                "note": decision.answer_basis.note[:240],
                "evidence_refs": list(decision.evidence_refs)[:8],
            }, commit=False)
        for artifact_id in stale.get("artifacts", []):
            await self._event(turn, "artifact_stale", {"artifact_id": artifact_id})
        await self._event(turn, "budget_updated", self._remaining(state))
        if decision.kind == "wait" and decision.wait:
            wait_binding = decision.wait.binding or {}
            source_limit = 1200 if wait_binding.get("input_mode") == "problem_data" else 400
            return await self._wait_state(turn, state, {
                "wait_kind": decision.wait.kind, "prompt": decision.wait.prompt,
                "options": [item.model_dump(mode="json") for item in decision.wait.options],
                "allow_free_text": decision.wait.allow_free_text,
                "free_text_label": decision.wait.free_text_label,
                "binding": {
                    "strategy": decision.strategy,
                    "expected_fields": decision.wait.expected_fields,
                    "evidence_refs": decision.evidence_refs,
                    **wait_binding,
                },
                "wait_payload": {
                    "strategy": decision.strategy,
                    "capability": teaching.capability,
                    "expected_fields": decision.wait.expected_fields,
                    "evidence_refs": decision.evidence_refs,
                    "source_message": str(state.get("message") or "")[:source_limit],
                    **{
                        key: value for key, value in wait_binding.items()
                        if key in {"tool", "arguments", "missing", "example_id", "title",
                                   "topic", "input_mode", "capability", "process_demo"}
                    },
                },
            })
        if decision.kind == "tool" and decision.action:
            arguments = dict(decision.action.arguments)
            section_uid = self._section_uid or (
                teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None)
            if decision.action.name in {"read_learning_evidence", "read_visible_source"} and section_uid:
                arguments["section_uid"] = section_uid
            return {**state, "phase": "decided",
                    "explicit_command": state.get("explicit_command") or decision.action.name == "demonstrate_process",
                    "decision": {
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
        base_decision: dict[str, Any] = {
            "kind": "finish", "text": text,
            "artifact_type": artifact.type if artifact else
            ("teaching_response" if decision.kind in ("respond", "refuse") else "teaching_finish"),
            "artifact_status": "draft", "artifact": result_artifact,
        }
        if decision.answer_basis is not None:
            base_decision["answer_basis"] = decision.answer_basis.model_dump(mode="json")
        return {**state, "phase": "decided", "decision": base_decision}

    # ------------------------------------------------------------------ 工具/专家

    def _tool_result_differences(self, state, name, arguments, data) -> list[str]:
        from app.services.visual_fit import conflicts
        message = state.get("tool_request_text", "")
        if name in {"simulate_example", "demonstrate_method", "demonstrate_process"}:
            if issues := conflicts(message, arguments, data):
                return issues
        return demo_discrepancy(state.get("demo_expectation") or {}, name, arguments, data)

    async def node_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        decision = state.get("decision") or {}
        result = await super().node_tool(state)
        if decision.get("name") and (result.get("tool_result") is not None or result.get("tool_error")):
            fingerprint = _hash({"name": decision["name"], "arguments": decision.get("arguments") or {}})
            result["tool_history"] = list(dict.fromkeys([*state.get("tool_history", []), fingerprint]))
            if settings.TEACHING_RUNTIME_CONTEXT_ENRICHMENT_ENABLED:
                activity = {"name": str(decision["name"]), "status": "completed"}
                if error := result.get("tool_error"):
                    activity.update(status="failed", code=str(error.get("code") or "TOOL_ERROR"))
                result["tool_activity"] = [*state.get("tool_activity", [])[-3:], activity]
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
        decision = state.get("decision") or {}
        name = str(decision.get("name") or "tool")
        arguments = dict(decision.get("arguments") or {})
        data = state.get("tool_result") or {}
        if name == "demonstrate_method":
            # 固定示例也必须留下可执行参数。无等价演算时不要误用更早的数组。
            teaching.example_arguments = dict(data.get("parameters") or {})
        if name == "simulate_example" and data.get("algorithm"):
            teaching.example_arguments = {
                key: value for key, value in arguments.items()
                if key not in {"prediction", "mode", "challenge", "comparison"}
            }
            if arguments.get("mode", "demonstrate") == "demonstrate" and state.get("artifact"):
                parameters = interactive.public_parameters(arguments)
                state["artifact"]["data"]["parameters"] = parameters
                state["artifact"]["data"]["practice_forms"] = interactive.available_forms(parameters)
                if data.get("algorithm") == "merge_sort_full":
                    presentation = (state.get("demo_expectation") or {}).get("presentation") or "process"
                    state["artifact"]["data"]["presentation"] = presentation
                    if presentation == "table":
                        state["text"] = f"{data.get('description', '')}\n\n下方表格展示每一趟归并后的数组。"
        summary = str(state.get("text") or "")
        summary_limit = 2600 if name == "read_fact_card" else 1200
        if name == "read_visible_source":
            summary = wrap_untrusted("visible_excerpt", summary, ref=str(data.get("chunk_id") or ""), limit=900)
        task = state.get("task_context") or {}
        run_id = str(task.get("run_id") or "") or None
        section_uid = str(task.get("section_uid") or data.get("section_uid") or "") or None
        ref = f"tool:{name}:{section_uid or 'course'}:{state.get('steps', 0)}"
        add_evidence(teaching, kind=name, ref=ref, summary=summary[:summary_limit], data={
            key: value for key, value in data.items()
            if key in {
                "section_uid", "section_name", "status", "source_count", "step_count",
                "algorithm", "wpl", "target", "distance", "found", "no_record",
                "method", "detail_key", "rule",
                "step", "field", "chosen", "expected",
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
                    data={"hypotheses": hypotheses[:8], "unknowns": (learner.get("unknowns") or [])[:8],
                          "diagnostics": (learner.get("diagnostics") or [])[:8]},
                    run_id=run_id, section_uid=section_uid,
                )
        state["teaching"] = dump_state(teaching)
        state["last_observation"] = {
            "kind": "tool", "name": name, "ok": True, "summary": summary[:summary_limit],
            "arguments": arguments,
            "algorithm": data.get("algorithm"),
            "status": data.get("status"),
            "artifact_id": (state.get("artifact") or {}).get("artifact_id"),
        }
        if name == "read_learning_memory":
            # 记忆工具只返回学生本人断言；必须把 claim 交给协调者，
            # 否则模型只看到“有 1 条记录”却无法按记录调整讲法。
            state["last_observation"].update(
                memory_observation(data, summary, summary_limit)
            )
        if artifact := state.get("artifact"):
            artifacts = state.get("artifacts") or []
            if all(item["artifact_id"] != artifact["artifact_id"] for item in artifacts):
                state["artifacts"] = [*artifacts, artifact]
        if name == "find_reference":
            sources = data.get("sources") or []
            state["last_observation"].update(
                source_count=len(sources), online_status=data.get("online_status"),
                source_guides=[
                    {key: item[key] for key in ("title", "publisher", "guide", "review_status", "allowed_uses", "kind")
                     if key in item} for item in sources[:5]
                ],
            )
        if name == "analyze_quantitative":
            state["last_observation"]["calculation"] = data
        if name == "verify_material_quotes":
            state["last_observation"]["quote_check"] = wrap_untrusted(
                "quote_check", json.dumps(data, ensure_ascii=False), ref=str(data["source_turn"]),
            )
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
            await checkpoint_or_commit(self.db)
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
        await checkpoint_or_commit(self.db)
        if not await self.renew_lease(
            turn.id, owner=str(state.get("lease_owner") or turn.lease_owner or ""),
            generation=int(state.get("generation", 0)),
        ):
            raise ExecutionLost("租约续期失败，专家调用已停止")
        try:
            task_section = str((state.get("task_context") or {}).get("section_uid") or "")
            result = await asyncio.wait_for(
                self.experts.run(
                    student_id=turn.stu_id, course_id=self._course_id(turn),
                    section_uid=task_section or self._section_uid or (
                        teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else None),
                    turn_id=turn.id, execution_id=turn.execution_id, step_no=int(state.get("steps", 0)),
                    role=role, purpose=purpose, input_refs=list(decision.get("input_refs") or []),
                    question=str(decision.get("question") or ""), state=teaching,
                ),
                timeout=self._call_timeout(state, settings.TEACHING_RUNTIME_EXPERT_TIMEOUT_SECONDS),
            )
        except TimeoutError:
            row.status = "failed"
            row.error_code = "EXPERT_TIMEOUT"
            row.error_message = "专家调用超过本次回合剩余时间"
            row.finished_at = utcnow()
            await checkpoint_or_commit(self.db)
            await self._event(turn, "expert_error", {
                "expert_call_id": call_id, "role": role, "status": "failed",
                "error_code": "EXPERT_TIMEOUT",
            }, execution_id=turn.execution_id)
            state["expert_result"] = {
                "expert_call_id": call_id, "role": role, "purpose": purpose,
                "status": "failed", "error_code": "EXPERT_TIMEOUT",
            }
            state["last_observation"] = {
                "kind": "expert", "role": role, "status": "failed",
                "summary": "专家调用超时，未采纳任何结论。",
            }
            state["steps"] = int(state.get("steps", 0)) + 1
            await self._save_teaching(turn, state, event={"kind": "expert", "role": role})
            return {**state, "phase": "tool_done"}
        except Exception:
            row.status = "failed"
            row.error_code = "EXPERT_UNAVAILABLE"
            row.finished_at = utcnow()
            await checkpoint_or_commit(self.db)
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
        await checkpoint_or_commit(self.db)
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


    async def run_turn(self, turn_id: str, *, owner: str | None = None):
        """执行结束后返回 P4 快照，保证 run_turn 与 HTTP snapshot 字段一致。"""
        result = await super().run_turn(turn_id, owner=owner)
        if result is None:
            return None
        turn = await self.db.get(LearningTurn, turn_id)
        if turn is None or turn.deleted_at is not None:
            return result
        return await self.snapshot(turn.stu_id, turn_id)

    async def snapshot(self, student: int, turn_id: str) -> RuntimeTurnSnapshot:
        base = await super().snapshot(student, turn_id)
        turn = await self._turn(student, turn_id)
        context = await self._turn_context(turn, lock=False)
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
        result = dict(base.result or {})
        if not result:
            result = {
                "text": (base.wait.prompt if base.wait else ""),
                "artifacts": [],
                "capability": teaching.capability,
                "capability_label": teaching.capability,
                "status": "waiting" if base.status.value == "waiting" else base.status.value,
                "response_text": (base.wait.prompt if base.wait else ""),
                "sources": [], "render_hints": {"capability": True},
                "usage": {}, "error": None, "trace": [], "trace_ref": None,
            }
        return base.model_copy(update={
            "result": result,
            "capability": teaching.capability,
            "capability_state": dict(teaching.capability_state),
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

    async def teaching_state(
        self, student: int, course_id: int, *, conversation_id: str | None = None,
    ) -> dict[str, Any]:
        context = await self._resolve_context(student, course_id, conversation_id, lock=False)
        teaching = load_state(context.teaching_state)
        return {**public_state(teaching), "version": int(context.teaching_version or 0)}

    # ------------------------------------------------------------------ 等待恢复

    async def resume_wait(self, student: int, wait_id: str, body: ResumeRuntimeWait):
        return await super().resume_wait(student, wait_id, body)

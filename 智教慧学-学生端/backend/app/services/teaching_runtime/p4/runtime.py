"""P4 教学运行时：在 P3 持久回合上增加教学状态、协调者多步循环与专家节点。

只使用一个根图；工具/专家返回后统一回到协调者，不复制第二套循环。
写入仍只发生在运行时表、教学状态和工作状态，不提交正式学习命令。
"""
from __future__ import annotations

import asyncio
import hashlib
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
from app.models.consolidation import UserPreference
from app.models.teaching_runtime import LearningExecution, LearningExpertCall, LearningTurn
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
    student_reply_prefix,
    validate_decision,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.experts import ExpertPort, LiveExpertPort
from app.services.learning_online_search import public_query
from app.services.learning_example_algorithms import circular_queue_trace
from app.services.learning_external_exercises import exercise_reference, inline_exercise_reference
from app.services import learning_skill_diagnostics as skills, learning_interactive_examples as interactive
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


_GENERIC_PRACTICE = re.compile(r"带我做|带我学|来一道|做一道|练一道|出.*题|给.*题")
_SECTION_CODE = re.compile(r"\d+\.\d+")
_ACTION_BOUNDARY = re.compile(r"[，,；;。！？\n]\s*(?=再|然后|接着|最后|随后)")
_HINT_ONLY = re.compile(
    r"(?:只|先|就)\s*(?:给|要)[^。！？]{0,8}提示|只\s*提示|不剧透|我先(?:回答|答)|我做你看|"
    r"别.{0,6}(?:告诉|给|展示).{0,5}(?:答案|完整步骤|完整解法)|"
    r"不要.{0,6}(?:完整|直接).{0,4}(?:答案|步骤|解法)"
)
_HINT_REQUEST = re.compile(
    r"(?:^|[，,。！？；\n])\s*(?:(?:请|能否|能|可以|先|只)\s*)*"
    r"(?:(?:给|来|要|想要|看)[^。！？]{0,12}提示|提示一下)"
)
_PRACTICE_REQUEST = re.compile(r"考我|练习|预测|测验|测试|小测|我来答")
_AFTER_ANSWER = re.compile(
    r"(?:等我|我|等)?(?:答完|做完|回答后|作答后)[，、 ]*再?((?:讲|解释|说明)[^，,；;。！？\n]{0,160})"
)
_PLAN_WIDE_HINT = re.compile(
    r"(?:全程|全都|所有步骤|每一步|从头到尾)[^，,；;。！？]{0,12}(?:" + _HINT_ONLY.pattern + r")"
)
_PLAN_TIME_CHANGE = re.compile(
    r"(?:我)?(?:现在|今晚|时间|时长)?\s*(?:只剩|只有|还剩|改成|改为|缩到|缩成)\s*"
    r"(?:[1-9]\d{0,2}|[一二两三四五六七八九十百]{1,4})\s*分钟[。！ ]*"
)
_PLAN_STEP_CHANGE = re.compile(r"(?:把)?第\s*([1-7])\s*步(?:改成|改为)\s*(.{1,400})")
_REUSE_GRAPH = re.compile(r"(?:同一批|同一组|刚才|上一步|原来|原先)(?:的|那张|那个|这些)?(?:图|边|例子)|复用(?:刚才的)?(?:图|边)")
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
_EXERCISE_CARD_REQUEST = re.compile(
    r"(?:出|给我|来|找|搜|查|选|换|想(?:做|练)|带我(?:做|练))[^，,。！？；]{0,24}(?:一道|一题)|出题|考我"
)
_EXERCISE_ONLINE = re.compile(r"网上|上网|在线|联网|外部|外站|站外|原站|原题|公开题")
_REFERENCE_EXPLANATION = re.compile(r"讲讲|讲解|解释|对照|说明|比较|怎么|为什么|理解|什么是")
_CRITICAL_PATH_GUIDE = (
    "关键路径用 AOE 网说明：顶点表示事件，有向边表示活动，边权是活动耗时。"
    "从工程源点到汇点耗时最长的路径决定最短完工时间，可以同时有多条关键路径。"
    "例如两条并行路径分别耗时 7 天和 5 天，工程要等两条都完成，所以最早第 7 天完工。"
    "AOV 网用顶点表示活动，两种表示的含义需要区分。"
)
_DRAW_REQUEST = re.compile(r"画.{0,8}图|绘图|图示|有向图|带权图|AOE\s*网", re.I)
_DRAW_ACTION = re.compile(r"画[^，,。！？；]{0,18}图|绘图|图示|演示.{0,10}(?:拓扑|关键路径)|(?:拓扑|关键路径).{0,10}演示")
_DEMO_ACTION = re.compile(r"演示|演练|跑一遍|走一遍|逐步展示|看.{0,6}(?:流程|过程)|流程图")
_QUICK_VARIANT = re.compile(r"双指针|交换法|哨兵划分|挖坑法|填坑法|\b(?:lomuto|hoare)\b|三路|three[ -]way", re.I)
_DATA_DECLARATION = re.compile(r"(?:数组|序列|容量|操作序列|目标值)\s*(?:是|为|[：:=]|\d)")
_QUICK_PIVOT = re.compile(r"(?:枢轴|基准)(?:的)?下标\s*(?:为|是|=|：|:)?\s*(\d+)")
_QUICK_PIVOT_VALUE = re.compile(r"(?:枢轴|基准)(?:值)?\s*(?:为|是|=|：|:)\s*(-?\d+)")
_TOPIC_SWITCH = re.compile(r"^(?:那[就，, ]*)?(?:换成|换到|改练|改成|换个知识点)")
_NEXT_PRACTICE = re.compile(
    r"(?:(?:这|那)(?:一)?道题(?:目)?(?:不太好|不合适|太难了?|太简单了?)[，,。！! ]+)?"
    r"(?:那[就，, ]*)?(?:能不能|能否|能|可以|请|麻烦)?\s*(?:帮我|给我)?\s*"
    r"(?:(?:再)?换(?:一?道(?:题|练习)?|个(?:题目?|练习)|一?题)|"
    r"(?:再来|随机(?:来|出)?)(?:一)?道(?:题|练习)?)"
    r"(?:吗|吧|呢)?[。！!？?]*"
)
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


def _legacy_wait_capability(wait_payload: dict[str, Any]) -> str:
    """旧等待没有能力字段时的兼容分类；新等待一律显式存储能力。"""
    stored = str(wait_payload.get("capability") or "").strip()
    if stored in {"practice", "demo"}:
        return stored
    prompt = str(wait_payload.get("prompt") or "")
    if re.search(r"练习|出题|作答|队列变化|访问顺序|下一次|判分", prompt):
        return "practice"
    if re.search(r"画|演示|演算|步骤", prompt):
        return "demo"
    return stored or "tutor"


def _drawing_from_wait_prompt(prompt: str) -> dict[str, Any] | None:
    """等待问题里已经给出边表/起点时，同意后直接执行那张图。"""
    text = f"{prompt} 画图"
    bfs = bfs_drawing_check_from_message(text)
    if bfs:
        return {
            "algorithm": "bfs",
            "edges": [list(edge) for edge in bfs.edges],
            "start": bfs.start,
        }
    graph = graph_algorithm_check_from_message(text)
    if graph:
        arguments: dict[str, Any] = {"algorithm": graph.algorithm}
        if graph.weighted_edges is not None:
            arguments["weighted_edges"] = [list(edge) for edge in graph.weighted_edges]
        if graph.edges is not None:
            arguments["edges"] = [list(edge) for edge in graph.edges]
        if graph.start:
            arguments["start"] = graph.start
        if graph.algorithm == "dfs":
            arguments["directed"] = graph.directed
        return arguments
    shortest = shortest_path_check_from_message(text)
    if shortest:
        return {
            "algorithm": "shortest_path",
            "weighted_edges": [list(edge) for edge in shortest.weighted_edges],
            "start": shortest.start,
            "target_vertex": shortest.target,
            "path_method": "dijkstra",
            "directed": shortest.directed,
        }
    return None


class P4TeachingRuntime(TeachingRuntime):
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

    async def _partial_finish(self, turn, state: RuntimeGraphState, reason: str) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        last = state.get("last_observation") or {}
        summary = str(last.get("summary") or last.get("text") or "").strip()
        text = f"已达到本次只读边界（{reason}）。已保留当前教学状态和已核实结果；没有创建任务、判分或写掌握度。"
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
                or decision.get("artifact_type") == "teaching_partial" or not pending):
            return proposed
        reply = str(decision.get("text") or proposed.get("text") or "").strip()
        previous = list(proposed.get("partial_replies") or [])
        if reply:
            previous.append(reply)
            turn = await self._turn(proposed["student_id"], proposed["turn_id"])
            await self._ensure_not_cancelled(turn, int(proposed.get("generation", 0)))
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
        }

    async def _node_decide(self, state: RuntimeGraphState) -> RuntimeGraphState:
        if not settings.TEACHING_RUNTIME_TEACHING_ENABLED:
            return await super().node_decide(state)
        turn = await self._turn(state["student_id"], state["turn_id"])
        await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
        state = await self._sync_task_context(turn, state)
        if (focus := (state.get("task_context") or {}).get("reading_focus")) and not (
            _REFERENCE_REQUEST.search(str(state.get("message") or ""))
            or (state.get("decision") or {}).get("name") == "find_reference"
        ):
            if (quick_reading_answer(focus, state["message"])
                    or await self._independent_check(state["student_id"], state["course_id"], state=state)):
                return await self._reading_fallback(state, focus)
            return await self._coordinator_decision(turn, state)
        if state.get("tool_result") is not None or state.get("expert_result") is not None or state.get("tool_error") is not None:
            if lookup := (state.get("decision") or {}).get("adaptive_practice"):
                data = state.get("tool_result") or {}
                sources = {item["id"] for item in data.get("sources", ()) if item.get("id")}
                state = {**state, "decision": None, "tool_result": None, "tool_error": None,
                         "artifact": None, "text": "", "explicit_command": False}
                return await self._adaptive_chat_practice(
                    turn, state, practice_selection.NextPractice(**lookup), sources=sources,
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
        if resume and (practice := wait_payload.get("scenario_practice")):
            return await self._resume_scenario_practice(turn, state, practice, learner_text, resume_selected)
        if not resume and command.get("kind") == "practice_example":
            options = command.get("arguments") or {}
            return await self._start_scenario_practice(turn, state, options.get("base_turn_id"), options.get("form"))
        if not resume and command.get("kind") == "skill_practice":
            options = command.get("arguments") or {}
            return await self._start_skill_practice(turn, state, options.get("skill_id"))
        if not resume and command.get("kind") == "edit_example":
            options = command.get("arguments") or {}
            if options.get("restore_baseline") is True:
                return await self._restore_example_baseline(turn, state, options.get("base_turn_id"))
            return await self._start_example_comparison(turn, state, options.get("changes"), options.get("base_turn_id"))
        if (not resume and command.get("kind") in (None, "auto") and not state.get("visual_spec")
                and not state.get("current_action") and not state.get("pending_actions")
                and not (turn.input or {}).get("material")
                and (base := self._reused_example(state, allow_missing=True))):
            if changes := interactive.spoken_change(learner_text, base):
                return await self._start_example_comparison(turn, state, changes)
            if form := interactive.spoken_practice(learner_text):
                return await self._start_scenario_practice(turn, state, None, form)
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
        if (not resume and command.get("kind") in (None, "auto") and state.get("capability") in ("auto", "practice")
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
                and not _ACTION_BOUNDARY.search(learner_text)):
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
            original = str((turn.input or {}).get("message") or "")
            pending = list(state.get("pending_actions") or [])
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
            if (capability in {"tutor", "diagnose", "practice"} and topic.get("algorithm") == "bfs"
                    and BFS_COACH_REQUEST.search(message)
                    and not await self._independent_check(turn.stu_id, state["course_id"], state=state)):
                teaching = TeachingState.model_validate(state["teaching"])
                bfs_args = _drawing_from_wait_prompt(message) or teaching.example_arguments
                return await self._start_bfs_coaching(turn, state, bfs_args, message)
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
        if (is_chat and not scoped_source and capability in {"tutor", "demo"} and not state.get("hints_only")
                and not (turn.input or {}).get("material") and not _GENERIC_PRACTICE.search(message)
                and not _PRACTICE_REQUEST.search(message)):
            topic = self._active_topic(state, message)
            algorithm = topic.get("algorithm")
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
            if (capability == "tutor" and state.get("capability_source") != "explicit"
                    and _DEMO_ACTION.search(message) and re.search(r"算法|流程图", message)):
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

    @staticmethod
    def _example_hint(algorithm: str) -> str:
        hints = {
            "bfs": "先写下当前队首，再核对它的邻点里哪些已入过队。只把还没发现的邻点按题目指定顺序放到队尾。",
            "stack": "从空栈开始，只在右端操作。每次出栈划掉右端一个元素，做完再查看右端。",
            "circular_queue": "把这一步的操作和队列是否满或空分开判断。只有操作成功，才移动相应指针并检查是否回绕。",
            "tree_inorder": "先找到当前子树最左侧还没处理的节点。回到父节点前，先确认左子树是否已经处理完。",
            "tree_traversal": "把这棵树分成根、左子树和右子树，先按题目指定的遍历规则判断根在三者中的位置。",
            "shortest_path": "先比较当前已知距离，再对本轮选中点的邻边检查是否需要更新距离。",
            "binary_search": "先按题目的区间与取整规则计算中点，再比较目标值，确定该缩掉哪一半。",
            "quick_partition": "先找到题目给的枢轴，核对当前左右边界各自要满足的条件。",
            "huffman": "每一轮先在还没合并的节点里找最小的两项，合并之后再把新权值放回候选。",
        }
        return hints.get(algorithm, "先写出当前状态，再只做一步操作。对照题目的规则检查哪些量应该改变，哪些应该原样保留。")

    @staticmethod
    def _reused_example(state: RuntimeGraphState, *, allow_missing: bool = False) -> dict[str, Any] | None:
        action = state.get("current_action") or {}
        if not action.get("reuse_example"):
            return None
        teaching = TeachingState.model_validate(state["teaching"])
        if not teaching.example_arguments:
            if allow_missing:
                return None
            raise ValueError("这段对话还没有可复用的例子，请补充原题或图。")
        arguments = dict(teaching.example_arguments)
        previous_algorithm = arguments.get("algorithm")
        topic = _topic_from_message(str(action.get("instruction") or ""))
        requested_method = action.get("method") or topic.get("method")
        requested_algorithm = algorithm_id(requested_method)
        if requested_algorithm and requested_algorithm != previous_algorithm:
            if requested_algorithm == "topological" and previous_algorithm == "critical_path":
                edges = list(dict.fromkeys(tuple(edge[:2]) for edge in arguments.get("weighted_edges", [])))
                return {"algorithm": "topological", "edges": edges}
            if {previous_algorithm, requested_algorithm} != {"bfs", "dfs"}:
                if allow_missing:
                    return None
                raise ValueError("这个方法不能直接沿用原例的数据格式，请提供符合新方法的题目或图。")
            arguments["algorithm"] = requested_algorithm
            if requested_algorithm == "dfs":
                arguments.setdefault("directed", False)
            elif arguments.pop("directed", False) and action.get("directed") is not False:
                if allow_missing:
                    return None
                raise ValueError("原图是有向图，当前 BFS 只支持无向图。请确认是否按无向边重新演算。")
        if (start := action.get("start")) is not None:
            start = str(start).upper()
            edges = arguments.get("edges") or arguments.get("weighted_edges") or []
            vertices = {point for edge in edges for point in edge[:2]}
            if start not in vertices:
                if allow_missing:
                    return None
                raise ValueError("这个起点不在原图中，请从图里的顶点选择一个起点。")
            arguments["start"] = start
        if action.get("directed") is not None:
            if arguments.get("algorithm") in {"dfs", "shortest_path"}:
                arguments["directed"] = action["directed"]
            elif action["directed"] and arguments.get("algorithm") == "bfs":
                if allow_missing:
                    return None
                raise ValueError("当前 BFS 演算只支持无向图，请确认题目要求。")
        return arguments

    async def _route_history(self, turn) -> list[str]:
        if not turn.conversation_id.startswith("chat-"):
            return []
        rows = await self.db.scalars(select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
            LearningTurn.status == "finished",
        ).order_by(LearningTurn.revision.desc()).limit(4))
        history = []
        for row in reversed(list(rows)):
            message = str((row.input or {}).get("display_message") or (row.input or {}).get("message") or "")[:350]
            result = str((row.result or {}).get("response_text") or (row.result or {}).get("text") or "")[:450]
            if message:
                history.append(f"学生：{message}")
            if result:
                history.append(f"助教：{result}")
        return history

    @staticmethod
    def _chat_practice_grade(turn) -> dict[str, Any]:
        if turn.kind != "resume" or turn.status != "finished":
            return {}
        for artifact in (turn.result or {}).get("artifacts", []):
            data = artifact.get("data") or {}
            if artifact.get("type") == "practice_feedback" and type(data.get("correct")) is bool:
                return data
            if artifact.get("type") == "simulate_example" and type((data.get("feedback") or {}).get("correct")) is bool:
                payload = (turn.input or {}).get("wait_payload") or {}
                return {**data["feedback"], "assisted": bool(payload.get("practice_hint_rung"))}
        return {}

    async def _last_graded_chat_practice(self, turn):
        """只从紧邻的带练判分续题，近期同会话独立作答用于排列后续考查项。"""
        rows = (await self.db.scalars(select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
        ).order_by(LearningTurn.revision.desc()).limit(12))).all()
        if not rows or not (grade := self._chat_practice_grade(rows[0])):
            return None
        payload = (rows[0].input or {}).get("wait_payload") or {}
        return payload, grade, [self._chat_practice_grade(prior) for prior in rows[1:]]

    async def _decide_after_observation(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        if (state.get("decision") or {}).get("name") == "review_open_answer" and state.get("tool_result"):
            return self._finish_explicit(state)
        # 具体栈序列已有确定性演算：直接收尾，避免模型再选择“让学生预测”而空转。
        if (state.get("decision") or {}).get("name") == "simulate_example":
            tool_result = state.get("tool_result") or {}
            if tool_result.get("algorithm") == "stack" and "feedback" not in tool_result and tool_result.get("steps"):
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
    def _has_started_task(state: RuntimeGraphState) -> bool:
        task_context = state.get("task_context") or {}
        return bool(task_context.get("run_id") and task_context.get("status") in {"active", "paused"})

    async def _resolve_capability(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        """在回合边界确定能力；只在切换时清空 capability_state。"""
        if not settings.TEACHING_RUNTIME_CAPABILITIES_ENABLED:
            teaching = TeachingState.model_validate(state["teaching"])
            if teaching.capability != "tutor" or teaching.capability_state:
                set_capability(teaching, "tutor")
                state["teaching"] = dump_state(teaching)
            state.update(capability="tutor", capability_source="disabled",
                         capability_needs_clarification=False)
            return state
        teaching = TeachingState.model_validate(state["teaching"])
        requested = str(state.get("capability") or teaching.capability or "tutor").strip().lower()
        source = str(state.get("capability_source") or "default")
        needs_clarification = False
        route_ms = None
        has_task = self._has_started_task(state)
        message = str(state.get("message") or "")
        if requested == "auto":
            current = teaching.capability if (
                state.get("resume") and teaching.capability not in ("", "auto")) else None
            if current is None:
                await self._event(turn, "route_started")
            route_started = time.monotonic()
            route = await route_capability(
                student_id=int(state["student_id"]), course_id=int(state["course_id"]),
                message=message, current=current,
                has_task=has_task,
                port=self.capability_router,
                history=await self._route_history(turn),
                current_example=teaching.example_arguments or None,
            )
            if current is None:
                route_ms = max(0, int((time.monotonic() - route_started) * 1000))
                await self._event(turn, "route_finished", {"duration_ms": route_ms})
                budget = dict(state.get("budget") or {})
                budget["route_calls"] = 1
                state["budget"] = budget
                self._record_tokens(state, {"prompt_tokens": route.prompt_tokens,
                                            "completion_tokens": route.completion_tokens})
                teaching = TeachingState.model_validate(state["teaching"])
            task_blocked = route.capability == "task" and not has_task
            capability = route.capability if route.safe else "tutor"
            # tutor 是安全默认：低置信度/需澄清时不要再弹“选模式”，
            # 让协调者基于上一轮上下文给出具体回答或一个具体追问。
            needs_clarification = (not route.safe) and route.capability != "tutor"
            if route.needs_clarification and route.clarification and not task_blocked:
                needs_clarification = True
                state["clarification"] = route.clarification
            source = route.source
            reason = route.reason
            if not state.get("resume") and not task_blocked:
                actions = self._ordered_actions(message, route.actions if route.safe else (), capability)
                if actions:
                    action, *pending = actions
                    capability = action["capability"]
                    wide = bool(_PLAN_WIDE_HINT.search(message) or (len(actions) == 1 and route.hints_only))
                    state.update(current_action=action, pending_actions=pending, message=action["instruction"],
                                 plan_hints_only=wide, hints_only=wide or bool(action.get("hints_only")))
                elif route.hints_only:
                    state["hints_only"] = True
        else:
            try:
                capability = get_capability(requested).id
            except Exception:
                capability = "tutor"
                source = "fallback"
            reason = "显式能力" if source == "explicit" else "默认能力"
            task_blocked = capability == "task" and not has_task
        if task_blocked:
            practice = turn.conversation_id.startswith("chat-") and _NEXT_PRACTICE.fullmatch(message.strip())
            capability = "practice" if practice else "tutor"
            source, reason = "context", "当前会话没有已开始的正式任务"
            needs_clarification = False
        changed = teaching.capability != capability
        if changed:
            set_capability(teaching, capability)
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state, event={
                "kind": "capability_selected", "capability": capability,
                "source": source, "reason": reason[:300],
            })
            await self._event(turn, "capability_selected", {
                "capability": capability, "source": source,
                "reason": reason[:300], "needs_clarification": needs_clarification, "duration_ms": route_ms,
            })
        state.update(capability=capability, capability_source=source,
                     capability_needs_clarification=needs_clarification)
        return state

    def _ordered_actions(self, message: str, routed: tuple[dict[str, Any], ...], capability: str) -> list[dict]:
        actions = [dict(item) for item in routed]
        deferred = _AFTER_ANSWER.search(message)
        # 明确的末尾“答完再讲”由程序绑定到前面的带练，兼容旧模型只返回练习的结果。
        if deferred and not message[deferred.end():].strip(" 。！？!?."):
            message = message[:deferred.start()].rstrip("，,；;。 ")
        else:
            deferred = None
        clauses = _ACTION_BOUNDARY.split(message)
        if (deferred and actions and actions[-1]["capability"] == "tutor"
                and any(action["capability"] == "practice" for action in actions[:-1])):
            actions.pop()
        if len(clauses) > len(actions) and 1 < len(clauses) <= 6:
            explicit = []
            for clause in clauses:
                method = _topic_from_message(clause)["algorithm"]
                if method and _DRAW_ACTION.search(clause):
                    explicit.append({"capability": "demo", "method": method})
                elif _GENERIC_PRACTICE.search(clause) or _PRACTICE_REQUEST.search(clause):
                    explicit.append({"capability": "practice"})
                else:
                    break
            if len(explicit) == len(clauses):
                actions = explicit
        if deferred and not actions and capability == "practice":
            actions = [{"capability": "practice", "instruction": message}]
        if actions and len(actions) == len(clauses):
            for action, clause in zip(actions, clauses):
                reuse = bool(_REUSE_GRAPH.search(clause))
                if (not action.get("instruction") or reuse or _HINT_ONLY.search(clause)
                        or self._problem_data_supplied(clause, topic_algorithm=_topic_from_message(clause)["algorithm"])
                        or self._explicit_arguments(clause) or _drawing_from_wait_prompt(clause)
                        or (_topic_from_message(clause)["algorithm"] == "critical_path"
                            and unweighted_critical_activities(clause)[0])):
                    action["instruction"] = clause
                    action["reuse_example"] = reuse
                if _HINT_ONLY.search(clause):
                    action["hints_only"] = True
        if deferred and actions and actions[-1]["capability"] == "practice":
            actions.append({"capability": "tutor", "instruction": deferred[1], "after_answer": True})
        for index, action in enumerate(actions, 1):
            action["step_id"] = index
        return actions

    def _capability_choice(self, state: RuntimeGraphState, capability: str,
                           prompt: str | None = None) -> TeachingDecision:
        topic = self._active_topic(state, str(state.get("message") or ""))
        options = self._CAPABILITY_CHOICES.get(capability, self._CAPABILITY_CHOICES["tutor"])
        text = prompt or (
            "你希望我怎么继续？" if capability == "tutor"
            else "你希望我用哪种方式带你学这部分？"
        )
        return TeachingDecision(
            kind="wait", strategy="clarify", rationale="能力已确定，但缺少题目输入方式。",
            expected_observation="学生选择一个明确的输入/教学方式。",
            wait=WaitDirective(
                kind="clarification", prompt=text, expected_fields=["choice"],
                options=[dict(item) for item in options],
                allow_free_text=True, free_text_label="以上都不合适，自己说",
                binding={"capability": capability, "topic": topic,
                         "source_message": str(state.get("message") or "")[:400]},
            ),
        )

    async def _resume_capability(self, turn, state: RuntimeGraphState,
                                 resume: dict[str, Any]) -> RuntimeGraphState:
        answer = str(resume.get("answer") or "").strip()
        selected = str(resume.get("selected_option") or "").strip()
        wait_payload = dict(resume.get("wait_payload") or {})
        teaching = TeachingState.model_validate(state["teaching"])
        if _HINT_REQUEST.search(answer) or _HINT_ONLY.search(answer):
            # 求助不算新的真实尝试：不升级，只记录学生没有独立作答。
            await self._record_scaffold(
                turn, state, outcome="hint_requested",
                evidence_ref=f"turn:{turn.id}",
            )
            teaching = TeachingState.model_validate(state["teaching"])
        source_message = str(wait_payload.get("source_message") or teaching.goal.text
                             or wait_payload.get("prompt") or "")
        if answer and wait_payload.get("input_mode") == "problem_data":
            capability = _legacy_wait_capability(wait_payload)
            state = await self._switch_capability(turn, state, capability)
            if re.fullmatch(r"(?:请)?(?:用|换)(?:一?个)?(?:示例|例子)|随机|你定", answer):
                topic = self._active_topic(state, source_message)
                label = self._topic_label(topic, "")
                message = f"随机出一道{label}练习" if capability == "practice" else f"用示例演示{label}"
            else:
                message = replace_array_in_problem(source_message, answer)
            return await self._dispatch_capability(turn, {**state, "message": message, "resume": None}, message)
        # 新等待卡的选项优先；自由输入入口用保留 ID。
        if selected == FREE_TEXT_OPTION or (selected and selected not in {
            "random_example", "change_example", "canvas", "paste", "demo", "practice",
            "tutor", "diagnose", "plan", "review", "task",
        }):
            state = {**state, "message": answer or source_message, "resume": None}
            return await self._dispatch_capability(turn, state, answer or source_message)
        if topic := wait_payload.get("topic"):
            # 按钮只决定动作，其主题仍属于创建等待卡时的回合。
            teaching.topic = dict(topic)
            state["teaching"] = dump_state(teaching)
        if selected in {"random_example", "change_example", "practice"}:
            state = await self._switch_capability(turn, state, "practice")
            return await self._practice_turn(turn, state, source_message, force_random=True)
        if selected in {"demo"}:
            state = await self._switch_capability(turn, state, "demo")
            return await self._demo_turn(turn, state, source_message)
        if selected in {"canvas", "paste"}:
            state = {**state, "resume": None}
            prompt = (
                "请打开输入框下方的「添加图或表」，在画布上编辑题目数据，提交后我会先校验再继续。"
                if selected == "canvas" else
                "请粘贴原题或边表；我会先显示解析结果让你确认，不直接执行。"
            )
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="等待学生用结构化方式提供题目数据。",
                expected_observation="学生提交画布数据或粘贴题目。",
                wait=WaitDirective(
                    kind="clarification", prompt=prompt, expected_fields=["visual_spec", "text"],
                    binding={"capability": "practice", "input_mode": selected,
                             "source_message": source_message[:400]},
                ),
            ))
        if selected in {"tutor", "diagnose", "plan", "review", "task"}:
            state = await self._switch_capability(turn, state, selected)
            return await self._dispatch_capability(turn, state, source_message or answer)
        if answer and wait_payload.get("process_demo"):
            state = await self._switch_capability(turn, state, "demo")
            message = f"{source_message}\n补充的演示条件：{answer}"
            return await self._demo_turn(turn, {**state, "message": message, "resume": None}, message)
        if answer and not selected and wait_payload.get("expected_fields") == ["topic"]:
            if self._reviewed_section(answer) or _topic_from_message(answer).get("algorithm"):
                capability = _legacy_wait_capability(wait_payload)
                state = await self._switch_capability(turn, state, capability)
                return await self._dispatch_capability(turn, state, answer)
        # 旧等待兼容：没有选项时按等待问题里已给出的主题/数据继续；
        # 这不是新的意图正则，而是历史回合的迁移路径。
        if answer and self._ACCEPT_DEFAULT.search(answer):
            legacy = _legacy_wait_capability(wait_payload)
            drawing = _drawing_from_wait_prompt(
                f"{wait_payload.get('prompt') or ''} {source_message}")
            if legacy == "practice":
                if drawing:
                    prompt = str(wait_payload.get("prompt") or "")
                    if drawing.get("algorithm") == "bfs" and re.search(r"出队|队列变化|下一个", prompt):
                        drawing = {**drawing, "challenge": "next_vertex"}
                    return await self._practice_from_arguments(turn, state, drawing)
                state = await self._switch_capability(turn, state, "practice")
                return await self._practice_turn(turn, state, source_message, force_random=True)
            if legacy == "demo":
                if drawing:
                    return await self._demo_from_arguments(turn, state, drawing)
                state = await self._switch_capability(turn, state, "demo")
                return await self._demo_turn(turn, state, source_message)
        observation = {
            "kind": "learner_answer", "text": answer[:4000],
            "answer_kind": resume.get("answer_kind", "text"),
            "structured_answer": resume.get("structured_answer"),
            "selected_option": selected or None, "wait": wait_payload,
        }
        return await self._coordinator_decision(turn, {
            **state, "resume": None, "last_observation": observation,
            "steps": int(state.get("steps", 0)) + 1,
        })

    async def _switch_capability(self, turn, state: RuntimeGraphState,
                                 capability: str) -> RuntimeGraphState:
        if capability == "task" and not self._has_started_task(state):
            capability = "tutor"
        teaching = TeachingState.model_validate(state["teaching"])
        set_capability(teaching, capability)
        state["teaching"] = dump_state(teaching)
        await self._save_teaching(turn, state, event={
            "kind": "capability_switched", "capability": capability,
        })
        return {**state, "capability": capability, "resume": None,
                "capability_needs_clarification": False}

    async def _dispatch_capability(self, turn, state: RuntimeGraphState,
                                   message: str) -> RuntimeGraphState:
        capability = str(state.get("capability") or "tutor")
        if state.get("hints_only") and capability == "demo":
            state = await self._switch_capability(turn, state, "tutor")
            capability = "tutor"
        if capability == "practice":
            return await self._practice_turn(turn, state, message, force_random=True)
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
        explicit = None if state.get("hints_only") else await self._explicit_drawing_decision(turn, state, message)
        if explicit is not None:
            return explicit
        return await self._coordinator_decision(turn, {
            **state, "message": message, "steps": int(state.get("steps", 0)) + 1,
        })

    async def _practice_turn(self, turn, state: RuntimeGraphState, message: str, *,
                             force_random: bool = False) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        if re.search(r"随机(?:来|出|给|选)?一|随便(?:来|出|给)?一|题目你定", message):
            force_random = True
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "当前有一题正在独立验证。可以先完成那一题，再回来带练。",
                "teaching_response", {},
            )
        topic = (await self._remember_topic(turn, state, message) if turn.conversation_id.startswith("chat-")
                 else self._active_topic(state, message))
        algorithm = topic.get("algorithm", "")
        supplied = self._problem_data_supplied(message, topic_algorithm=algorithm)
        reuse = not supplied or self._explicit_reuse(state, message)
        try:
            visual = self._visual_spec_arguments(state) or (self._reused_example(state) if reuse else None)
            if visual is None and supplied and algorithm == "binary_search":
                visual = binary_search_arguments(message)
        except ValueError as exc:
            if supplied:
                return await self._problem_data_wait(turn, state, message, str(exc))
            return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
        if visual is not None:
            if visual.get("algorithm") == "bfs" and re.search(r"下一步|单步|考我一步", message):
                visual = {**visual, "challenge": "next_vertex"}
            return await self._practice_from_arguments(turn, state, visual)
        selected_id = str(state.get("example_id") or "").strip()
        if selected_id and not supplied:
            spec = get_example(selected_id)
            if spec is not None and spec.supports_practice:
                return await self._practice_from_example(turn, state, spec)
        drawing = self._explicit_arguments(message, algorithm=algorithm)
        if not supplied and not drawing:
            drawing = _drawing_from_wait_prompt(message)
        if drawing:
            return await self._practice_from_arguments(turn, state, drawing)
        if supplied:
            return await self._problem_data_wait(turn, state, message)
        if topic.get("algorithm") == "quick_partition" and await self._checkpoint_pilot_allowed(turn, state):
            return await self._checkpoint_pilot_entry(turn, state, f"快排带练 {message}")
        if turn.conversation_id.startswith("chat-"):
            section_code, method = topic.get("section_code"), topic.get("method")
            if section_code and not method:
                return await self._reviewed_practice(turn, state, section_code)
            if method:
                spec = select_example(
                    section_code=section_code or None, method=method or None,
                    capability="practice",
                    exclude=[str(teaching.capability_state.get("last_example_id") or "")],
                )
                if spec is not None:
                    return await self._practice_from_example(turn, state, spec)
                if section_code:
                    return await self._reviewed_practice(turn, state, section_code, method=method or "")
                return await self._practice_source_fallback(turn, state, topic)
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify",
                wait=WaitDirective(
                    kind="clarification", prompt="想练哪个知识点？如果手头有题，可以直接把题面发给我。",
                    expected_fields=["topic"], allow_free_text=True,
                    binding={"capability": "practice"},
                ),
            ))
        if (not force_random and state.get("capability_source") in {"llm", "auto", "fallback"}
                and _GENERIC_PRACTICE.search(message)):
            # LLM 路由判为练习，但学生没给题目 → 先让他选输入方式，不直接倒题/给答案。
            return await self._apply_decision(
                turn, state, self._capability_choice(state, "practice"))
        if not force_random:
            spec = select_example(
                section_code=topic.get("section_code") or None,
                method=topic.get("method") or None,
                algorithm=topic.get("algorithm") or None,
                capability="practice",
                exclude=[str(teaching.capability_state.get("last_example_id") or "")],
            )
            if spec is not None:
                return await self._practice_from_example(turn, state, spec)
            if not topic.get("section_code") and not topic.get("method"):
                return await self._apply_decision(
                    turn, state, self._capability_choice(state, "practice"))
        spec = select_example(
            algorithm=topic.get("algorithm") or None,
            capability="practice",
            exclude=[str(teaching.capability_state.get("last_example_id") or "")],
        )
        if spec is not None:
            return await self._practice_from_example(turn, state, spec)
        return await self._apply_decision(turn, state, TeachingDecision(
            kind="wait", strategy="clarify", rationale="当前知识点没有可用练习示例。",
            expected_observation="学生选择换个知识点或先看演示。",
            wait=WaitDirective(
                kind="clarification", prompt="这个知识点暂时没有可判分的预置练习题。要换成演示，还是换一个知识点？",
                expected_fields=["choice"],
                options=[
                    {"id": "demo", "label": "先完整演示（推荐）", "recommended": True,
                     "description": "展示确定性步骤，不判分"},
                    {"id": "paste", "label": "粘贴一道题", "description": "用你手上的题目继续"},
                ],
                allow_free_text=True,
                binding={"capability": "practice", "topic": topic},
            ),
        ))

    async def _practice_from_example(self, turn, state: RuntimeGraphState,
                                     spec: ExampleSpec) -> RuntimeGraphState:
        arguments = practice_arguments(spec)
        return await self._practice_from_arguments(
            turn, state, arguments, example_id=spec.id, title=spec.title)

    async def _remember_topic(self, turn, state: RuntimeGraphState, message: str) -> dict[str, str]:
        topic = self._active_topic(state, message)
        teaching = TeachingState.model_validate(state["teaching"])
        if any(topic.values()) and topic != teaching.topic:
            teaching.topic = topic
            state["teaching"] = dump_state(teaching)
            await self._save_teaching(turn, state)
        return topic

    def _active_topic(self, state: RuntimeGraphState, message: str) -> dict[str, str]:
        teaching = TeachingState.model_validate(state["teaching"])
        topic = _topic_from_message(message)
        if topic["section_code"] and topic["section_code"] not in by_section():
            topic["section_code"] = ""
        if not topic["method"]:
            topic["section_code"] = topic["section_code"] or self._reviewed_section(message) or ""
            method = method_id((state.get("current_action") or {}).get("method"))
            if method and (not topic["section_code"] or METHOD_SECTION.get(method) == topic["section_code"]):
                topic.update(method=method, algorithm=algorithm_id(method))
        if not any(topic.values()):
            topic = dict(teaching.topic) or _topic_from_message(teaching.goal.text)
        if not topic.get("method") and (task_method := (state.get("task_context") or {}).get("method")):
            if task_method in METHOD_SECTION and topic.get("section_code") in {"", METHOD_SECTION[task_method]}:
                topic.update(method=task_method, algorithm=task_method)
        if not topic.get("section_code"):
            topic["section_code"] = METHOD_SECTION.get(topic.get("method", ""), "")
        return topic

    @staticmethod
    def _topic_label(topic: dict[str, str], default: str = "当前知识点") -> str:
        method = topic.get("method", "")
        section = topic.get("section_code", "")
        name = next((value for value in CAPABILITY_BY_SECTION if value.startswith(f"{section} ")), "")
        return (METHOD_NAMES.get(method) or {"binary_search": "折半查找", "shortest_path": "最短路径",
                                             "kmp": "KMP", "kruskal": "Kruskal", "trie": "字典树",
                                             "bipartite": "二分图"}.get(method)
                or name or method or default)

    @staticmethod
    def _reviewed_section(message: str) -> str | None:
        number = re.search(r"(?<![\d.])([1-8]\.\d{1,2})(?![\d.])", message)
        sections = by_section()
        if number and number[1] in sections:
            return number[1]
        if re.search(r"b\s*[+＋]\s*树", message, re.I):
            return "7.3"
        names = [
            (name, code) for section in CAPABILITY_BY_SECTION
            if " " in section
            for code, name in [section.split(" ", 1)]
            if code in sections and len(name) >= 2 and name in message
        ]
        return max(names, key=lambda entry: len(entry[0]))[1] if names else None

    async def _reviewed_practice(self, turn, state: RuntimeGraphState, section_code: str,
                                 *, method: str = "") -> RuntimeGraphState:
        from app.services.learning_general_resources import exposed_rule_variants

        rows = by_section().get(section_code, ())
        seen = await exposed_rule_variants(self.db, turn.stu_id, state["course_id"])
        question = next((row for row in rows if (not method or row.method == method)
                         and f"rule:{row.structure_signature}" not in seen), None)
        if question is None and method:
            question = next((row for row in practice_variants(section_code, method)
                             if f"rule:{row.structure_signature}" not in seen), None)
        if question is None:
            return await self._practice_source_fallback(
                turn, state, {"section_code": section_code, "method": method},
            )
        exposure = await record_preview_exposure(
            self.db, student=turn.stu_id, course_id=state["course_id"],
            source_kind="runtime_preview", source_id=question.question_id,
            variant_signature=f"rule:{question.structure_signature}",
        )
        if exposure is None:
            return self._finish_with_artifact(
                state, "这道题暂时无法记录曝光。可以稍后重试，或继续看讲解。",
                "teaching_response", {},
            )
        return await self._reviewed_wait(turn, state, question)

    async def _practice_source_fallback(self, turn, state: RuntimeGraphState,
                                        topic: dict[str, str]) -> RuntimeGraphState:
        label = self._topic_label(topic)
        section = topic.get("section_code") or None
        query = label if public_query(label, None) else ""
        if not query and topic.get("method"):
            return self._finish_with_artifact(
                state, f"暂时没有可用的{label}练习。你可以把题面发给我，或换一个知识点。",
                "teaching_response", {},
            )
        arguments = {"query": query or label, "kind": "exercise", "online": "expand"}
        # 已知具体方法时，避免用小节的通用外部目录冒充同主题练习。
        if section and not topic.get("method"):
            arguments["section_code"] = section
        result = await self._decision_state(turn, state, self._tool_decision("find_reference", arguments, state))
        result["decision"]["practice_lookup"] = label
        return result

    async def _reviewed_wait(self, turn, state: RuntimeGraphState, question, *, hint_rung: int = 0) -> RuntimeGraphState:
        options = [{"id": key, "label": key, "description": text[:200]}
                   for key, text in question.options.items()]
        return await self._wait_state(turn, state, {
            "wait_kind": WaitKind.LEARNER_ANSWER.value,
            "prompt": question.description,
            "binding": {"section_code": question.section_code, "question_id": question.question_id},
            "wait_payload": {"reviewed_id": question.question_id, "section_code": question.section_code,
                             "reviewed_method": question.method, "practice_hint_rung": hint_rung},
            "options": options[:4], "allow_free_text": True, "free_text_label": "输入作答或请求提示",
        })

    async def _replace_chat_practice(self, turn, state, question: dict[str, Any], *,
                                     grade=None, recent=()) -> RuntimeGraphState | None:
        external = question.get("checkpoint_pilot") or {}
        if grade and await self._checkpoint_pilot_allowed(turn, state):
            if target := self._next_practice_target(question, grade, recent):
                return await self._adaptive_chat_practice(turn, state, target)
        if external.get("standalone") and await self._checkpoint_pilot_allowed(turn, state):
            record = pilot.PilotWait.model_validate(external)
            return await self._start_external_practice(turn, state, record.question.topic, previous=record.focus)
        reviewed = bool(question.get("reviewed_id") and question.get("section_code"))
        algorithm = (question.get("arguments") or {}).get("algorithm")
        simulated = bool(question.get("tool") == "simulate_example"
                         and question.get("missing") == ["prediction"] and algorithm)
        if not (reviewed or simulated):
            return None
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "先完成当前的独立验证题，再回到带练。", "teaching_response", {},
            )
        state = await self._switch_capability(turn, state, "practice")
        if reviewed:
            return await self._reviewed_practice(
                turn, state, question["section_code"], method=question.get("reviewed_method") or "",
            )
        old_example = question.get("example_id")
        candidate = select_example(
            algorithm=algorithm, capability="practice", exclude=[old_example] if old_example else (),
        )
        if candidate is not None and candidate.id != old_example:
            return await self._practice_from_example(turn, state, candidate)
        if section := METHOD_SECTION.get(algorithm):
            return await self._reviewed_practice(turn, state, section, method=algorithm)
        return await self._practice_source_fallback(turn, state, {"method": algorithm})

    @staticmethod
    def _reviewed_question(payload):
        section = str(payload.get("section_code") or "")
        rows = by_section().get(section, ())
        question = next((row for row in rows if row.question_id == payload["reviewed_id"]), None)
        if question is None and (method := payload.get("reviewed_method")):
            question = next((row for row in practice_variants(section, str(method))
                             if row.question_id == payload["reviewed_id"]), None)
        return question

    def _next_practice_target(self, payload, grade, recent):
        method = form = case = shape = ""
        external = payload.get("checkpoint_pilot") or {}
        if external:
            question = pilot.PilotWait.model_validate(external).question
            method, form, shape = question.topic, question.field, question.shape
            if isinstance(question, course_checkpoints.RuleQuestion):
                case = question.practice_case
                if case and method == "circular_queue" and form == "queue_trace" and not grade["correct"]:
                    label = (grade.get("difference") or {}).get("label", "")
                    first_step = question.answer_fields[0].rsplit(" ", 1)[0]
                    if not label.startswith(f"{first_step} "):
                        case = ""
            elif isinstance(question.problem, pilot.Partition):
                case = partition_case(question.problem.values, question.problem.pivot_index)
                form = "high_stop" if form == "high_value" else form
        elif payload.get("reviewed_id") and (question := self._reviewed_question(payload)):
            facts = question.source.get("instance") or {}
            algorithm = question.method or facts.get("method", "")
            method = course_checkpoints.exercise_topic(
                {"section_code": question.section_code, "method": algorithm}, "",
            )
            if method == "quick_partition":
                form, case = "partition", partition_case(facts["values"])
                shape = pilot.source_shape(facts, method)
            elif method == "bfs":
                form, shape = "visit_order", pilot.source_shape(facts, method)
            else:
                topic = course_checkpoints.course_registry()[0].get(method)
                capability = topic.capability if topic else "queue.circular_counter"
                form = form_key(question, evidence_family(capability, algorithm)) or ""
        elif payload.get("tool") == "simulate_example" and payload.get("missing") == ["prediction"]:
            args = payload.get("arguments") or {}
            method = args.get("algorithm", "")
            if method == "quick_partition" and args.get("partition_scheme", "pit") == "pit" and len(args.get("values") or []) > 1:
                index = args.get("pivot_index", 0)
                form, case = "partition", partition_case(args["values"], index)
                shape = pilot.partition_shape(args["values"], index)
            elif method == "bfs":
                form = args.get("challenge") or "visit_order"
                edges, start = args.get("edges") or [], args.get("start")
                if edges and start and len({start, *(vertex for edge in edges for vertex in edge)}) <= 7:
                    shape = bfs_shape(edges, start)
            elif method == "circular_queue":
                form = "queue_result"
            else:
                return None
        if not (method and form):
            return None
        if method == "section:8.3" and form == "method:quick_partition":
            method = "quick_partition"
        successful = {item["form"] for item in recent if item.get("method") == method and item.get("form")
                      and item.get("correct") and not item.get("assisted")}
        check = grade.get("diagnostic") or {}
        known_cause = check.get("matches") and skills.resolve_skill(check["skill_id"])
        if known_cause and not grade["correct"]:
            return practice_selection.NextPractice(known_cause.topic, known_cause.form, known_cause.probe, previous_shape=shape)
        target = practice_selection.next_practice(method, form, case, grade, successful)
        return replace(target, previous_shape=shape)

    async def _adaptive_chat_practice(self, turn, state, target, *, sources=None):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._checkpoint_pilot_result(state, "请先完成当前的独立验证，再开始对话练习。", target.method)
        state = await self._switch_capability(turn, state, "practice")
        return await self._issue_checkpoint_pilot(
            turn, state, target.method, focus=target.focus, stage="practice",
            mode=settings.TEACHING_RUNTIME_CHECKPOINT_PILOT, seen=[], feedback=target.reason, case_id=turn.id,
            standalone=True, target=target, source_ids=sources,
        )

    async def _start_skill_practice(self, turn, state, key):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(
                state, "当前正式活动结束后可继续检查点练习。", "teaching_response", {},
            )
        skill = skills.resolve_skill(key) if isinstance(key, str) and len(key) <= 128 else None
        if not skill:
            return self._finish_with_artifact(state, "这个课程检查点无法识别。", "teaching_response", {})
        if not skill.form or skill.form.startswith("scenario_") or skill.form == "result":
            return await self._start_external_practice(turn, state, skill.topic)
        if skill.form == "bounds" and skill.topic == "quick_partition":
            skill = skills.resolve_skill("quick_partition.equal")
        target = practice_selection.NextPractice(skill.topic, skill.form, f"这题核对「{skill.label}」。")
        return await self._adaptive_chat_practice(turn, state, target)

    async def _versioned_example(self, turn, state, base_turn_id, *, field="parameters"):
        base = self._reused_example(state, allow_missing=True)
        if base_turn_id:
            prior = await self.db.scalar(select(LearningTurn).where(
                LearningTurn.id == base_turn_id, LearningTurn.stu_id == turn.stu_id,
                LearningTurn.conversation_id == turn.conversation_id, LearningTurn.status == "finished",
                LearningTurn.revision < turn.revision, LearningTurn.deleted_at.is_(None),
            )) if isinstance(base_turn_id, str) else None
            base = next((item["data"][field] for item in ((prior.result or {}).get("artifacts", []) if prior else [])
                         if item["type"] in ("simulate_example", "example_comparison", "licensed_example")
                         and (item.get("data") or {}).get(field)), None)
        return base

    async def _restore_example_baseline(self, turn, state, base_turn_id):
        if not base_turn_id or not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(state, "当前无法恢复该算例。", "teaching_response", {})
        base = await self._versioned_example(turn, state, base_turn_id, field="before_parameters")
        if not base:
            return self._finish_with_artifact(state, "找不到此对话中的基线版本。", "teaching_response", {})
        return await self._decision_state(turn, state, self._tool_decision("simulate_example", base, state))

    async def _start_scenario_practice(self, turn, state, base_turn_id, form):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._finish_with_artifact(state, "当前活动不开放算例练习。", "teaching_response", {})
        base = await self._versioned_example(turn, state, base_turn_id)
        try:
            if not base or not isinstance(form, str):
                raise ValueError("missing example")
            frozen = interactive.exercise(interactive.public_parameters(base), form)
        except ValueError:
            return self._finish_with_artifact(
                state, "这个算例缺少可核对的对应步骤。可以选择其他练法。", "teaching_response", {},
            )
        topic = course_checkpoints.exercise_topic({"method": base["algorithm"]}, "")
        await self._event(turn, "teaching_state_updated", {
            "kind": "scenario_exercise", "form": form,
            "trigger": "workbench_command" if base_turn_id else "message_intent",
        }, commit=False)
        return await self._scenario_wait(turn, state, frozen["prompt"], "scenario_practice",
                                         {**frozen, "topic": topic, "parameters": base, "base_turn_id": base_turn_id})

    async def _scenario_wait(self, turn, state, prompt, key, frozen):
        return await self._wait_state(turn, state, {
            "wait_kind": "learner_answer", "prompt": prompt,
            "binding": {"capability": "practice"}, "options": frozen.get("choices"),
            "allow_free_text": True, "free_text_label": "提交判断",
            "wait_payload": {key: frozen, "capability": "practice"},
        })

    async def _resume_scenario_practice(self, turn, state, practice, answer, selected):
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(state, "请先完成当前的独立验证。", "teaching_response", {})
        if re.fullmatch(r"退出|跳过|结束练习", answer.strip()):
            return self._finish_with_artifact(state, "已结束这次算例练习。", "teaching_response", {})
        if _HINT_REQUEST.search(answer):
            return await self._scenario_wait(
                turn, state, practice["prompt"] + "\n先从初态逐步写下每次操作的变化。", "scenario_practice", practice,
            )
        if selected:
            answer = next((item["label"] for item in practice.get("choices", ()) if item["id"] == selected), "")
        tokens = interactive.answer_tokens(answer)
        if not tokens or len(tokens) > 24:
            return await self._scenario_wait(turn, state, practice["prompt"], "scenario_practice", practice)
        expected = practice["expected"]
        correct = tokens == [value.casefold() for value in expected]
        position = next((i for i, (chosen, actual) in enumerate(zip(tokens, expected), 1)
                         if chosen != actual.casefold()), min(len(tokens), len(expected)) + 1)
        difference = f"{practice['field']}第 {position} 项" if not correct else ""
        note = "已核验，回答正确。" if correct else f"先核对{difference}。本题复算得到 {' '.join(expected)}。"
        data = {"correct": correct, "assisted": True, "recorded_grade": False, "form": practice["form"]}
        skill = (skills.resolve_skill(practice["skill_id"]) if practice.get("skill_id")
                 else skills.skill_for(practice.get("topic") or "", "scenario_" + practice["form"]))
        if skill:
            matched = tokens == [item.casefold() for item in practice.get("alternative", ())]
            data["diagnostic"] = skills.observation(
                skill, correct=correct, assisted=True, rule_version="scenario.v1",
                shape=interactive.example_shape(practice["parameters"]), difference=difference, matched=matched,
            )
            if matched and not correct:
                note += f"{skill.claim}。{skill.probe}"
        return self._finish_with_artifact(state, note, "practice_feedback", data)

    async def _start_example_comparison(self, turn, state, changes, base_turn_id=None):
        if (not turn.conversation_id.startswith("chat-") or (state.get("task_context") or {}).get("run_id")
                or await self._independent_check(turn.stu_id, state["course_id"], state=state)):
            return self._finish_with_artifact(state, "当前可在普通对话里对照这个算例。", "teaching_response", {})
        base = await self._versioned_example(turn, state, base_turn_id)
        if base and state.get("visual_spec"):
            try:
                edited = self._visual_spec_arguments(state)
                changes = interactive.visual_changes(base, edited or {})
            except ValueError:
                changes = None
        if not base or not isinstance(changes, dict):
            return self._finish_with_artifact(state, "先打开一个同会话的算例，再选择要改的条件。", "teaching_response", {})
        try:
            compared = interactive.comparison(interactive.public_parameters(base), changes)
        except ValueError:
            return self._finish_with_artifact(
                state, "改动后的算例条件不完整或超出演算范围，请检查输入。", "teaching_response", {},
            )
        names = {"capacity": "容量", "start": "起点", "neighbor_order": "邻接顺序", "edges": "边",
                 "values": "数组", "operations": "操作序列", "pivot_index": "枢轴下标"}
        description = "；".join(f"{names.get(key, key)}从 {value['before']} 改为 {value['after']}"
                                for key, value in compared["changes"].items())
        prompt = f"{description}。预测从第几步开始出现状态差异？输入步号。如果整段状态相同，填 0。"
        await self._event(turn, "teaching_state_updated", {
            "kind": "scenario_revision", "fields": list(compared["changes"]),
            "trigger": "canvas" if state.get("visual_spec") else "workbench_command" if base_turn_id else "message_intent",
        }, commit=False)
        return await self._scenario_wait(turn, state, prompt, "example_comparison",
                                         {**compared, "base_turn_id": base_turn_id, "prompt": prompt})

    async def _resume_example_comparison(self, turn, state, revision, answer):
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(state, "请先完成当前的独立验证。", "teaching_response", {})
        matched = re.fullmatch(r"(?:第\s*)?(\d{1,3})(?:\s*步)?[。 ]*", unicodedata.normalize("NFKC", answer).strip())
        if answer.strip() in ("退出", "跳过", "结束练习"):
            return self._finish_with_artifact(state, "已退出算例对照。", "teaching_response", {})
        if not matched:
            return await self._scenario_wait(turn, state, revision["prompt"], "example_comparison", revision)
        teaching = TeachingState.model_validate(state["teaching"])
        teaching.example_arguments = revision["parameters"]
        state["teaching"] = dump_state(teaching)
        first = revision["first"]
        prediction = int(matched[1])
        note = f"第一次状态差异出现在第 {first} 步。" if first else "这两组条件在本次演算中得到相同的步骤状态。"
        return self._finish_with_artifact(
            state, ("预测正确。" if prediction == first else "请对照两份轨迹。") + note,
            "example_comparison", {**revision, "prediction": prediction},
        )

    async def _resume_reviewed_question(self, turn, state: RuntimeGraphState, resume, payload) -> RuntimeGraphState:
        if await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "先完成当前的独立验证题，再回到带练。", "teaching_response", {},
            )
        question = self._reviewed_question(payload)
        if question is None:
            return self._finish_with_artifact(
                state, "原题版本已更新，请重新出题。", "teaching_response", {},
            )
        answer = str(resume.get("answer") or "").strip()
        hint_rung = int(payload.get("practice_hint_rung") or 0)
        assisted = hint_rung > 0
        if _HINT_REQUEST.search(answer) or _HINT_ONLY.search(answer):
            await self._record_scaffold(turn, state, outcome="hint_requested", observed_rung=1,
                                        evidence_ref=f"question:{question.question_id}")
            return await self._reviewed_wait(turn, {
                **state, "partial_replies": [question.hint or "先指出题目给了哪些条件，再做第一步。"],
            }, question, hint_rung=1)
        if _NEXT_PRACTICE.fullmatch(answer):
            return await self._reviewed_practice(turn, state, question.section_code, method=question.method)
        if question.question_type == "single_choice":
            selected = str(resume.get("selected_option") or "").upper()
            typed = re.fullmatch(r"(?:我选|选|答案是)?\s*([ABCD])[。.!！ ]*", answer.upper())
            answer = selected if selected in question.options else typed[1] if typed else ""
            if answer not in question.options:
                return await self._reviewed_wait(turn, {
                    **state, "partial_replies": ["可以选一个选项，或者告诉我你想核对哪一步。"],
                }, question, hint_rung=hint_rung)
        grade = grade_question(question, answer)
        if grade["status"] != "graded":
            return self._finish_with_artifact(
                state, "这道题需要人工复核，当前无法给出确定的评分。",
                "practice_feedback", {"question_id": question.question_id, "requires_manual_review": True},
            )
        await self._record_scaffold(
            turn, state,
            outcome=("assisted" if assisted else "independent") + ("_correct" if grade["correct"] else "_incorrect"),
            evidence_ref=f"question:{question.question_id}", observed_rung=hint_rung,
        )
        reply = "回答正确。" if grade["correct"] else f"这次的答案是 {grade['expected']}。"
        if grade["correct"] and assisted:
            reply += " 这次用过提示，可以换一道同类题自己试一遍。"
        diagnostic = skills.resource_skill({"source": question.source}, f"section.{question.section_code}", question.method)
        return self._finish_with_artifact(
            state, f"{reply}\n\n{grade['explanation']}" if grade["explanation"] else reply,
            "practice_feedback", {"question_id": question.question_id, "section_code": question.section_code,
                                  "correct": grade["correct"], "assisted": assisted, "recorded_grade": False,
                                  **({"diagnostic": skills.observation(
                                      diagnostic, correct=grade["correct"], assisted=assisted,
                                      rule_version=str(question.source.get("rule_version", question.rule_id)),
                                      shape=f"rule:{question.structure_signature}",
                                  )} if diagnostic else {})},
        )

    async def _keep_plan_wait(self, turn, state, payload, feedback):
        return await self._wait_state(turn, {**state, "partial_replies": [feedback]}, {
            "wait_kind": (turn.input or {}).get("wait_kind"), "prompt": payload.get("prompt"),
            "binding": payload.get("binding"), "wait_payload": payload,
            "options": payload.get("options"), "allow_free_text": payload.get("allow_free_text", True),
            "free_text_label": payload.get("free_text_label"),
        })


    async def _checkpoint_pilot_allowed(self, turn, state: RuntimeGraphState) -> bool:
        return (
            settings.TEACHING_RUNTIME_CHECKPOINT_PILOT != "off"
            and turn.conversation_id.startswith("chat-")
            and not (state.get("task_context") or {}).get("run_id")
            and not state.get("current_action")
            and not state.get("pending_actions")
            and not (turn.input or {}).get("material")
            and not await self._independent_check(turn.stu_id, state["course_id"], state=state)
        )

    def _checkpoint_pilot_result(self, state, message, method, **details):
        return self._finish_with_artifact(
            {**state, "capability": "practice"}, message, "practice_feedback",
            {"checkpoint_pilot": method, "recorded_grade": False, **details},
        )

    @staticmethod
    def _pilot_input_error(exc: ValueError) -> str:
        if hasattr(exc, "errors"):
            return str(exc.errors(include_url=False)[0]["msg"]).removeprefix("Value error, ")
        return str(exc)

    async def _checkpoint_pilot_entry(self, turn, state, message, *, clarification_retry=False):
        entry = pilot.ENTRY.match(message)
        topic = entry["topic"] if entry else "快排"
        method: pilot.Method = "quick_partition" if topic in ("快排", "快速排序") else "bfs"
        if entry and entry["kind"] == "隔日复验":
            return await self._checkpoint_pilot_recall(turn, state, method)
        try:
            problem = pilot.parse_prompt(method, message)
        except ValueError as exc:
            reason = self._pilot_input_error(exc)
            if clarification_retry:
                return self._checkpoint_pilot_result(state, reason, method)
            return await self._wait_state(turn, {**state, "capability": "practice"}, {
                "wait_kind": "clarification", "prompt": reason[:350],
                "binding": {"capability": "practice"},
                "wait_payload": {"checkpoint_pilot_input": method},
            })
        if clarification_retry and problem is None:
            return self._checkpoint_pilot_result(state, "题面仍不完整，本轮未判对错。", method)
        if method == "bfs" and problem is None and graph_data_supplied(unicodedata.normalize("NFKC", message)):
            state = await self._switch_capability(turn, state, "practice")
            if arguments := self._explicit_arguments(message, algorithm="bfs"):
                return await self._practice_from_arguments(turn, state, arguments)
            return await self._problem_data_wait(turn, state, message)
        return await self._start_checkpoint_pilot(turn, state, method, problem, message)

    async def _checkpoint_pilot_history(self, turn, state, method, *, same_chat=False):
        query = select(LearningTurn).where(
            LearningTurn.stu_id == turn.stu_id,
            LearningTurn.input["course_id"].as_integer() == state["course_id"],
            LearningTurn.id != turn.id, LearningTurn.deleted_at.is_(None),
            LearningTurn.status == "finished",
            LearningTurn.wait_payload["checkpoint_completion"]["method"].as_string() == method,
        )
        if same_chat:
            query = query.where(LearningTurn.conversation_id == turn.conversation_id)
        else:
            query = query.where(LearningTurn.created_at >= utcnow() - timedelta(days=30))
        return await self.db.scalar(query.order_by(LearningTurn.created_at.desc(), LearningTurn.id.desc()).limit(1))

    async def _checkpoint_course_entry(self, turn, state, entry):
        action, topics, related = entry
        if len(topics) != 1 or related:
            prompt = ("这个细知识点暂无单独核验规则。可以选一个相关小节做通用带练。"
                      if related else "这个名称对应多个规则，请选一个。")
            return await self._wait_state(turn, {**state, "capability": "practice"}, {
                "wait_kind": "clarification", "prompt": prompt,
                "binding": {"capability": "practice"},
                "options": [{"id": topic, "label": pilot.topic_label(topic)} for topic in topics[:4]],
                "allow_free_text": False,
                "wait_payload": {"checkpoint_course_topics": topics[:4], "checkpoint_course_action": action},
            })
        method = topics[0]
        if action == "外部带练":
            return await self._request_external_practice(turn, state, method, "外部出题")
        if action == "隔日复验":
            return await self._checkpoint_pilot_recall(turn, state, method)
        return await self._start_checkpoint_pilot(turn, state, method, None, "")

    async def _request_external_practice(self, turn, state, method, message, *, previous=""):
        await self._remember_topic(turn, state, message)
        focus = course_checkpoints.exercise_focus(method, message)
        if _EXERCISE_ONLINE.search(message):
            label, section = course_checkpoints.exercise_scope(method)
            query = public_query(message, section or None) or label
            language = " 英文" if "英文" in message else " 中文" if "中文" in message else ""
            arguments = {"query": query + language, "kind": "exercise", "online": "expand"}
            if section:
                arguments["section_code"] = section
            decision = self._tool_decision("find_reference", arguments, state)
            result = await self._decision_state(turn, state, decision)
            result["decision"]["external_practice"] = {"method": method, "focus": focus, "previous": previous}
            return result
        return await self._start_external_practice(turn, state, method, focus=focus, previous=previous)

    async def _start_external_practice(self, turn, state, method, *, focus="", previous="", online_status=""):
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._checkpoint_pilot_result(state, "请先完成当前的独立验证，再开始对话练习。", method)
        label, _ = course_checkpoints.exercise_scope(method)
        state = await self._switch_capability(turn, state, "practice")
        teaching = TeachingState.model_validate(state["teaching"])
        prior = teaching.capability_state.get("external_practice") or {}
        if not previous and prior.get("method") == method:
            previous = prior.get("form", "")
        feedback = f"为你选了一道{label}新题。"
        if online_status in {"unavailable", "disabled"}:
            feedback = "在线检索暂不可用，继续使用站内可核验的新题。"
        elif online_status == "searched":
            feedback = "下面是站内可核验的新题。找到的原站入口可在资料卡中查看。"
        elif online_status:
            feedback = "在线暂未发现新的练习入口，先做一道站内可核验的新题。"
        return await self._issue_checkpoint_pilot(
            turn, state, method, focus=focus, stage="practice", mode=settings.TEACHING_RUNTIME_CHECKPOINT_PILOT,
            seen=[], feedback=feedback, case_id=turn.id, prior_focus=previous, standalone=True,
            prefer_inline=bool(online_status),
        )

    async def _start_checkpoint_pilot(self, turn, state, method, problem, message, *, wrong_answer=False):
        mode = settings.TEACHING_RUNTIME_CHECKPOINT_PILOT
        stage: pilot.Stage = "probe"
        focus = {"bfs": "fifo", "quick_partition": "scan"}.get(method, "")
        feedback = ("最终答案和按题面复算的结果不同，先核对一个中间步骤。" if wrong_answer
                    else "先核对一个步骤。可以直接回答，也可以说「结束小测」。")
        question = None
        seen = [problem.shape] if problem else []
        if problem:
            try:
                if observation := pilot.supplied_observation(problem, message):
                    selected, raw = observation
                    target = pilot.expected(selected)
                    answer = pilot.parse_answer(selected, raw)
                    if answer is None:
                        return self._checkpoint_pilot_result(state, "这条记录的格式还无法核对，请重写该步骤。", method)
                    focus = pilot.focus_for(selected, answer)
                    stage = "transfer" if answer == target else "practice"
                    feedback = ("你提交的这一步与题面复算一致。换一题独立试试。" if stage == "transfer"
                                else f"你写的 {pilot.display_answer(selected, answer)} 与这一步的复算有差异。"
                                     f"{pilot.teaching_hint(method, focus)}")
                elif re.search(r"队列\s*[:：=]|high\s*(?:=|停在)|归位\s*[:：=]", message, re.I):
                    return self._checkpoint_pilot_result(
                        state, "请明确要核对的操作位置和答案，例如「处理完 C 后队列=[D]」或「high=2」。", method,
                    )
                elif isinstance(problem, pilot.Graph):
                    question = pilot.Question(problem=problem, field="queue", vertex=problem.start)
                    stage = "practice"
                else:
                    question = pilot.Question(problem=problem, field="high_stop")
                    stage = "practice"
            except ValueError as exc:
                return self._checkpoint_pilot_result(state, self._pilot_input_error(exc), method)
        prior_focus = None
        if problem is None and not wrong_answer and await self._personalization_enabled(turn.stu_id):
            previous = await self._checkpoint_pilot_history(turn, state, method)
            if previous:
                earlier = previous.wait_payload["checkpoint_completion"]
                if not earlier["correct"]:
                    focus = prior_focus = earlier["focus"]
                    stage = "practice"
                    feedback = "上次的新题还没独立做对，这次先核对同一个检查点。"
        return await self._issue_checkpoint_pilot(
            turn, state, method, focus=focus, stage=stage, mode=mode, seen=seen,
            feedback=feedback, case_id=turn.id, question=question, prior_focus=prior_focus,
        )

    async def _issue_checkpoint_pilot(self, turn, state, method, *, focus, stage, mode, seen, feedback,
                                      case_id, question=None, probes=0, prior_focus=None, recall_origin=None,
                                      locked=False, standalone=False, prefer_inline=False, target=None, source_ids=None):
        from app.services.learning_general_resources import exposed_rule_variants, reserved_verification_variants
        from app.services.learning_run_service import LearningRunService

        if stage != "recall" and len(seen) >= 8:
            return self._checkpoint_pilot_result(state, "这次带练已到题数上限。可以稍后重新开始。", method)
        if not locked:
            await LearningRunService()._lock_student(self.db, turn.stu_id)
        known = set(seen)
        pilot_shapes = method in pilot.TOPICS
        known.update(await exposed_rule_variants(self.db, turn.stu_id, state["course_id"], include_pilot_shapes=pilot_shapes))
        known.update(await reserved_verification_variants(
            self.db, turn.stu_id, state["course_id"], include_pilot_shapes=pilot_shapes,
        ))
        alternative = False
        if target:
            if target.previous_shape:
                known.add(target.previous_shape)
            question = practice_selection.select(target, known, source_ids)
            if source_ids is None and (question is None or practice_selection.has_inline_target(target, known)):
                _, section = course_checkpoints.exercise_scope(method)
                arguments = {"query": target.query, "section_code": section, "kind": "exercise", "online": "expand"}
                result = await self._decision_state(turn, state, self._tool_decision("find_reference", arguments, state))
                result["decision"]["adaptive_practice"] = asdict(target)
                return result
            if question is None:
                return self._checkpoint_pilot_result(
                    state, "暂时没有符合这次练习目标的未见题。可以换个考法，或发来想练的题。", method,
                )
            if source_ids is not None and not question.inline_source:
                feedback += "\n\n这次使用站内可复算题。"
        elif standalone:
            question = course_checkpoints.select_external_question(
                method, focus, prior_focus or "", known, prefer_inline=prefer_inline,
            )
            if question and question.inline_source:
                feedback = "下面这道授权外部练习可直接在对话里作答。"
        elif question is None:
            question, alternative = pilot.choose_question(method, focus, stage, known, mode)
        if question is None:
            if standalone and not any(item["type"] == "find_reference" for item in state.get("artifacts") or []):
                _, section = course_checkpoints.exercise_scope(method)
                return await self._practice_source_fallback(turn, state, {"section_code": section})
            return self._checkpoint_pilot_result(state, f"{feedback}\n\n暂时没有合适的未见新题。", method)
        shape = question.shape
        async with self.db.begin_nested() as reservation:
            for signature in dict.fromkeys([*seen, shape] if case_id == turn.id else [shape]):
                exposure = await record_preview_exposure(
                    self.db, student=turn.stu_id, course_id=state["course_id"], source_kind="runtime_preview",
                    source_id=f"pilot:{turn.id}", variant_signature=signature,
                )
                if exposure is None:
                    await reservation.rollback()
                    return self._checkpoint_pilot_result(state, "这道题的曝光状态无法确认，请稍后重试。", method)
        record = pilot.PilotWait(
            case_id=case_id, mode=mode, question=question, stage=stage,
            focus=question.field if isinstance(question, course_checkpoints.RuleQuestion) else focus,
            seen=list(dict.fromkeys([*seen, shape])), probes=probes + int(stage == "probe"),
            prior_focus=prior_focus, recall_origin=recall_origin, standalone=standalone,
        )
        await self._event(turn, "teaching_state_updated", {
            "kind": "checkpoint_pilot_selected", "method": method, "stage": stage, "mode": mode,
            "case_id": case_id, "field": question.field,
            **({"active_has_advantage": alternative}
               if stage == "probe" and mode != "fixed" and method in pilot.TOPICS else {}),
        }, commit=False)
        return await self._checkpoint_pilot_wait(turn, state, record, feedback)

    async def _checkpoint_pilot_wait(self, turn, state, record: pilot.PilotWait, feedback: str):
        stage_label = {"probe": "核对一步", "practice": "定向练习", "contrast": "换一种做法",
                       "transfer": "独立新题", "recall": "隔日无提示新题"}
        question = record.question
        course_question = isinstance(question, course_checkpoints.RuleQuestion)
        if record.standalone:
            if question.inline_source:
                source = inline_exercise_reference(question.reference_id)
                if source is None:
                    return self._checkpoint_pilot_result(state, "这道外部题的来源已撤回。可以说「换一道」继续。", question.topic)
                heading = f"授权外部题 · {source['publisher']}《{source['title']}》· 中文改编 · CC BY 2.5 CA"
            else:
                source = exercise_reference(question.topic, reference_id=question.reference_id) if question.reference_id else None
                heading = f"站内新题 · 题型参考 {source['publisher']}" if source else "站内新题"
            existing_urls = {item.get("url") for artifact in state.get("artifacts") or []
                             if artifact.get("type") == "find_reference"
                             for item in artifact.get("data", {}).get("sources", [])}
            if source and source["url"] not in existing_urls and not record.assisted and not record.format_retry:
                sources = dict(source, kind="exercise", guide=source.get("guide") or "原站可另行练习。")
                _, artifact = self._artifact("find_reference", {"sources": [sources]}, state, {})
                state = {**state, "artifacts": [*(state.get("artifacts") or []), artifact]}
        else:
            heading = stage_label[record.stage]
        return await self._wait_state(turn, {**state, "capability": "practice", "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer",
            "prompt": f"{heading}\n\n{question.prompt()}",
            "binding": {"capability": "practice", "checkpoint_pilot": heading},
            "wait_payload": {"checkpoint_pilot": record.model_dump(mode="json")},
            "options": [{"id": key, "label": key} for key in question.choices] if course_question else [],
            "allow_free_text": True, "free_text_label": "输入答案，或说结束小测",
        })

    async def _resume_checkpoint_pilot(self, turn, state, message, raw):
        try:
            record = pilot.PilotWait.model_validate(raw)
        except ValueError:
            return self._finish_with_artifact(
                state, "这道核对题的规则版本已变化，请重新开始带练。", "teaching_response", {},
            )
        question = record.question
        course_question = isinstance(question, course_checkpoints.RuleQuestion)
        method = question.topic
        if not await self._checkpoint_pilot_allowed(turn, state):
            return self._checkpoint_pilot_result(state, "已结束本轮对话小测，当前可继续原有学习流程。", method)
        if record.standalone:
            return await self._resume_external_practice(turn, state, record, message)
        if not _ACTION_BOUNDARY.search(message):
            legacy_entry = pilot.ENTRY.match(message) or pilot.QUICK_PRACTICE.fullmatch(message)
            course_entry = course_checkpoints.request(message) if not legacy_entry else None
            if legacy_entry or course_entry:
                if record.stage == "recall":
                    self._checkpoint_recall_receipt(turn, record)
                if course_entry:
                    return await self._checkpoint_course_entry(turn, state, course_entry)
                return await self._checkpoint_pilot_entry(turn, state, message)
        if re.fullmatch(r"(?:结束(?:小测)?|暂停(?:小测)?|跳过|退出|算了|换题|换图)[。！! ]*", message.strip()) or _TOPIC_SWITCH.search(message):
            if record.stage == "recall":
                self._checkpoint_recall_receipt(turn, record)
            return self._checkpoint_pilot_result(state, "已结束这道题。可以发来新题面继续。", method)
        if _HINT_REQUEST.search(message) or _HINT_ONLY.search(message) or re.fullmatch(r"提示[。？?！! ]*", message):
            if record.stage == "recall":
                self._checkpoint_recall_receipt(turn, record)
                return self._checkpoint_pilot_result(
                    state, "本次隔日复验已结束。若想看提示，可以开始普通带练。", method, assisted=True,
                )
            if record.stage == "transfer":
                return await self._advance_checkpoint_pilot(
                    turn, state, record, "practice", record.focus, "先切回带练。完成后会换一道新题独立尝试。",
                )
            if record.assisted:
                return await self._checkpoint_pilot_wait(turn, state, record, "刚才的提示仍适用，可以先试一次。")
            record = record.model_copy(update={"assisted": True})
            return await self._checkpoint_pilot_wait(
                turn, state, record, question.help() if course_question else
                pilot.teaching_hint(method, record.focus, contrast=record.stage == "contrast"),
            )
        answer = pilot.parse_answer(record.question, message)
        if answer is None:
            if record.format_retry:
                if record.stage == "recall":
                    self._checkpoint_recall_receipt(turn, record)
                return self._checkpoint_pilot_result(
                    state, "仍无法识别作答格式。本次未判对错，可以重新开始带练。", method,
                )
            record = record.model_copy(update={"format_retry": True})
            return await self._checkpoint_pilot_wait(
                turn, state, record, "请按题面格式填写答案，也可以点击选项。" if course_question else
                "请按题目要求只填写队列、数组、数值或下标。",
            )
        target = pilot.expected(record.question)
        correct = answer == target
        await self._event(turn, "teaching_state_updated", {
            "kind": "checkpoint_pilot_observed", "method": method, "case_id": record.case_id,
            "stage": record.stage, "field": record.question.field, "correct": correct, "assisted": record.assisted,
            "format_retry": record.format_retry, "prior_checkpoint_used": record.prior_focus is not None,
        }, commit=False)
        if record.stage in ("transfer", "recall"):
            return self._finish_checkpoint_pilot(turn, state, record, correct)
        if correct or record.stage == "contrast":
            note = ("这一步答对了。" if correct and not record.assisted else
                    "这一步用过提示。" if correct else "这个检查点仍需练习。")
            return await self._advance_checkpoint_pilot(turn, state, record, "transfer", record.focus,
                                                        f"{note}接下来换一道未见题，自己试一次。")
        focus = pilot.focus_for(record.question, answer)
        if record.stage == "probe" and record.probes < 2 and pilot.needs_direction_check(record.question, answer):
            return await self._advance_checkpoint_pilot(
                turn, state, record, "probe", "orientation", "这一步有几种可能，请再核对一次队列的书写方向。",
            )
        next_stage: pilot.Stage = "practice" if record.stage == "probe" else "contrast"
        if course_question:
            teaching = (f"先核对刚才那道题：{question.explanation}\n\n换一种问法再试一次。"
                        if next_stage == "contrast" else f"这道题有一步需要再练。{question.help()}")
        else:
            direction = pilot.direction_feedback(question, answer) if record.focus == "orientation" else ""
            teaching = direction or pilot.teaching_hint(method, focus, contrast=next_stage == "contrast")
        return await self._advance_checkpoint_pilot(
            turn, state, record, next_stage, focus, teaching,
        )

    async def _resume_external_practice(self, turn, state, record: pilot.PilotWait, message: str):
        question = record.question
        method = question.topic
        message = message.strip()
        if re.fullmatch(r"(?:结束(?:小测|练习)?|跳过|退出|算了)[。！! ]*", message):
            return self._checkpoint_pilot_result(state, "这道练习已结束。", method)
        if not _ACTION_BOUNDARY.search(message) and (
            _NEXT_PRACTICE.fullmatch(message) or _EXERCISE_CARD_REQUEST.search(message) or _TOPIC_SWITCH.search(message)
            or re.match(r"^换(?:题|图)(?:[。！! ]|$)", message)
        ):
            topic = _topic_from_message(message)
            target = course_checkpoints.exercise_topic(topic, message)
            if (not target and _EXERCISE_ONLINE.search(message)
                    and (related := course_checkpoints.related_exercise_topics(message))):
                return await self._checkpoint_course_entry(turn, state, ("外部带练", related, True))
            if ((any(topic.values()) and not target)
                    or self._problem_data_supplied(message, topic_algorithm=topic.get("algorithm", ""))):
                return await self._practice_turn(turn, state, message, force_random=True)
            return await self._request_external_practice(turn, state, target or method, message, previous=record.focus)
        if _HINT_REQUEST.search(message) or _HINT_ONLY.search(message) or re.fullmatch(r"提示[。？?！! ]*", message):
            record = record.model_copy(update={"assisted": True})
            return await self._checkpoint_pilot_wait(turn, state, record, question.help())
        choice = re.fullmatch(r"(?:我选|选|答案是)\s*([ABCD])[。！!]*", message, re.I)
        answer = question.answer(choice[1] if choice else message)
        if answer is None:
            record = record.model_copy(update={"format_retry": True})
            return await self._checkpoint_pilot_wait(turn, state, record, "请按题面顺序填数值，或点击一个选项。")

        target = pilot.expected(question)
        correct = answer == target
        difference = None
        if correct:
            text = "已核验，回答正确。" + ("这次用过提示。" if record.assisted else "")
        elif question.answer_fields:
            label, chosen, expected = next((label, chosen, expected)
                                           for label, chosen, expected in zip(question.answer_fields, answer, target)
                                           if chosen != expected)
            difference = {"label": label, "chosen": chosen, "expected": expected}
            text = f"第一个填写有差异的位置是「{label}」。你填了 {chosen}，复算结果为 {expected}。"
        else:
            chosen, expected = (question.choices[value[0]] for value in (answer, target))
            label = {"queue_state": "该步的队列状态", "duplicate_enqueue": "该步的队列状态",
                     "visit_order": "完整访问顺序", "next_vertex": "下一顶点"}.get(
                question.field, "最终结果",
            )
            if question.field == "visit_order":
                position = next((i for i, pair in enumerate(zip(chosen.split(), expected.split()), 1)
                                 if pair[0] != pair[1]), min(len(chosen.split()), len(expected.split())) + 1)
                label = f"访问序列第 {position} 项"
            difference = {"label": label, "chosen": chosen, "expected": expected}
            text = f"「{label}」需要再核对。你选了 {chosen}，复算结果为 {expected}。"
        if not correct and question.checkpoint_content:
            from app.services.learning_checkpoint_coaching import checkpoint_issue

            issue = checkpoint_issue(question.checkpoint_content, ",".join(answer))
            if issue:
                difference = {"label": issue.label, "chosen": issue.selected, "expected": issue.expected,
                              "position": issue.position}
                text = f"{issue.observation}。{issue.hint}"
        result = {"method": method, "form": question.field, "correct": correct, "assisted": record.assisted,
                  "difference": difference, "reference_id": question.reference_id, "recorded_grade": False,
                  "inline_source": question.inline_source}
        if question.practice_case:
            result["practice_case"] = question.practice_case
        if skill := skills.skill_for(method, question.field):
            result["diagnostic"] = skills.observation(
                skill, correct=correct, assisted=record.assisted, rule_version=question.rule_version,
                shape=question.shape, difference=(difference or {}).get("label", ""),
                matched=",".join(answer) in question.misconception_answers,
            )
            if result["diagnostic"]["matches"]:
                text += f"\n\n{skill.claim}。{skill.probe}"
        teaching = TeachingState.model_validate(state["teaching"])
        teaching.capability_state["external_practice"] = {"method": method, "form": question.field}
        add_evidence(teaching, kind="practice_feedback", ref=f"exercise:{turn.id}", summary=text, data=result)
        state["teaching"] = dump_state(teaching)
        await self._record_scaffold(turn, state, evidence_ref=f"exercise:{turn.id}", observed_rung=int(record.assisted),
                                    outcome=("assisted" if record.assisted else "independent")
                                    + ("_correct" if correct else "_incorrect"))
        suggestion = await self._external_practice_suggestion(turn, state, question, result)
        if question.inline_source:
            text = f"{text}\n\n{question.explanation}"
            if example := interactive.licensed_example(question.reference_id):
                artifact = add_artifact(teaching, artifact_type="licensed_example", data=example,
                                        status="validated", source_refs=[question.reference_id])
                state["teaching"] = dump_state(teaching)
                state["artifacts"] = [*(state.get("artifacts") or []), artifact.model_dump(mode="json")]
        return self._finish_with_artifact(state, f"{text}\n\n{suggestion}", "practice_feedback", result)

    async def _external_practice_suggestion(self, turn, state, question, result: dict) -> str:
        # 模型只选教学建议。判分、首差和确定性讲解始终来自冻结题面。
        if question.field == "duplicate_enqueue":
            choices = {"rule": "一个顶点首次入队时就标记。", "trace": "每次从队首取出顶点后，只写出首次发现的邻点。"}
        elif question.topic == "bfs" and not question.inline_source:
            choices = {"rule": "按队首先出和入队即标记的规则复查。",
                       "trace": "把每次处理后的队列和已访问序列分两行记下来，再核对一次。"}
        elif question.topic == "circular_queue" and not question.inline_source:
            choices = {"rule": "先判断这次操作是否成功，再更新下标和 count。",
                       "trace": "每一步分别记录 front、rear、count，遇到末尾下标时检查取模。"}
        else:
            choices = {"rule": question.help(), "trace": "把题面给出的条件和你用到的规则逐项对照，再试一道同类题。"}
        selected = "rule" if result["correct"] else "trace"
        remaining = self._remaining(state)
        if remaining["model_calls"] > 0 and not state.get("hints_only"):
            payload = build_step_input(
                state=TeachingState.model_validate(state["teaching"]),
                message="请根据本次练习的程序回执，选择一条最合适的后续建议。用 respond 或 finish，reply 只填 rule 或 trace。",
                last_observation={"kind": "practice_feedback", "receipt": result, "suggestions": choices},
                student_id=turn.stu_id, course_id=state["course_id"], section_uid=None, independent_check=False,
                remaining={**remaining, "model_calls": 1, "tool_calls": 0, "expert_calls": 0},
                finalize_only=True, capability="practice",
            )
            payload.update(available_actions=[], available_experts=[])
            if payload["context_budget"].get("fits") is not False:
                self._bump(state, "model_calls")
                await self._event(turn, "model_started", {"purpose": "practice_feedback"})
                try:
                    decision, usage = await asyncio.wait_for(
                        self.coordinator.decide(student_id=turn.stu_id, payload=payload), timeout=3,
                    )
                except (CoordinatorError, TimeoutError):
                    pass
                else:
                    self._record_tokens(state, usage)
                    if decision.kind in {"respond", "finish"} and (reply := (decision.reply or "").strip()) in choices:
                        selected = reply
                await self._event(turn, "model_finished", {"purpose": "practice_feedback"})
        return choices[selected] + " 想继续时可以说「换一道」。"

    async def _advance_checkpoint_pilot(self, turn, state, record, stage, focus, feedback):
        return await self._issue_checkpoint_pilot(
            turn, state, record.question.topic, stage=stage, focus=focus,
            mode=record.mode, seen=record.seen, feedback=feedback, case_id=record.case_id,
            probes=record.probes, prior_focus=record.prior_focus,
        )

    @staticmethod
    def _checkpoint_recall_receipt(turn, record):
        turn.wait_payload = {**(turn.wait_payload or {}), "checkpoint_recall": record.recall_origin}

    def _finish_checkpoint_pilot(self, turn, state, record, correct):
        method = record.question.topic
        receipt = f"这道独立新题{'答对了' if correct else '还需要再练'}。"
        if record.stage == "recall":
            self._checkpoint_recall_receipt(turn, record)
            return self._checkpoint_pilot_result(state, receipt, method, correct=correct, phase="delayed_transfer")
        turn.wait_payload = {**(turn.wait_payload or {}), "checkpoint_completion": {
            "version": 1, "method": method, "focus": record.focus, "correct": correct,
            "case_id": record.case_id, "mode": record.mode, "seen": record.seen,
        }}
        due = iso(turn.created_at + timedelta(days=1))
        return self._checkpoint_pilot_result(
            state, f"{receipt}24～72 小时内回到这个对话，输入「{pilot.topic_label(method)}隔日复验」可做一题不同结构的无提示新题。",
            method, correct=correct, phase="immediate_transfer", recall_available_at=due,
        )

    async def _checkpoint_pilot_recall(self, turn, state, method):
        from app.services.learning_run_service import LearningRunService

        await LearningRunService()._lock_student(self.db, turn.stu_id)
        recent = await self._checkpoint_pilot_history(turn, state, method, same_chat=True)
        if recent is None:
            return self._checkpoint_pilot_result(state, "这个对话还没有该方法的独立小测，请先完成一次带练。", method)
        elapsed = utcnow() - recent.created_at
        if elapsed < timedelta(days=1):
            return self._checkpoint_pilot_result(
                state, "现在还未满 24 小时，请到期后回来做无提示新题。", method,
                recall_available_at=iso(recent.created_at + timedelta(days=1)),
            )
        if elapsed > timedelta(days=3):
            return self._checkpoint_pilot_result(state, "本轮隔日复验窗口已结束，可以重新开始带练。", method)
        previous = await self.db.scalar(select(LearningTurn.id).where(
            LearningTurn.stu_id == turn.stu_id, LearningTurn.conversation_id == turn.conversation_id,
            LearningTurn.deleted_at.is_(None),
            (LearningTurn.wait_payload["checkpoint_recall"].as_string() == recent.id)
            | ((LearningTurn.wait_payload["checkpoint_pilot"]["recall_origin"].as_string() == recent.id)
               & (LearningTurn.wait_status == "open") & (LearningTurn.wait_expires_at > utcnow()))
            | ((LearningTurn.input["wait_payload"]["checkpoint_pilot"]["recall_origin"].as_string() == recent.id)
               & LearningTurn.status.in_(("accepted", "running"))),
        ).limit(1))
        if previous:
            return self._checkpoint_pilot_result(state, "这个对话中已有同一轮隔日复验，请查看之前的题或结果。", method)
        summary = recent.wait_payload["checkpoint_completion"]
        return await self._issue_checkpoint_pilot(
            turn, state, method, stage="recall", focus=summary["focus"], mode=summary["mode"],
            seen=summary["seen"], feedback="请自己完成这道新题。", case_id=summary["case_id"],
            recall_origin=recent.id, locked=True,
        )

    async def _start_bfs_coaching(self, turn, state, arguments, message, *, wrong_answer=False):
        if await self._checkpoint_pilot_allowed(turn, state):
            try:
                problem = pilot.parse_prompt("bfs", message)
                if problem is None and arguments.get("edges") and arguments.get("start"):
                    problem = pilot.Graph(
                        edges=arguments["edges"], start=arguments["start"],
                        neighbor_order=arguments.get("neighbor_order") or {},
                    )
            except ValueError as exc:
                return self._checkpoint_pilot_result(state, self._pilot_input_error(exc), "bfs")
            return await self._start_checkpoint_pilot(
                turn, state, "bfs", problem, message, wrong_answer=wrong_answer,
            )
        feedback = "这次遍历答案和按题面复算的结果不同。" if wrong_answer else ""
        skill = "queue"
        shapes = []
        if arguments.get("algorithm") == "bfs" and arguments.get("edges") and arguments.get("start"):
            try:
                shapes = [bfs_shape(arguments["edges"], arguments["start"])]
                observation = observed_queue(arguments, message)
            except ValueError as exc:
                feedback = f"这组队列记录暂不能核对。{str(exc)[:120]}"
            else:
                if observation["status"] == "difference":
                    chosen, expected = observation["chosen"], observation["expected"]
                    skill = "discovery" if len(chosen) > len(set(chosen)) else "queue"
                    feedback = f"第 {observation['step']} 步是最早有记录的差异，你写的是 {chosen}。"
                    if not state.get("hints_only"):
                        feedback += f"按题面复算，这一步的队列是 {expected}。"
                elif observation["status"] == "observed_match":
                    feedback = "你写出的队列检查点都与复算相符。"
        if not feedback:
            feedback = "先用一个小问题区分队列顺序和入队标记，再针对卡住的地方练。"
        coach = {"stage": "probe", "seed": turn.id, "skill": skill, "first_skill": skill,
                 "missed": [], "steps": 0, "passed": 0, "shapes": shapes}
        return await self._bfs_coaching_wait(turn, state, coach, feedback)

    async def _bfs_coaching_wait(self, turn, state, coach, feedback):
        if coach["stage"] == "probe":
            question, _ = bfs_probe(coach["seed"], coach["skill"])
            prompt = question["question"]
            options = [{"id": item["value"], "label": item["value"], "description": item["text"]}
                       for item in question["options"]]
        else:
            from app.services.learning_general_resources import exposed_rule_variants
            from app.services.learning_run_service import LearningRunService

            await LearningRunService()._lock_student(self.db, turn.stu_id)
            seen = await exposed_rule_variants(self.db, turn.stu_id, state["course_id"])
            seen.update(coach["shapes"])
            question = verification_question(
                f"{coach['seed']}:{coach['steps']}", coach["skill"], seen, include_new=coach["passed"] == 0,
            )
            if question is None:
                return self._finish_with_artifact(
                    state, f"{feedback}\n\n暂时没有符合这项能力的新变式。", "practice_feedback",
                    {"independent_passed": coach["passed"], "recorded_grade": False},
                )
            async with self.db.begin_nested() as reservation:
                for signature in (question["signature"], question["shape"]):
                    exposure = await record_preview_exposure(
                        self.db, student=turn.stu_id, course_id=state["course_id"],
                        source_kind="runtime_preview", source_id=question["signature"], variant_signature=signature,
                    )
                    if exposure is None:
                        await reservation.rollback()
                        return self._finish_with_artifact(
                            state, f"{feedback}\n\n暂时无法确认题目是未见变式，请稍后再测。", "practice_feedback",
                            {"independent_passed": coach["passed"], "recorded_grade": False},
                        )
            coach = {**coach, "expected": question["expected"],
                     "shapes": [*coach["shapes"], question["shape"]]}
            prompt = f"独立小测 {coach['passed'] + 1}/2\n\n{question['prompt']}"
            options = []
        coach = {**coach, "prompt": prompt, "options": options}
        return await self._wait_state(turn, {**state, "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer", "prompt": prompt,
            "binding": {"capability": "practice", "coaching": coach["stage"]},
            "wait_payload": {"bfs_coaching": coach}, "options": options,
            "allow_free_text": True, "free_text_label": "输入答案，或说结束小测",
        })

    async def _resume_bfs_coaching(self, turn, state, resume, coach):
        answer = str(resume.get("answer") or "").strip()
        if (re.fullmatch(r"(?:结束(?:小测)?|暂停(?:小测)?|算了|退出)[。！ ]*", answer)
                or await self._independent_check(turn.stu_id, state["course_id"], state=state)):
            return self._finish_with_artifact(
                state, f"小测到这里。本次独立答对 {coach['passed']} 道。", "practice_feedback",
                {"independent_passed": coach["passed"], "recorded_grade": False},
            )
        skill = coach["skill"]
        help_requested = bool(_HINT_REQUEST.search(answer) or _HINT_ONLY.search(answer))
        if coach["stage"] == "probe":
            typed = re.fullmatch(r"(?:我选|选|答案是)?\s*([ABCD])[。.!！ ]*", answer.upper())
            choice = resume.get("selected_option") or (typed[1] if typed else "")
            if not choice:
                message = BFS_SKILL_HELP[skill] if help_requested else "请选择一个选项，再核对这一项。"
                return await self._repeat_bfs_coaching_wait(turn, state, {
                    **coach, "assisted_probe": bool(coach.get("assisted_probe") or help_requested),
                }, message)
            _, expected = bfs_probe(coach["seed"], skill)
            observed_gap = choice != expected
            assisted = bool(coach.get("assisted_probe") or help_requested)
            await self._record_scaffold(
                turn, state,
                outcome=("assisted" if assisted else "independent") + ("_incorrect" if observed_gap else "_correct"),
                evidence_ref=f"bfs:{skill}:{coach.get('seed')}",
            )
            missed = [*coach["missed"], skill] if observed_gap or assisted else coach["missed"]
            difficulty = (BFS_SKILL_HELP[skill] if observed_gap
                          else "这一题答对了。")
            if coach["steps"] == 0:
                other = "queue" if skill == "discovery" else "discovery"
                return await self._bfs_coaching_wait(
                    turn, state, {**coach, "skill": other, "missed": missed, "steps": 1, "assisted_probe": False},
                    difficulty,
                )
            next_skill = missed[0] if missed else coach["first_skill"]
            return await self._bfs_coaching_wait(
                turn, state, {**coach, "stage": "verify", "skill": next_skill, "steps": 0},
                f"{difficulty}\n\n接下来换两张新图，看看你能不能自己完成这一项。",
            )

        if not help_requested:
            answer = unicodedata.normalize("NFKC", answer).upper().rstrip("。!. ")
            if re.fullmatch(r"[A-F，,、→\-\s]+", answer):
                answer = re.sub(r"[^A-F]", "", answer)
            elif skill == "discovery" and answer in {"无", "没有", "没有节点"}:
                answer = "无"
            else:
                format_hint = ("请按入队顺序输入节点字母，没有就写「无」。" if skill == "discovery"
                               else "请从队首到队尾输入节点字母。")
                return await self._repeat_bfs_coaching_wait(turn, state, coach, format_hint)
        correct = not help_requested and answer == coach["expected"]
        await self._record_scaffold(
            turn, state,
            outcome=("hint_requested" if help_requested else
                     "independent_correct" if correct else "independent_incorrect"),
            evidence_ref=f"bfs:{skill}:{coach.get('seed')}",
        )
        passed = coach["passed"] + 1 if correct else 0
        feedback = ("这题独立答对了。" if correct else
                    f"{'这题使用了提示。' if help_requested else '这题的答案需要再核对。'}{BFS_SKILL_HELP[skill]}")
        if passed == 2 or coach["steps"] >= 3:
            ending = ("两道不同结构的新题均已独立答对。可从学习目标正式验证，进入到期复测。"
                      if passed == 2 else "本轮小测告一段落，可以继续定向补练后再测。")
            return self._finish_with_artifact(
                state, f"{feedback}\n\n{ending}", "practice_feedback",
                {"independent_passed": passed, "recorded_grade": False, "skill": skill,
                 "coaching_verification": "bfs"},
            )
        return await self._bfs_coaching_wait(turn, state, {
            **coach, "passed": passed, "steps": coach["steps"] + 1,
        }, feedback)

    async def _repeat_bfs_coaching_wait(self, turn, state, coach, feedback):
        return await self._wait_state(turn, {**state, "partial_replies": [feedback]}, {
            "wait_kind": "learner_answer", "prompt": coach["prompt"],
            "binding": {"capability": "practice", "coaching": coach["stage"]},
            "wait_payload": {"bfs_coaching": coach}, "options": coach["options"],
            "allow_free_text": True, "free_text_label": "输入答案，或说结束小测",
        })

    async def _practice_from_arguments(self, turn, state: RuntimeGraphState,
                                       arguments: dict[str, Any], *,
                                       example_id: str | None = None,
                                       title: str = "") -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        args = dict(arguments)
        args["mode"] = "practice"
        args.pop("prediction", None)
        if (args.get("algorithm") == "bfs" and not args.get("challenge")
                and re.search(r"下一步|单步|考我一步", str(state.get("message") or ""))):
            args["challenge"] = "next_vertex"
        if (args.get("algorithm") == "quick_partition" and args.get("partition_scheme", "pit") == "pit"
                and args.get("values") and await self._checkpoint_pilot_allowed(turn, state)):
            try:
                problem = pilot.Partition(values=args["values"], pivot_index=args.get("pivot_index", 0))
            except ValueError as exc:
                return self._checkpoint_pilot_result(state, self._pilot_input_error(exc), "quick_partition")
            return await self._start_checkpoint_pilot(turn, state, "quick_partition", problem, state["message"])
        try:
            result = simulate_example(ExampleInput.model_validate(args))
        except Exception as exc:
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="练习参数不完整或不合 Schema。",
                expected_observation="学生补充合法题目数据或改用画布。",
                wait=WaitDirective(
                    kind="clarification",
                    prompt=f"这道题的数据还不完整，不能直接出题：{str(exc)[:160]}。请补充题目或换一个示例。",
                    expected_fields=["visual_spec"], allow_free_text=True,
                    options=[{"id": "random_example", "label": "换一个随机示例（推荐）",
                              "recommended": True, "description": "从预置题池重新抽一道"}],
                    binding={"capability": "practice"},
                ),
            ))
        question = str(result.get("question") or "").strip()
        if not question:
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="该示例没有可判分的题面。",
                expected_observation="学生选择演示或换一个示例。",
                wait=WaitDirective(
                    kind="clarification", prompt="这个知识点目前只有演示示例。要先看演示，还是换一道可判分的题？",
                    expected_fields=["choice"],
                    options=[
                        {"id": "demo", "label": "先完整演示（推荐）", "recommended": True,
                         "description": "展示确定性步骤"},
                        {"id": "random_example", "label": "换一道可判分的题", "description": "从预置题池重抽"},
                    ],
                    allow_free_text=True, binding={"capability": "practice"},
                ),
            ))
        capability_state = {
            "pending_example_id": example_id,
            "pending_arguments": args,
            "pending_question": question[:500],
            "last_example_id": example_id or teaching.capability_state.get("last_example_id"),
        }
        teaching.example_arguments = {k: v for k, v in args.items() if k not in {"prediction", "mode", "challenge"}}
        set_capability(teaching, "practice", capability_state=capability_state)
        state["teaching"] = dump_state(teaching)
        prompt = f"{result.get('description') or ''}\n\n{question}".strip()
        decision = TeachingDecision(
            kind="wait", strategy="practice", rationale="先给题并等待作答，作答前不展示步骤。",
            expected_observation="学生提交预测答案。",
            wait=WaitDirective(
                kind="learner_answer", prompt=prompt[:500], expected_fields=["prediction"],
                options=[
                    {"id": "change_example", "label": "换一个示例", "description": "重新随机抽一道"},
                    *([] if state.get("hints_only") or any(
                        action.get("after_answer") for action in state.get("pending_actions", [])
                    ) else [{"id": "demo", "label": "先完整演示", "description": "放弃本题，查看完整步骤"}]),
                ],
                allow_free_text=True, free_text_label="直接输入答案",
                binding={
                    "capability": "practice",
                    "tool": "simulate_example", "arguments": args, "missing": ["prediction"],
                    "example_id": example_id or "", "title": title,
                    "source_message": str(state.get("message") or "")[:400],
                },
            ),
        )
        return await self._apply_decision(turn, state, decision)

    async def _demo_turn(self, turn, state: RuntimeGraphState, message: str) -> RuntimeGraphState:
        if state.get("visual_spec"):
            try:
                visual = self._visual_spec_arguments(state)
            except ValueError as exc:
                return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
            if visual is not None:
                return await self._demo_from_arguments(turn, state, visual)
        is_chat = turn.conversation_id.startswith("chat-")
        topic = await self._remember_topic(turn, state, message) if is_chat else self._active_topic(state, message)
        teaching = TeachingState.model_validate(state["teaching"])
        task_method = (state.get("task_context") or {}).get("method")
        algorithm = topic.get("algorithm", "")
        supplied = self._problem_data_supplied(message, topic_algorithm=algorithm)
        reuse = not supplied or self._explicit_reuse(state, message)
        try:
            visual = self._reused_example(state) if reuse else None
            if visual is None and supplied and algorithm == "binary_search":
                visual = binary_search_arguments(message)
            variant = _QUICK_VARIANT.search(message)
            if (variant or supplied) and (
                topic.get("algorithm") == "quick_partition" or task_method == "quick_partition"
                or (visual or {}).get("algorithm") == "quick_partition"
            ):
                name = variant[0].casefold() if variant else "挖坑法"
                if re.search(r"hoare|三路|three[ -]way", name):
                    return await self._generic_demo(turn, state, topic, visual)
                scheme = "lomuto" if name == "lomuto" else "pit" if name in {"挖坑法", "填坑法"} else "swap"
                sample = get_example(str(state.get("example_id") or "")) or select_example(
                    algorithm="quick_partition", capability="demo",
                )
                args = dict(visual if (visual or {}).get("algorithm") == "quick_partition"
                            else sample.arguments if sample else {})
                if values := integer_array(message):
                    args["values"] = values
                    args.pop("pivot_index", None)
                elif supplied and (visual or {}).get("algorithm") != "quick_partition":
                    raise ValueError("请补齐快排数组，例如 [5, 3, 8, 4, 2]")
                values = args.get("values") or []
                if pivot := _QUICK_PIVOT.search(message):
                    args["pivot_index"] = int(pivot[1])
                elif pivot := _QUICK_PIVOT_VALUE.search(message):
                    if int(pivot[1]) not in values:
                        raise ValueError("指定枢轴不在数组中")
                    args["pivot_index"] = values.index(int(pivot[1]))
                elif re.search(r"(?:尾|末|最后一个)元素", message):
                    args["pivot_index"] = len(values) - 1
                elif re.search(r"(?:首|第一个)元素", message):
                    args["pivot_index"] = 0
                if not 2 <= len(values) <= 12 or any(not -99 <= value <= 99 for value in values):
                    raise ValueError("快排数组需要 2–12 个 -99 到 99 的整数")
                if not 0 <= args.get("pivot_index", 0) < len(values):
                    raise ValueError("枢轴下标超出数组范围，下标从 0 开始")
                args.update(algorithm="quick_partition", partition_scheme=scheme)
                return await self._demo_from_arguments(turn, state, args)
        except ValueError as exc:
            if supplied:
                return await self._problem_data_wait(turn, state, message, str(exc))
            return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
        if visual is not None:
            return await self._demo_from_arguments(turn, state, visual)
        selected_id = str(state.get("example_id") or "").strip()
        if selected_id and not supplied:
            spec = get_example(selected_id)
            if spec is not None and spec.supports_demo:
                args = dict(spec.arguments)
                args["mode"] = "demonstrate"
                args.pop("challenge", None)
                return await self._demo_from_arguments(turn, state, args, example_id=spec.id)
        drawing = self._explicit_arguments(message, algorithm=algorithm)
        if not supplied and not drawing:
            drawing = _drawing_from_wait_prompt(message)
        if drawing:
            return await self._demo_from_arguments(turn, state, drawing)
        if supplied and (algorithm in GRAPH_ALGORITHMS - {"kruskal"}
                         or algorithm in {"binary_search", "quick_partition", "circular_queue", "stack"}):
            return await self._problem_data_wait(turn, state, message)
        method = topic.get("method") if is_chat else (state.get("current_action") or {}).get("method")
        original = str((turn.input or {}).get("message") or "")
        if is_chat and topic.get("algorithm") and _DRAW_REQUEST.search(f"{original} {message}"):
            spec = select_example(algorithm=topic["algorithm"], capability="demo")
            if spec is not None and spec.input_kind == "graph":
                return await self._demo_from_arguments(turn, state, spec.arguments, example_id=spec.id)
        if method not in SUPPORTS:
            normalized = re.sub(r"\s+", "", message).casefold()
            names = ((key, re.sub(r"\s+", "", METHOD_NAMES.get(key, key)).casefold()) for key in SUPPORTS)
            candidates = [(key, len(label)) for key, label in names if label in normalized]
            method = next((key for key in SUPPORTS if re.search(
                rf"(?<![a-z0-9_]){key}(?![a-z0-9_])", normalized,
            )), None)
            if not method and candidates:
                method = max(candidates, key=lambda item: item[1])[0]
        if is_chat and supplied:
            # 明确给了数据但上面的确定性解析器没有接住时，固定题面会替换学生的输入。
            return await self._generic_demo(turn, state, topic)
        if method in SUPPORTS:
            state = {**state, "explicit_command": True}
            return await self._decision_state(turn, state, self._tool_decision(
                "demonstrate_method", {"method": method}, state))
        if is_chat and not any(topic.values()):
            request = re.sub(r"请|帮我|给我|演示|演练|逐步|一个|算法|流程图|流程|过程|例子|一下|一遍|怎么|如何|[\s。？?！!]", "", message)
            if len(request) >= 2:
                return await self._generic_demo(turn, state, topic)
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify",
                wait=WaitDirective(kind="clarification", prompt="你想演示哪个知识点？可以直接说方法或贴题面。",
                                   expected_fields=["topic"], allow_free_text=True,
                                   binding={"capability": "demo"}),
            ))
        spec = select_example(
            section_code=topic.get("section_code") or None,
            method=topic.get("method") or None,
            algorithm=topic.get("algorithm") or None,
            capability="demo",
            exclude=[str(teaching.capability_state.get("last_example_id") or "")],
        )
        if spec is None and (topic.get("algorithm") or not is_chat):
            spec = select_example(algorithm=topic.get("algorithm") or None, capability="demo")
        if spec is None:
            if is_chat:
                return await self._generic_demo(turn, state, topic)
            return await self._apply_decision(turn, state, self._capability_choice(
                state, "demo", prompt="你想演示哪个知识点？可以选随机示例，或自己画/粘贴数据。"))
        args = dict(spec.arguments)
        args["mode"] = "demonstrate"
        set_capability(teaching, "demo", capability_state={"last_example_id": spec.id})
        state["teaching"] = dump_state(teaching)
        return await self._demo_from_arguments(turn, state, args, example_id=spec.id)

    @staticmethod
    def _explicit_reuse(state: RuntimeGraphState, message: str) -> bool:
        text = unicodedata.normalize("NFKC", message)
        if "[" in text or graph_edges_supplied(text) or _DATA_DECLARATION.search(text):
            return False
        return bool(_REUSE_GRAPH.search(message) or (state.get("current_action") or {}).get("reuse_example"))

    @staticmethod
    def _problem_data_supplied(message: str, *, topic_algorithm: str) -> bool:
        if re.search(r"[\[［【]", message):
            return True
        if topic_algorithm in GRAPH_ALGORITHMS:
            return graph_data_supplied(unicodedata.normalize("NFKC", message))
        return bool(_DATA_DECLARATION.search(message))

    async def _problem_data_wait(self, turn, state: RuntimeGraphState, message: str,
                                 detail: str = "") -> RuntimeGraphState:
        topic = self._active_topic(state, message)
        algorithm = topic.get("algorithm", "")
        if not detail and algorithm in GRAPH_ALGORITHMS:
            detail = graph_input_question(message, algorithm)
        if not detail and algorithm == "binary_search":
            detail = "请提供升序整数数组和目标值，例如「[1, 3, 5, 7]，目标是 7」"
        if not detail:
            detail = "请补全题面的数据，或明确说「用示例」让我选一题"
        return await self._apply_decision(turn, {**state, "message": message}, TeachingDecision(
            kind="wait", strategy="clarify",
            wait=WaitDirective(kind="clarification", prompt=f"{detail.rstrip('。')}。",
                               expected_fields=["problem_data"],
                               binding={"capability": state.get("capability"), "input_mode": "problem_data"},
                               allow_free_text=True),
        ))

    async def _generic_demo(self, turn, state: RuntimeGraphState, topic: dict[str, str],
                            example: dict[str, Any] | None = None) -> RuntimeGraphState:
        if state.get("hints_only") or await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "当前只提供提示。可以在完成独立作答后查看完整演示。", "teaching_response", {},
            )
        return await self._coordinator_decision(turn, {
            **state, "steps": int(state.get("steps", 0)) + 1,
            "last_observation": {"kind": "process_demo_request", "topic": self._topic_label(topic, ""),
                                 "example": example or {},
                                 "instruction": "按学生指定的算法和变体使用 demonstrate_process。"},
        })

    async def _demo_from_arguments(self, turn, state: RuntimeGraphState,
                                   arguments: dict[str, Any], *,
                                   example_id: str | None = None) -> RuntimeGraphState:
        args = dict(arguments)
        args["mode"] = "demonstrate"
        args.pop("prediction", None)
        args.pop("challenge", None)
        state = {**state, "explicit_command": True}
        if example_id:
            teaching = TeachingState.model_validate(state["teaching"])
            set_capability(teaching, "demo", capability_state={"last_example_id": example_id})
            state["teaching"] = dump_state(teaching)
            method = self._active_topic(state, str(state.get("message") or "")).get("method")
            if args.get("algorithm") == "shortest_path" and method in {"floyd", "floyd_each"}:
                args["path_method"] = "floyd"
        decision = self._tool_decision("simulate_example", args, state)
        return await self._decision_state(turn, state, decision)

    def _visual_spec_arguments(self, state: RuntimeGraphState) -> dict[str, Any] | None:
        raw = state.get("visual_spec")
        if not isinstance(raw, dict) or not raw:
            return None
        from pydantic import TypeAdapter, ValidationError
        from app.schemas.visual_spec import (
            ArraySpec, GraphSpec, LinearSpec, StringSpec, TreeSpec, WeightSpec,
            validate_visual_spec,
        )

        adapter = TypeAdapter(GraphSpec | TreeSpec | LinearSpec | ArraySpec | WeightSpec | StringSpec)
        try:
            spec = adapter.validate_python(raw)
        except ValidationError as exc:
            raise ValueError("画布输入格式不正确") from exc
        result = validate_visual_spec(spec)
        if not result.ok:
            raise ValueError("；".join(result.errors) or "画布输入不完整")
        return dict(result.arguments) if result.arguments else None

    def _visual_error_wait(self, message: str) -> TeachingDecision:
        return TeachingDecision(
            kind="wait", strategy="clarify", rationale="画布输入不合法，先修正再执行。",
            expected_observation="学生修正画布数据。",
            wait=WaitDirective(
                kind="clarification",
                prompt=f"画布输入还不能执行：{message[:180]}。请修正后重试，或换一个随机示例。",
                expected_fields=["visual_spec"], allow_free_text=True,
                options=[{"id": "random_example", "label": "换一个随机示例（推荐）",
                          "recommended": True, "description": "从预置题池重新抽一道"}],
                binding={"capability": "practice", "input_mode": "canvas"},
            ),
        )

    def _explicit_arguments(self, message: str, *, algorithm: str = "") -> dict[str, Any] | None:
        """抽取学生明确写出的数据；缺数据不补造。"""
        queue_check = circular_queue_check_from_message(message)
        if queue_check and queue_check.checkpoint is None:
            return {"algorithm": "circular_queue", "capacity": queue_check.capacity,
                    "operations": queue_check.operations, "mode": "demonstrate"}
        stack_operations = stack_operations_from_message(message)
        if stack_operations:
            return {"algorithm": "stack", "stack_operations": stack_operations,
                    "mode": "demonstrate"}
        graph_draw = graph_algorithm_check_from_message(message, algorithm_hint=algorithm)
        if graph_draw:
            arguments: dict[str, Any] = {"algorithm": graph_draw.algorithm}
            if graph_draw.weighted_edges is not None:
                arguments["weighted_edges"] = [list(edge) for edge in graph_draw.weighted_edges]
            if graph_draw.edges is not None:
                arguments["edges"] = [list(edge) for edge in graph_draw.edges]
            if graph_draw.start:
                arguments["start"] = graph_draw.start
            if graph_draw.algorithm == "dfs":
                arguments["directed"] = graph_draw.directed
            return arguments
        shortest = (shortest_path_check_from_message(message + (" 最短路径 演算" if algorithm == "shortest_path" else ""))
                    if algorithm in {"", "shortest_path"} else None)
        if shortest:
            return {"algorithm": "shortest_path",
                    "weighted_edges": [list(edge) for edge in shortest.weighted_edges],
                    "start": shortest.start, "target_vertex": shortest.target,
                    "path_method": "floyd" if _topic_from_message(message)["method"] in {"floyd", "floyd_each"} else "dijkstra",
                    "directed": shortest.directed}
        bfs_draw = (bfs_drawing_check_from_message(message + (" BFS 演算" if algorithm == "bfs" else ""))
                    if algorithm in {"", "bfs"} else None)
        if bfs_draw:
            arguments = {"algorithm": "bfs",
                         "edges": [list(edge) for edge in bfs_draw.edges],
                         "start": bfs_draw.start}
            if bfs_draw.late_marking:
                arguments["comparison"] = "late_marking"
            return arguments
        return None

    async def _explicit_drawing_decision(self, turn, state: RuntimeGraphState,
                                         message: str) -> RuntimeGraphState | None:
        queue_check = circular_queue_check_from_message(message)
        if queue_check:
            if queue_check.checkpoint is not None or queue_check.old_capacity is not None:
                return self._finish_circular_queue(state, queue_check)
            arguments = self._explicit_arguments(message)
            if arguments:
                state = {**state, "explicit_command": True}
                return await self._decision_state(turn, state, self._tool_decision(
                    "simulate_example", arguments, state))
        review = checkpoint_review_from_message(message)
        if review is not None:
            return self._finish_checkpoint_review(state, review)
        arguments = self._explicit_arguments(message)
        if arguments:
            state = {**state, "explicit_command": True}
            return await self._decision_state(turn, state, self._tool_decision(
                "simulate_example", arguments, state))
        return None

    async def _diagnose_turn(self, turn, state: RuntimeGraphState,
                             message: str) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        section_uid = str((state.get("task_context") or {}).get("section_uid") or "") or (
            teaching.goal.scope[5:] if teaching.goal.scope.startswith("node:") else "")
        facts: list[str] = []
        hypotheses: list[str] = []
        unknowns: list[str] = []
        data: dict[str, Any] = {"facts": facts, "hypotheses": hypotheses, "unknowns": unknowns}
        if section_uid:
            try:
                from app.schemas.learning_section import DiagnoseSectionRequest
                from app.services.learning_section_service import LearningSectionService

                report = await LearningSectionService().diagnose(
                    self.db, int(state["student_id"]),
                    DiagnoseSectionRequest(course_id=int(state["course_id"]),
                                           section_uid=section_uid, limit=5),
                )
                payload = report.model_dump(mode="json")
                facts.append(f"小节：{payload.get('section_name') or section_uid}；状态：{payload.get('status') or '未知'}。")
                facts.append(f"最近错题 {len(payload.get('recent_errors') or [])} 条；"
                             f"卡点 {len(payload.get('stuck_points') or [])} 条；"
                             f"错题共性 {len(payload.get('mistake_patterns') or [])} 条。")
                hypotheses.extend(
                    str(item.get("description") or item.get("pattern") or "")[:160]
                    for item in (payload.get("mistake_patterns") or [])[:3]
                    if item.get("description") or item.get("pattern"))
                unknowns.append("是否真正掌握仍需独立验证；本诊断不写掌握度。")
                data["section_name"] = payload.get("section_name")
            except Exception as exc:
                unknowns.append(f"小节证据读取失败：{str(exc)[:120]}")
        else:
            try:
                from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService

                snapshot = await LearningEvidenceSnapshotService().build(
                    self.db, int(state["student_id"]), int(state["course_id"]))
                payload = snapshot.model_dump(mode="json")
                for item in (payload.get("facts") or [])[:5]:
                    facts.append(str(item.get("detail") or item.get("text") or item.get("kind") or "")[:160])
                for item in (payload.get("hypotheses") or [])[:5]:
                    hypotheses.append(str(item.get("detail") or item.get("claim") or item.get("kind") or "")[:160])
                for item in (payload.get("unknowns") or [])[:5]:
                    unknowns.append(str(item.get("detail") or item.get("text") or item.get("kind") or "")[:160])
                data["section_name"] = "整课"
            except Exception as exc:
                unknowns.append(f"学情证据暂不可用：{str(exc)[:120]}")
        text_lines = ["诊断（只读，不写掌握度）"]
        text_lines += [f"事实：{item}" for item in facts[:5]] or ["事实：暂时没有可核验的本人证据。"]
        text_lines += [f"暂定假设：{item}" for item in hypotheses[:4]]
        text_lines += [f"未知：{item}" for item in unknowns[:4]]
        text_lines.append("下一步：先做一道独立验证或补先修，再根据结果更新判断。")
        return self._finish_with_artifact(state, "\n".join(text_lines), "diagnosis_report", data)

    async def _plan_turn(self, turn, state: RuntimeGraphState,
                         message: str) -> RuntimeGraphState:
        teaching = TeachingState.model_validate(state["teaching"])
        goal = (message or teaching.goal.text).strip()
        if not goal:
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify", rationale="规划需要先知道学习目标。",
                expected_observation="学生给出想学的小节/章节/整门课。",
                wait=WaitDirective(
                    kind="clarification", prompt="你想学哪一节、哪一章，还是先做整门课规划？",
                    expected_fields=["goal"], allow_free_text=True,
                    options=[
                        {"id": "tutor", "label": "先讲清楚目标", "description": "让助手先解释可选范围"},
                        {"id": "practice", "label": "直接练一道（推荐）", "recommended": True,
                         "description": "不知道学什么时，先做题找薄弱点"},
                    ],
                    binding={"capability": "plan"},
                ),
            ))
        try:
            from app.schemas.learning_target import ResolveTarget
            from app.services.learning_target_service import LearningTargetService

            resolution = await LearningTargetService().resolve(
                self.db, int(state["student_id"]),
                ResolveTarget(course_id=int(state["course_id"]), goal=goal[:400]),
            )
            candidates = [
                {"section_uid": item.section_uid, "section_name": item.section_name,
                 "node_uid": getattr(item, "node_uid", None)}
                for item in (getattr(resolution, "candidates", []) or [])[:5]
                if getattr(item, "section_uid", None)
            ]
        except Exception as exc:
            candidates = []
            error = str(exc)[:120]
        else:
            error = ""
        if not candidates:
            text = "还没有匹配到明确的小节目标。" + (f"（{error}）" if error else "") \
                + " 请补充章节/小节名，或先做一次练习让系统观察薄弱点。"
            return self._finish_with_artifact(state, text, "plan_draft",
                                              {"candidates": [], "goal": goal})
        lines = [f"目标草案：{goal}", "可选小节："]
        lines += [f"{index}. {item['section_name']}" for index, item in enumerate(candidates, 1)]
        lines.append("确认目标后会走原目标会话/路线流程；本回合不会创建任务。")
        return self._finish_with_artifact(state, "\n".join(lines), "plan_draft",
                                          {"goal": goal, "candidates": candidates,
                                           "creates_task": False})

    async def _review_turn(self, turn, state: RuntimeGraphState,
                           message: str) -> RuntimeGraphState:
        try:
            from app.services.consolidation_service import ReviewService

            due = await ReviewService().due_items(int(state["student_id"]), self.db, 10)
        except Exception as exc:
            return self._finish_with_artifact(
                state, f"复习队列暂不可用：{str(exc)[:120]}", "review_card",
                {"items": [], "error": str(exc)[:120]})
        items = list(due.get("items") or []) if isinstance(due, dict) else []
        if not items:
            return self._finish_with_artifact(
                state, "今天没有到期复习项。可以继续当前任务，或让我出一道新题。",
                "review_card", {"items": [], "due": 0})
        lines = [f"今天有 {len(items)} 个到期复习项："]
        public_items = []
        for index, item in enumerate(items[:8], 1):
            title = str(item.get("concept") or item.get("question") or item.get("kg_node_name") or "复习项")
            lines.append(f"{index}. {title}")
            public_items.append({"item_id": item.get("item_id") or item.get("id"),
                                 "title": title, "due_date": item.get("due_date")})
        lines.append("选择一项后我再读取题面/答案；作答前不会展示答案。")
        return self._finish_with_artifact(state, "\n".join(lines), "review_card",
                                          {"items": public_items, "due": len(items)})

    def _task_chat(self, turn, state: RuntimeGraphState) -> RuntimeGraphState:
        context = dict(state.get("task_context") or {})
        text = (
            f"当前任务是「{context.get('goal') or '学习任务'}」。"
            "开始/暂停/继续/结束/换题/提交必须使用正式操作按钮；"
            "普通聊天不会写任务、作答或掌握度。"
        )
        return self._finish_with_artifact(state, text, "teaching_response",
                                          {"run_id": context.get("run_id"),
                                           "status": context.get("status")})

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

    async def _personalization_enabled(self, student: int) -> bool:
        preference = await self.db.get(UserPreference, student)
        return not (preference is not None and preference.personalization is False)

    async def _personalization_context(self, state: RuntimeGraphState, enabled: bool) -> dict[str, Any] | None:
        """每回合只构建一次学生卡；失败降级为空，不阻断教学。"""
        if "personalization_context" in state:
            return state.get("personalization_context")
        if not enabled:
            state["personalization_context"] = None
            return None
        try:
            from app.services.learning_learner_state import (
                LearningLearnerStateService,
                compact_learner_state,
            )
            snapshot = await LearningLearnerStateService().build(
                self.db, int(state["student_id"]), int(state["course_id"]),
            )
            card = compact_learner_state(snapshot) if snapshot.personalization_enabled else None
        except Exception:
            card = None
        state["personalization_context"] = card
        return card

    async def _record_scaffold(self, turn, state: RuntimeGraphState, *, outcome: str,
                               evidence_ref: str = "", persist: bool = True, observed_rung: int | None = None) -> None:
        """记录一次提示阶梯结果；只改教学状态，不影响判分和账本。"""
        teaching = TeachingState.model_validate(state["teaching"])
        independent = await self._independent_check(int(state["student_id"]), int(state["course_id"]), state=state)
        attempt = apply_outcome(
            teaching, outcome=outcome, evidence_ref=evidence_ref,
            independent_check=independent, turn_id=turn.id, observed_rung=observed_rung,
        )
        state["teaching"] = dump_state(teaching)
        if persist:
            if attempt is not None:
                await LearningStrategyAttemptService().record(
                    self.db, int(state["student_id"]), int(state["course_id"]), teaching, attempt,
                )
            await self._save_teaching(turn, state, event={
                "kind": "scaffold_updated", "outcome": outcome,
                "hint_rung": teaching.hint_rung, "scaffold_level": teaching.scaffold_level,
                "last_take_up": teaching.last_take_up,
            })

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
        finalize_only = (remaining["model_calls"] <= 1 and not generic_demo) or bool(focus)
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
        )
        if focus:
            payload["available_actions"] = []
            payload["available_experts"] = []
        elif generic_demo:
            payload["available_actions"] = [
                item for item in payload["available_actions"] if item["name"] == "demonstrate_process"
            ]
            payload["available_experts"] = []
        if payload["context_budget"].get("fits") is False:
            if focus:
                return await self._reading_fallback(state, focus)
            return await self._partial_finish(turn, state, "当前题面与必要约束超出上下文预算")
        self._bump(state, "model_calls")
        completed = "\n\n".join(state.get("partial_replies") or [])
        await self._event(turn, "model_started", {"retry": bool(model_attempts), "completed_text": completed[:8000]})
        started = time.monotonic()
        try:
            if (isinstance(self.coordinator, TeachingStepClient) and capability == "tutor"
                    and turn.conversation_id.startswith("chat-") and not state.get("task_context")
                    and not (independent_check or state.get("hints_only") or material_source
                             or _HINT_REQUEST.search(message) or allow_open_review or critical_path_intro
                             or model_attempts)):
                decision, usage = await self._stream_student_reply(
                    turn, state, payload, teaching, message, completed, section_uid, finalize_only,
                )
            else:
                decision, usage = await self.coordinator.decide(student_id=int(state["student_id"]), payload=payload)
        except CoordinatorError as exc:
            if focus:
                return await self._reading_fallback(state, focus)
            if exc.code == "MODEL_UNAVAILABLE":
                # 瞬时 5xx/超时只重试一次；预算不足或收尾调用保持失败，避免无限重试。
                if (not finalize_only and model_attempts < 1
                        and self._remaining(state)["model_calls"] > 0):
                    await asyncio.sleep(0.5)
                    return await self._coordinator_decision(
                        turn, state, model_attempts=model_attempts + 1)
                if state.get("current_action") and (state.get("artifacts") or state.get("partial_replies")):
                    return await self._partial_finish(turn, state, "当前步骤暂不可用")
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
        if (critical_path_intro and decision.kind in {"respond", "finish"}
                and re.search(r"(?:AOV\s*[/／、或]\s*AOE|AOE\s*[/／、或]\s*AOV)\s*网", decision.reply or "", re.I)):
            decision = decision.model_copy(update={"reply": _CRITICAL_PATH_GUIDE, "artifact": None})
        if generic_demo and decision.kind == "wait" and decision.wait:
            decision.wait.binding["process_demo"] = True
        if (decision.kind == "tool" and decision.action is not None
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
            validate_decision(
                normalize_decision(decision), state=teaching, message=message,
                available_tool_names=allowed_tools,
                remaining=self._remaining(state),
                independent_check=independent_check or bool(state.get("hints_only")),
                section_uid=section_uid,
                finalize_only=finalize_only,
            )
        except CoordinatorError as exc:
            if focus:
                return await self._reading_fallback(state, focus)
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
                    )
                except ValueError:
                    return
                authorized = True
            await self._ensure_not_cancelled(turn, int(state.get("generation", 0)))
            text = "\n\n".join(part for part in (completed, sanitize_assistant_reply(prefix)) if part)
            await self._event(turn, "text_preview", {"text": text[:8000]})
            published, last_publish = prefix, now

        return await self.coordinator.decide_streaming(
            student_id=int(state["student_id"]), payload=payload, on_chunk=publish,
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
        })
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
        return {**state, "phase": "decided", "decision": {
            "kind": "finish", "text": text,
            "artifact_type": artifact.type if artifact else
            ("teaching_response" if decision.kind in ("respond", "refuse") else "teaching_finish"),
            "artifact_status": "draft", "artifact": result_artifact,
        }}

    # ------------------------------------------------------------------ 工具/专家

    async def node_tool(self, state: RuntimeGraphState) -> RuntimeGraphState:
        decision = state.get("decision") or {}
        result = await super().node_tool(state)
        if decision.get("name") and (result.get("tool_result") is not None or result.get("tool_error")):
            fingerprint = _hash({"name": decision["name"], "arguments": decision.get("arguments") or {}})
            result["tool_history"] = list(dict.fromkeys([*state.get("tool_history", []), fingerprint]))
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
        if name == "simulate_example" and data.get("algorithm"):
            teaching.example_arguments = {
                key: value for key, value in arguments.items()
                if key not in {"prediction", "mode", "challenge", "comparison"}
            }
            if arguments.get("mode", "demonstrate") == "demonstrate" and state.get("artifact"):
                state["artifact"]["data"]["parameters"] = interactive.public_parameters(arguments)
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

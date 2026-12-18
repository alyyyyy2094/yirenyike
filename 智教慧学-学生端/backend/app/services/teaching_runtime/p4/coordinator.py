"""P4 协调者单步决策：构建最小输入、委托 agents、校验结构化结果。"""
from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.config import settings
from app.services.planning_client import PlanningClient
from app.services.teaching_runtime.p4.decisions import (
    DECISION_VERSION,
    ExpertSelection,
    TeachingDecision,
)
from app.services.teaching_runtime.p4.state import TeachingState, model_state
from app.services.teaching_runtime.p4.strategies import (
    EXPERT_CATALOG,
    available_actions,
    available_experts,
    recommend_scaffold,
    validate_strategy,
)
from app.services.teaching_runtime.capabilities import get_capability, tools_for

from app.services.teaching_runtime.release_gate import detect_answer_leak


_JSON_STRING_PREFIX = re.compile(r'(?:[^"\\\x00-\x1F]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*')


def student_reply_prefix(document: str) -> tuple[dict[str, Any], str] | None:
    """只读取 JSON 顶层 reply 的完整字符，其他字段永远不会进入学生正文。"""
    raw = document.lstrip()
    if not raw.startswith("{"):
        return None
    decoder = json.JSONDecoder()
    fields: dict[str, Any] = {}
    try:
        while raw[:1] in ("{", ","):
            raw = raw[1:].lstrip()
            key, end = decoder.raw_decode(raw)
            if not isinstance(key, str) or key in fields:
                return None
            raw = raw[end:].lstrip()
            if not raw.startswith(":"):
                return None
            raw = raw[1:].lstrip()
            if key == "reply":
                if fields.get("kind") not in {"respond", "finish"} or not raw.startswith('"'):
                    return None
                match = _JSON_STRING_PREFIX.match(raw, 1)
                if match is None:
                    return None
                text = json.loads('"' + match[0] + '"')
                # 截断位置可能落在 Unicode 代理项中间。
                return fields, text.encode("utf-8", errors="ignore").decode("utf-8")
            value, end = decoder.raw_decode(raw)
            fields[key] = value
            raw = raw[end:].lstrip()
    except (ValueError, RecursionError):
        return None
    return None


class CoordinatorError(ValueError):
    def __init__(self, message: str, code: str = "MODEL_OUTPUT_INVALID"):
        super().__init__(message)
        self.code = code


def build_step_input(
    *,
    state: TeachingState,
    message: str,
    last_observation: dict[str, Any] | None,
    student_id: int,
    course_id: int,
    section_uid: str | None,
    independent_check: bool,
    remaining: dict[str, int],
    repair_error: str | None = None,
    personalization_enabled: bool = True,
    personalization_context: dict[str, Any] | None = None,
    finalize_only: bool = False,
    capability: str = "tutor",
    hints_only: bool = False,
    has_material: bool = False,
    allow_open_review: bool = False,
    allowed_action_names: set[str] | None = None,
    allow_experts: bool = True,
    turn_context: dict[str, Any] | None = None,
    knowledge_pack: dict[str, Any] | None = None,
) -> dict[str, Any]:
    allowed_tools = set(tools_for(capability, independent=independent_check))
    if not has_material:
        allowed_tools.discard("verify_material_quotes")
    if not allow_open_review:
        allowed_tools.discard("review_open_answer")
    if hints_only:
        allowed_tools.difference_update({"simulate_example", "demonstrate_method", "demonstrate_process", "analyze_quantitative"})
    if allowed_action_names is not None:
        allowed_tools.intersection_update(allowed_action_names)
    capability_spec = get_capability(capability)
    payload: dict[str, Any] = {
        "schema_version": DECISION_VERSION,
        "role": "coordinator",
        "student_id": str(student_id),
        "course_id": course_id,
        "section_uid": section_uid,
        "capability": capability_spec.id,
        "capability_label": capability_spec.label,
        "message": message[:4000],
        "last_observation": last_observation or {},
        "teaching_state": model_state(state),
        "available_actions": [
            item for item in available_actions()
            if item["name"] in allowed_tools
            and (section_uid or item["name"] not in {"read_learning_evidence", "read_visible_source"})
        ],
        "available_experts": available_experts() if allow_experts else [],
        "budget": {
            "model_calls_left": max(0, remaining.get("model_calls", 0)),
            "expert_calls_left": max(0, remaining.get("expert_calls", 0)),
            "tool_calls_left": max(0, remaining.get("tool_calls", 0)),
            "steps_left": max(0, remaining.get("steps", 0)),
        },
        **({"personalization_context": personalization_context}
           if personalization_context else {}),
        "teaching_policy": recommend_scaffold(
            current_strategy=state.strategy.intent,
            hint_rung=state.hint_rung,
            independent_check=independent_check,
            learner_card=personalization_context,
            strategy_attempts=state.strategy_attempts,
        ),
        "permissions": {
            "independent_check": bool(independent_check),
            "answer_permission": "hints_only" if (
                independent_check or hints_only or capability_spec.answer_policy != "full") else "material_only",
            "personalization": bool(personalization_enabled),
            # 最后一次协调者调用必须收尾，避免预算耗尽后只剩“只读边界”。
            "finalize_only": bool(finalize_only),
            "capability": capability_spec.id,
            "answer_policy": capability_spec.answer_policy,
        },
    }
    if repair_error:
        payload["repair_error"] = repair_error[:500]
    if knowledge_pack is not None:
        payload["knowledge_pack"] = knowledge_pack
    if turn_context:
        from app.services.teaching_runtime.p4.turn_context import add_tool_outcomes, bound_turn_context
        add_tool_outcomes(turn_context, payload["available_actions"] if not finalize_only else [])
        payload["turn_context"] = bound_turn_context(turn_context)
    # 统一上下文预算：超限时按字段优先级裁剪，不改变业务事实。
    from app.core.config import settings
    from app.services.teaching_runtime.context_budget import compile_context
    compiled = compile_context(payload, max_tokens=settings.TEACHING_RUNTIME_CONTEXT_TOKENS)
    compiled.payload["context_budget"] = compiled.manifest
    return compiled.payload


class TeachingStepClient:
    """委托 agents `/teaching/step`；不在 backend 持有模型 Key。"""

    def __init__(self, client: PlanningClient | None = None):
        self.client = client or PlanningClient()

    async def decide(self, *, student_id: int, payload: dict[str, Any],
                     timeout: float | None = None) -> tuple[TeachingDecision, dict[str, Any]]:
        return await self._decide(self.client.teaching_step(student_id, payload), timeout=timeout)

    async def decide_streaming(self, *, student_id: int, payload: dict[str, Any],
                               on_chunk: Callable[[str], Awaitable[None]],
                               timeout: float | None = None) -> tuple[TeachingDecision, dict[str, Any]]:
        return await self._decide(self.client.teaching_step(student_id, payload, on_chunk=on_chunk), timeout=timeout)

    async def _decide(self, request: Awaitable[dict], *, timeout: float | None = None) -> tuple[TeachingDecision, dict[str, Any]]:
        try:
            configured = timeout if timeout is not None else settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS
            raw = await asyncio.wait_for(
                request,
                timeout=max(0.1, min(float(configured), settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS)),
            )
        except TimeoutError as exc:
            raise CoordinatorError("协调者调用超时", "MODEL_UNAVAILABLE") from exc
        except Exception as exc:
            from fastapi import HTTPException

            if isinstance(exc, HTTPException):
                code = "MODEL_UNAVAILABLE" if exc.status_code >= 500 else "MODEL_OUTPUT_INVALID"
                raise CoordinatorError(str(exc.detail)[:300], code) from exc
            raise
        if not isinstance(raw, dict):
            raise CoordinatorError("协调者未返回结构化结果")
        decision = raw.get("decision")
        if not isinstance(decision, dict):
            raise CoordinatorError("协调者结果缺少 decision")
        try:
            parsed = TeachingDecision.model_validate(decision)
        except Exception as exc:
            raise CoordinatorError(f"协调者决策不符合 Schema：{str(exc)[:300]}") from exc
        usage = {
            "prompt_tokens": raw.get("prompt_tokens"),
            "completion_tokens": raw.get("completion_tokens"),
        }
        return parsed, usage


def normalize_decision(decision: TeachingDecision) -> TeachingDecision:
    """把明显的策略标签与动作对齐；不改变工具、专家和权限。"""
    if decision.kind == "tool" and decision.action is not None:
        name = decision.action.name
        if name in {"verify_material_quotes", "review_open_answer", "demonstrate_process"}:
            decision.strategy = "explain"
        elif name == "analyze_quantitative":
            decision.strategy = "recalculate"
        elif name in {"simulate_example", "compare_trace"} and decision.strategy not in ("predict", "recalculate", "contrast"):
            decision.strategy = "recalculate"
        elif name in {"read_learning_evidence", "read_visible_source", "find_reference"} and decision.strategy not in ("explain", "predict", "prerequisite"):
            decision.strategy = "explain"
        elif name == "find_exercise" and decision.strategy not in ("practice", "verify"):
            decision.strategy = "practice"
    elif decision.kind == "expert" and decision.expert is not None:
        if decision.expert.role == "diagnosis" and decision.strategy in ("clarify", "verify"):
            decision.strategy = "prerequisite"
        elif decision.expert.role == "tutoring" and decision.strategy in ("clarify", "verify"):
            decision.strategy = "explain"
        elif decision.expert.role == "planning" and decision.strategy == "clarify":
            decision.strategy = "verify"
    return decision


_ASK_COMPLETE = re.compile(
    r"写出|给出|列出|写下|完整|全过程|每次|比较序列|直到找到|逐步|一步步|过程"
)
_ALLOW_PREDICTION = re.compile(r"先别|别告诉|不要告诉|让我自己|我想自己|先猜|预测|猜一下|别急着")


def _asks_for_complete_answer(message: str) -> bool:
    text = re.sub(r"\s+", "", message or "")
    return bool(_ASK_COMPLETE.search(text)) and not bool(_ALLOW_PREDICTION.search(text))


def _pack_evidence_ids(pack: dict[str, Any] | None) -> set[str]:
    if not isinstance(pack, dict) or pack.get("status") != "ok":
        return set()
    return {
        str(item.get("id"))
        for item in (pack.get("evidence_refs") or [])
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }


def _unregistered_counterpart(pack: dict[str, Any] | None, message: str) -> bool:
    if not isinstance(pack, dict) or pack.get("status") != "ok":
        return False
    counterparts = [item for item in (pack.get("counterparts") or []) if isinstance(item, dict)]
    if not counterparts:
        return False
    mentioned = [
        item for item in counterparts
        if str(item.get("node_name") or "").strip() and str(item.get("node_name")) in (message or "")
    ]
    target = mentioned or counterparts
    # 只要提问涉及的对照节点全都没有登记关系，就不能标 graph_verified。
    return bool(target) and all(not item.get("relation") for item in target)


def _validate_personal_claims(
    decision: TeachingDecision, pack: dict[str, Any] | None,
) -> None:
    """个人资料引用边界：无资料不提及，引用片段只能来自本人已确认资料。"""
    reply = decision.reply or ""
    mentions_personal = any(word in reply for word in ("你的资料", "你的笔记", "你的个人资料"))
    mentions_wrong = "你的错题" in reply
    if not mentions_personal and not mentions_wrong:
        return
    personal = (pack or {}).get("personal") if isinstance(pack, dict) else None
    status = str((personal or {}).get("status") or "none") if isinstance(personal, dict) else "none"
    if status != "ok":
        raise CoordinatorError(
            "PERSONAL: 当前没有可用的本人已确认资料/错题记录，不能声称引用“你的资料/笔记/错题”"
        )
    attachments = [item for item in (personal.get("attachments") or []) if isinstance(item, dict)]
    wrong_nodes = [item for item in (personal.get("wrong_nodes") or []) if isinstance(item, dict)]
    if mentions_personal:
        if not attachments:
            raise CoordinatorError("PERSONAL: 当前没有已确认挂接的个人资料片段，不能声称引用你的资料")
        allowed_quotes = [
            str(item.get("quote") or "") for item in attachments if str(item.get("quote") or "")
        ]
        allowed_quotes.extend(
            str(item.get("quote") or "")
            for item in ((pack or {}).get("evidence_refs") or [])
            if isinstance(item, dict) and str(item.get("quote") or "")
        )
        if not any(quote and (quote in reply or quote[:16] in reply) for quote in allowed_quotes[:len(attachments)]):
            raise CoordinatorError("PERSONAL: 引用个人资料时必须逐字引用 personal.attachments[].quote")
        for match in re.finditer(r"你的(?:资料|笔记|个人资料)[^。\n]{0,100}", reply):
            for quoted in re.findall(r"[“\"「『]([^”\"」』]{2,})[”\"」』]", match.group(0)):
                if not any(
                    quoted in quote or quote in quoted
                    for quote in allowed_quotes if quote
                ):
                    raise CoordinatorError("PERSONAL: 个人资料引文与 personal.attachments 中的原文不一致")
    if mentions_wrong and not wrong_nodes:
        raise CoordinatorError("PERSONAL: 当前没有本人真实错题统计，不能声称你的错题记录")


def _validate_answer_basis(
    decision: TeachingDecision, pack: dict[str, Any] | None, message: str = "",
) -> None:
    """对比/解释/先修回答的结构化依据声明硬校验。"""
    pack_ok = isinstance(pack, dict) and pack.get("status") == "ok"
    pack_refs = _pack_evidence_ids(pack)
    required = (
        pack_ok
        and decision.kind in {"respond", "finish"}
        and decision.strategy in {"contrast", "explain", "prerequisite"}
    )
    basis = decision.answer_basis
    if basis is None:
        if required:
            raise CoordinatorError(
                "ANSWER_BASIS: 需要 answer_basis 声明回答依据（graph_verified / "
                "unregistered_relation_general_knowledge / no_basis）"
            )
        return
    if basis.mode == "graph_verified":
        if not pack_ok:
            # 无图谱降级时不允许假装图谱有据。
            raise CoordinatorError("ANSWER_BASIS: 小包不可用时不能声明 graph_verified")
        if not (set(decision.evidence_refs) & pack_refs):
            raise CoordinatorError(
                "ANSWER_BASIS: graph_verified 必须引用 knowledge_pack.evidence_refs 中存在的证据 ID"
            )
        if _unregistered_counterpart(pack, message):
            raise CoordinatorError(
                "ANSWER_BASIS: 当前提问的 counterpart 在图上没有登记关系，"
                "应改用 unregistered_relation_general_knowledge 并说明“图谱未登记”"
            )
        return
    if basis.mode == "unregistered_relation_general_knowledge":
        if "图谱未登记" not in (decision.reply or ""):
            raise CoordinatorError(
                "ANSWER_BASIS: 通用知识回答必须包含“图谱未登记”字样"
            )
        if pack_ok and any(
            isinstance(item, dict) and item.get("relation")
            and item.get("evidence_status") == "quoted"
            and (not (message or "") or str(item.get("node_name") or "") in (message or ""))
            for item in (pack.get("counterparts") or [])
        ):
            raise CoordinatorError(
                "ANSWER_BASIS: 图上已登记该关系且有原句，应改用 graph_verified"
            )
        return
    if basis.mode == "no_basis":
        if decision.kind not in {"refuse", "wait"} and decision.strategy != "clarify":
            safe_text = decision.reply or ""
            if not any(word in safe_text for word in (
                "无法确认", "没有依据", "暂无依据", "图谱未登记", "缺少依据",
            )):
                raise CoordinatorError(
                    "ANSWER_BASIS: no_basis 只能用于拒绝、澄清或明确说明暂无依据"
                )


def validate_decision(
    decision: TeachingDecision,
    *,
    state: TeachingState,
    message: str,
    available_tool_names: set[str],
    remaining: dict[str, int],
    independent_check: bool,
    section_uid: str | None = None,
    finalize_only: bool = False,
    knowledge_pack: dict[str, Any] | None = None,
    answer_basis_message: str | None = None,
) -> None:
    """所有模型输出在此收口；不通过就不执行、不写教学状态。"""
    try:
        validate_strategy(decision, evidence_count=len(state.evidence))
    except ValueError as exc:
        # 策略/动作不匹配属于模型输出问题，应走修复重试或兜底，而不是 INTERNAL。
        raise CoordinatorError(str(exc)[:300]) from exc
    if finalize_only and decision.kind not in ("finish", "respond", "refuse"):
        raise CoordinatorError("最后一次协调者调用只能收尾，不能继续调用工具、专家或等待")
    evidence_ids = {item.id for item in state.evidence} | _pack_evidence_ids(knowledge_pack)
    if any(ref not in evidence_ids for ref in decision.evidence_refs):
        raise CoordinatorError("决策引用了当前状态中不存在的证据")
    hypothesis_ids = {item.id for item in state.hypotheses}
    for update in decision.hypothesis_updates:
        if update.hypothesis_id not in hypothesis_ids and not update.claim:
            raise CoordinatorError("假设更新引用了不存在的假设且没有 claim")
        if any(ref not in evidence_ids for ref in update.evidence_refs):
            raise CoordinatorError("假设更新引用了不存在的证据")
    if decision.condition_update is not None:
        update = decision.condition_update
        if not update.source_quote.strip() or update.source_quote not in message:
            raise CoordinatorError("条件更正的引文没有逐字出现在本轮消息中")
    if decision.kind == "tool":
        action = decision.action
        if action is None or action.name not in available_tool_names:
            raise CoordinatorError("工具不在本轮授权范围")
        if action.name in {"read_learning_evidence", "read_visible_source"} and not section_uid:
            raise CoordinatorError("当前没有已确定的小节范围，请先澄清目标")
        if remaining.get("tool_calls", 0) <= 0:
            raise CoordinatorError("工具预算已用完", "BUDGET_EXHAUSTED")
    if decision.kind == "expert":
        expert = decision.expert
        if expert is None:
            raise CoordinatorError("专家决策缺少专家选择")
        spec = EXPERT_CATALOG.get(expert.role)
        if spec is None or expert.purpose not in spec.get("purposes", []):
            raise CoordinatorError("专家角色或用途不在本轮授权范围")
        if remaining.get("expert_calls", 0) <= 0:
            raise CoordinatorError("专家预算已用完", "BUDGET_EXHAUSTED")
        if any(ref not in evidence_ids and not ref.startswith(("attempt:", "section:", "goal:"))
               for ref in expert.input_refs):
            raise CoordinatorError("专家输入引用了未授权证据")
    if decision.kind in ("respond", "propose", "finish", "refuse"):
        text = decision.reply
        if independent_check and detect_answer_leak(text):
            raise CoordinatorError("独立验证期间不能直接给出答案", "INDEPENDENT_CHECK_PROTECTED")
    if decision.kind == "wait":
        if not decision.wait or not decision.wait.prompt.strip():
            raise CoordinatorError("等待决策缺少明确问题")
        if (decision.wait.kind == "learner_answer" and decision.strategy == "predict"
                and _asks_for_complete_answer(message)):
            raise CoordinatorError("学生要求完整过程时不能只等待预测；请直接解释/演算或收尾")
    if remaining.get("steps", 0) <= 0:
        raise CoordinatorError("回合步数已用完", "BUDGET_EXHAUSTED")
    _validate_answer_basis(
        decision, knowledge_pack,
        answer_basis_message if answer_basis_message is not None else message,
    )
    if decision.kind in ("respond", "finish", "refuse", "propose"):
        _validate_personal_claims(decision, knowledge_pack)


def expert_selection(decision: TeachingDecision) -> ExpertSelection | None:
    return decision.expert if decision.kind == "expert" else None


def make_repair_error(exc: Exception) -> str:
    return str(exc)[:500]

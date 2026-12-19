"""互动图示生成服务：权限、开关、上限、幂等、Agent 调用、保存与重投影。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.unit_of_work import checkpoint_or_commit
from app.models.teaching_runtime import LearningConversation, LearningTurn
from app.schemas.generated_visual import GenerateRuntimeVisualRequest, RuntimeVisualGenerationResult
from app.services.generated_visuals import (
    is_text_only,
    public_authoritative_data,
    validate_canvas_contract,
    validate_generated,
    validate_plan,
    validate_steps_plan,
    visual_expectation,
)
from app.services.learning_tool_registry import guard_independent
from app.services.planning_client import PlanningClient
from app.services.teaching_runtime.lesson import project_lesson
from app.services.teaching_runtime.rollout import runtime_version_for_turn
from app.services.teaching_runtime.p4 import build_teaching_runtime

logger = logging.getLogger(__name__)


def _log(event: str, **fields) -> None:
    logger.info("generated_visual %s %s", event, json.dumps(fields, ensure_ascii=False, sort_keys=True))


def _skipped(reason: str) -> RuntimeVisualGenerationResult:
    return RuntimeVisualGenerationResult(status="skipped", reason=reason)


def _tokens(payload: Any) -> tuple[int, int]:
    usage = payload.get("usage") if isinstance(payload, dict) else None
    if not isinstance(usage, dict):
        return 0, 0
    prompt = usage.get("prompt_tokens", 0)
    completion = usage.get("completion_tokens", 0)
    p = prompt if isinstance(prompt, int) and prompt >= 0 else 0
    c = completion if isinstance(completion, int) and completion >= 0 else 0
    return p, c


async def _owned_turn(db: AsyncSession, student: int, turn_id: str) -> LearningTurn:
    turn = (await db.execute(select(LearningTurn).where(
        LearningTurn.id == turn_id,
        LearningTurn.stu_id == student,
        LearningTurn.deleted_at.is_(None),
    ))).scalars().first()
    if turn is None:
        raise HTTPException(404, "回合不存在或不可访问")
    if turn.conversation_id.startswith("chat-"):
        conversation = (await db.execute(select(LearningConversation).where(
            LearningConversation.id == turn.conversation_id,
            LearningConversation.stu_id == student,
        ))).scalars().first()
        if conversation is None or conversation.archived_at is not None:
            raise HTTPException(404, "对话不存在或已归档")
    return turn


async def _independent_guard(db: AsyncSession, student: int, turn: LearningTurn) -> bool:
    course_id = (turn.input or {}).get("course_id")
    if not isinstance(course_id, int):
        return False
    try:
        await guard_independent(db, student, course_id)
    except HTTPException as exc:
        if exc.status_code == 409:
            return True
        raise
    return False


def _existing_kinds(result: dict[str, Any]) -> list[dict[str, str]]:
    kinds: list[dict[str, str]] = []
    for artifact in result.get("artifacts") or []:
        if not isinstance(artifact, dict):
            continue
        kind = str(artifact.get("type") or "")
        data = artifact.get("data") if isinstance(artifact.get("data"), dict) else {}
        title = str(data.get("title") or "").strip()[:80]
        if kind or title:
            kinds.append({"type": kind, "title": title})
    return kinds[:12]


async def _snapshot(db: AsyncSession, student: int, turn_id: str):
    turn = await db.get(LearningTurn, turn_id)
    runtime = build_teaching_runtime(db, runtime_version=runtime_version_for_turn(turn))
    return await runtime.snapshot(student, turn_id)


async def generate_visual(
    db: AsyncSession,
    student: int,
    turn_id: str,
    request: GenerateRuntimeVisualRequest,
    *,
    client: PlanningClient | None = None,
) -> RuntimeVisualGenerationResult:
    started_at = time.perf_counter()
    turn = await _owned_turn(db, student, turn_id)
    result = dict(turn.result or {})
    mode = request.mode
    effective_mode = mode
    prompt_tokens = 0
    completion_tokens = 0

    def skip(reason: str) -> RuntimeVisualGenerationResult:
        _log("skipped", turn_id=turn_id, mode=effective_mode, reason=reason,
             prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)
        return _skipped(reason)

    if turn.status != "finished" or not result:
        return skip("turn_not_finished")
    hints = result.get("render_hints") if isinstance(result.get("render_hints"), dict) else {}
    if hints.get("text_only") is True or is_text_only(str((turn.input or {}).get("message") or "")):
        return skip("text_only")
    if result.get("formal_effect") or result.get("error"):
        return skip("formal_or_error_turn")
    if await _independent_guard(db, student, turn):
        return skip("independent_check")

    switch = settings.TEACHING_RUNTIME_GENERATED_VISUALS
    if switch == "off":
        return skip("disabled")
    message = str((turn.input or {}).get("message") or "")
    explicit = request.mode == "explicit" or (
        request.mode == "auto" and visual_expectation(message) == "explicit"
    )
    effective_mode = "explicit" if explicit else request.mode
    if effective_mode == "auto" and not settings.TEACHING_RUNTIME_GENERATED_VISUAL_AUTO_ENABLED:
        return skip("auto_disabled")
    if switch == "shadow":
        return skip("shadow_mode")

    answer_text = str(result.get("response_text") or result.get("text") or "").strip()
    if not answer_text:
        return skip("empty_answer")
    if len(answer_text) > 8000:
        reason = "回答超过 8000 字，暂不能生成互动图" if mode == "manual" else "answer_too_long"
        return skip(reason)

    artifacts = list(result.get("artifacts") or [])
    stored_payload = result.get("generated_visual_requests")
    stored = dict(stored_payload) if isinstance(stored_payload, dict) else {}
    request_key = request.request_id or (
        f"auto:{turn_id}" if effective_mode == "auto" else f"{effective_mode}:{uuid4().hex}"
    )
    if request_key in stored:
        entry = stored.get(request_key) or {}
        artifact_id = entry.get("artifact_id") if isinstance(entry, dict) else None
        if artifact_id and any(
            isinstance(item, dict) and item.get("artifact_id") == artifact_id
            for item in artifacts
        ):
            snapshot = await _snapshot(db, student, turn_id)
            return RuntimeVisualGenerationResult(status="generated", reason="existing", snapshot=snapshot)

    generated = [
        item for item in artifacts
        if isinstance(item, dict) and item.get("type") == "generated_visual"
    ]
    if len(generated) >= settings.TEACHING_RUNTIME_GENERATED_VISUAL_MAX_PER_TURN:
        return skip("max_per_turn")
    if effective_mode == "auto":
        auto_count = sum(
            1 for item in generated
            if isinstance(item.get("data"), dict) and item["data"].get("mode") == "auto"
        )
        if auto_count >= settings.TEACHING_RUNTIME_GENERATED_VISUAL_MAX_AUTO_PER_ANSWER:
            return skip("max_auto_per_answer")

    deadline = started_at + float(settings.TEACHING_RUNTIME_GENERATED_VISUAL_TOTAL_TIMEOUT_SECONDS)
    retries_left = 1

    def remaining() -> float:
        return deadline - time.perf_counter()

    async def bounded(coro):
        left = remaining()
        if left <= 0.2:
            raise asyncio.TimeoutError()
        return await asyncio.wait_for(coro, timeout=left)

    def fallback_payload() -> dict[str, Any] | None:
        if not plan:
            return None
        steps = plan.get("steps") or []
        if not steps:
            return None
        return {
            "title": str(plan.get("title") or "互动图示")[:80],
            "steps": steps,
            "message": "互动图示生成失败，已改用文字步骤",
        }

    def failed(reason: str) -> RuntimeVisualGenerationResult:
        return RuntimeVisualGenerationResult(
            status="failed", reason=reason, fallback=fallback_payload(),
        )

    client = client or PlanningClient()
    from app.services.visual_fit import scoped_evidence
    authoritative = scoped_evidence(message, public_authoritative_data(result))
    existing_kinds = _existing_kinds(result)
    plan: dict[str, Any] | None = None
    validated: dict[str, Any] | None = None
    feedback: str | None = None
    plan_input_base: dict[str, Any] = {
        "student_id": str(student),
        "user_message": message[:4000],
        "answer_text": answer_text,
        "existing_visual_kinds": existing_kinds,
        "explicit": effective_mode == "explicit",
        "mode": effective_mode,
    }
    if authoritative:
        plan_input_base["authoritative_data"] = authoritative
    if request.selected_text:
        plan_input_base["selected_text"] = request.selected_text[:4000]

    while plan is None:
        try:
            plan_input = dict(plan_input_base)
            if feedback:
                plan_input["feedback"] = feedback[:400]
            raw_plan = await bounded(client.visual_plan(student, plan_input))
            p_tokens, c_tokens = _tokens(raw_plan)
            prompt_tokens += p_tokens
            completion_tokens += c_tokens
            candidate_plan = dict(raw_plan) if isinstance(raw_plan, dict) else {}
            if request.mode == "manual":
                override = request.anchor_quote or request.selected_text
                if override:
                    candidate_plan["anchor_quote"] = override[:4000]
            try:
                plan = validate_plan(
                    candidate_plan,
                    answer_text,
                    authoritative_data=authoritative,
                    selected_quote=request.selected_text if request.mode == "manual" else None,
                )
            except (ValueError, TypeError, KeyError) as exc:
                if retries_left > 0 and remaining() > 1:
                    retries_left -= 1
                    feedback = (str(exc) or "请按字段与规则重新输出")[:400]
                    _log("retry", turn_id=turn_id, mode=effective_mode, stage="plan", reason=feedback[:120])
                    continue
                _log("failed", turn_id=turn_id, mode=effective_mode, reason=(str(exc) or "plan invalid")[:200])
                return failed("生成结果校验失败")
        except asyncio.TimeoutError:
            _log("failed", turn_id=turn_id, mode=effective_mode, reason="timeout")
            return failed("生成超时，请重试")
        except HTTPException as exc:
            if retries_left > 0 and remaining() > 1 and "未返回有效" in str(exc.detail):
                retries_left -= 1
                feedback = "上次输出未通过校验，请严格按字段、步骤和样式规则重新输出"
                _log("retry", turn_id=turn_id, mode=effective_mode, stage="plan", reason=str(exc.detail)[:120])
                continue
            _log("failed", turn_id=turn_id, mode=effective_mode, reason=str(exc.detail)[:200])
            return failed("模型服务暂不可用")
        except (ValueError, TypeError, KeyError) as exc:
            if retries_left > 0 and remaining() > 1:
                retries_left -= 1
                feedback = "上次规划输出未通过校验，请严格按字段和规则输出"
                _log("retry", turn_id=turn_id, mode=effective_mode, stage="plan", reason=str(exc)[:120])
                continue
            _log("failed", turn_id=turn_id, mode=effective_mode, reason=str(exc)[:200])
            return failed("生成结果校验失败")

    if not plan.get("needed"):
        return skip("not_needed")
    if effective_mode == "auto" and plan.get("illustrative"):
        return skip("illustrative_not_auto")

    if plan.get("presentation") == "steps":
        try:
            validated = validate_steps_plan(
                plan,
                answer_text,
                selected_quote=request.selected_text if request.mode == "manual" else None,
                authoritative_data=authoritative,
            )
        except (ValueError, TypeError, KeyError) as exc:
            _log("failed", turn_id=turn_id, mode=effective_mode, reason=(str(exc) or "steps invalid")[:200])
            return failed("生成结果校验失败")
        if effective_mode == "auto" and validated.get("illustrative"):
            return skip("illustrative_not_auto")
    else:
        feedback = None
        while validated is None:
            try:
                generate_input: dict[str, Any] = {
                    "student_id": str(student),
                    "user_message": message[:4000],
                    "answer_text": answer_text,
                    "explicit": effective_mode == "explicit",
                    "mode": mode,
                    "plan": plan,
                }
                if authoritative:
                    generate_input["authoritative_data"] = authoritative
                if request.selected_text:
                    generate_input["selected_text"] = request.selected_text[:4000]
                if request.anchor_quote:
                    generate_input["anchor_quote"] = request.anchor_quote[:4000]
                if feedback:
                    generate_input["feedback"] = feedback[:400]
                raw_generated = await bounded(client.visual_generate(student, generate_input))
                p_tokens, c_tokens = _tokens(raw_generated)
                prompt_tokens += p_tokens
                completion_tokens += c_tokens
                payload = dict(raw_generated) if isinstance(raw_generated, dict) else {}
                if request.mode == "manual":
                    if request.anchor_quote:
                        payload["anchor_quote"] = request.anchor_quote[:4000]
                    elif request.selected_text:
                        payload["anchor_quote"] = request.selected_text[:4000]
                candidate = validate_generated(
                    payload,
                    answer_text,
                    selected_quote=request.selected_text if request.mode == "manual" else None,
                    mode=request.mode,
                    authoritative_data=authoritative,
                    max_html_bytes=settings.TEACHING_RUNTIME_GENERATED_VISUAL_MAX_HTML_BYTES,
                )
                validate_canvas_contract(candidate["html"])
                candidate["presentation"] = "canvas"
                validated = candidate
            except asyncio.TimeoutError:
                _log("failed", turn_id=turn_id, mode=effective_mode, reason="timeout")
                return failed("生成超时，请重试")
            except HTTPException as exc:
                if retries_left > 0 and remaining() > 1 and "未返回有效" in str(exc.detail):
                    retries_left -= 1
                    feedback = "上次画面输出未通过校验，请严格遵守样式和布局规则重新输出"
                    _log("retry", turn_id=turn_id, mode=effective_mode, stage="canvas", reason=str(exc.detail)[:120])
                    continue
                _log("failed", turn_id=turn_id, mode=effective_mode, reason=str(exc.detail)[:200])
                return failed("模型服务暂不可用")
            except (ValueError, TypeError, KeyError) as exc:
                if retries_left > 0 and remaining() > 1:
                    retries_left -= 1
                    feedback = (str(exc) or "上次画面未通过校验，请严格遵守样式和布局规则")[:400]
                    _log("retry", turn_id=turn_id, mode=effective_mode, stage="canvas", reason=feedback[:120])
                    continue
                _log("failed", turn_id=turn_id, mode=effective_mode, reason=str(exc)[:200])
                return failed("生成结果校验失败")
        if effective_mode == "auto" and validated.get("illustrative"):
            return skip("illustrative_not_auto")

    artifact_id = f"gv-{uuid4().hex[:20]}"
    presentation = validated.get("presentation") or "canvas"
    artifact_data: dict[str, Any] = {
        "schema_version": "generated-visual.v1",
        "title": validated["title"],
        "kind": plan.get("kind", "interaction") if plan else "interaction",
        "presentation": presentation,
        "html": validated["html"],
        "height": validated["height"],
        "default_open": effective_mode != "auto",
        "anchor_quote": validated["anchor_quote"],
        "anchor_start": validated["anchor_start"],
        "anchor_end": validated["anchor_end"],
        "parameters": validated["parameters"],
        "illustrative": validated["illustrative"],
        "request_id": request_key,
        "mode": effective_mode,
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
    }
    if presentation == "steps":
        artifact_data["steps"] = validated.get("steps") or []
    artifact = {
        "artifact_id": artifact_id,
        "type": "generated_visual",
        "version": "1.0.0",
        "status": "validated",
        "source_refs": [],
        "dependency_refs": [],
        "data": artifact_data,
    }
    artifacts.append(artifact)
    result["artifacts"] = artifacts
    request_hash = hashlib.sha256(json.dumps({
        "turn_id": turn_id,
        "mode": effective_mode,
        "request_id": request_key,
        "anchor_quote": validated["anchor_quote"],
        "title": validated["title"],
    }, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    stored[request_key] = {"request_hash": request_hash, "artifact_id": artifact_id}
    result["generated_visual_requests"] = stored
    trace = list(result.get("generated_visual_trace") or []) if isinstance(result.get("generated_visual_trace"), list) else []
    trace.append({
        "at": datetime.now(timezone.utc).isoformat(),
        "operation": "generated_visual_generated",
        "status": "done",
        "detail": f"{effective_mode}:{validated['title'][:60]}",
        "duration_ms": int((time.perf_counter() - started_at) * 1000),
    })
    result["generated_visual_trace"] = trace[-20:]
    projected = project_lesson(
        result, message, (turn.input or {}).get("visual_focus"), force=True,
    )
    turn.result = projected
    await checkpoint_or_commit(db)
    _log("generated", turn_id=turn_id, mode=effective_mode, artifact_id=artifact_id,
         prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
         illustrative=validated["illustrative"])
    snapshot = await _snapshot(db, student, turn_id)
    return RuntimeVisualGenerationResult(status="generated", snapshot=snapshot)





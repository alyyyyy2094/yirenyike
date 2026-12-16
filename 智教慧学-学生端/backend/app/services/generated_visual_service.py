"""互动图示生成服务：权限、开关、上限、幂等、Agent 调用、保存与重投影。"""
from __future__ import annotations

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
    validate_generated,
    validate_plan,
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

    client = client or PlanningClient()
    authoritative = public_authoritative_data(result)
    existing_kinds = _existing_kinds(result)
    plan: dict[str, Any] | None = None
    validated: dict[str, Any]
    try:
        if effective_mode != "explicit":
            plan_input: dict[str, Any] = {
                "student_id": str(student),
                "user_message": message[:4000],
                "answer_text": answer_text,
                "existing_visual_kinds": existing_kinds,
                "explicit": False,
                "mode": "manual" if mode == "manual" else "auto",
            }
            if authoritative:
                plan_input["authoritative_data"] = authoritative
            if request.selected_text:
                plan_input["selected_text"] = request.selected_text[:4000]
            raw_plan = await client.visual_plan(student, plan_input)
            p_tokens, c_tokens = _tokens(raw_plan)
            prompt_tokens += p_tokens
            completion_tokens += c_tokens
            plan = validate_plan(raw_plan, answer_text)
            if not plan.get("needed"):
                return skip("not_needed")
            if effective_mode == "auto" and plan.get("illustrative"):
                return skip("illustrative_not_auto")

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
        raw_generated = await client.visual_generate(student, generate_input)
        p_tokens, c_tokens = _tokens(raw_generated)
        prompt_tokens += p_tokens
        completion_tokens += c_tokens
        payload = dict(raw_generated) if isinstance(raw_generated, dict) else {}
        if request.mode == "manual":
            if request.anchor_quote:
                payload["anchor_quote"] = request.anchor_quote[:4000]
            elif request.selected_text:
                payload["anchor_quote"] = request.selected_text[:4000]
        validated = validate_generated(
            payload,
            answer_text,
            selected_quote=request.selected_text if request.mode == "manual" else None,
            mode=request.mode,
            authoritative_data=authoritative,
            max_html_bytes=settings.TEACHING_RUNTIME_GENERATED_VISUAL_MAX_HTML_BYTES,
        )
        if effective_mode == "auto" and validated.get("illustrative"):
            return skip("illustrative_not_auto")
    except HTTPException as exc:
        _log("failed", turn_id=turn_id, mode=effective_mode, reason=str(exc.detail)[:200])
        return RuntimeVisualGenerationResult(status="failed", reason="模型服务暂不可用")
    except (ValueError, TypeError, KeyError) as exc:
        _log("failed", turn_id=turn_id, mode=effective_mode, reason=str(exc)[:200])
        return RuntimeVisualGenerationResult(status="failed", reason="生成结果校验失败")

    artifact_id = f"gv-{uuid4().hex[:20]}"
    artifact_data = {
        "schema_version": "generated-visual.v1",
        "title": validated["title"],
        "kind": plan.get("kind", "interaction") if plan else "interaction",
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





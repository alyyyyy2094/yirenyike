"""教学运行时 P3 HTTP 入口：接收、快照、事件流、等待恢复、取消与删除。"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_session, get_db
from app.core.deps import get_current_user
from app.models.learning_run import LearningActivity, LearningPreviewExposure, LearningRun
from app.models.teaching_runtime import LearningTurn, LearningTurnEffect
from app.services.learning_activity_constraints import (expected_modes_for_run, frozen_completion_policy,
                                                        policy_source, started_prefix)
from app.services.learning_topics import policy_for, required_checks
from app.schemas.generated_visual import GenerateRuntimeVisualRequest, RuntimeVisualGenerationResult
from app.schemas.teaching_runtime import (
    ExecutionTrace,
    AcceptRuntimeTurn,
    CancelRuntimeExecution,
    CreateRuntimeConversation,
    ResumeRuntimeWait,
    RuntimeActivityConstraints,
    RuntimeAuthority,
    RuntimeCancelResult,
    RuntimeCapabilityList,
    RuntimeConversation,
    RuntimeEffect,
    RuntimeExposure,
    RuntimeRollout,
    RuntimeTeachingState,
    RuntimeTurnAccepted,
    RuntimeTurnSnapshot,
    RuntimeTurnSummary,
    RuntimeWaitResumed,
    UpdateRuntimeConversation,
)
from app.services.teaching_runtime.authority import authority_status
from app.services.teaching_runtime.p3.runtime import TeachingRuntime
from app.services.teaching_runtime.p4 import build_teaching_runtime
from app.services.teaching_runtime.capabilities import public_capabilities
from app.services.teaching_runtime.rollout import (
    VERSION_P3,
    assigned_version_for_command,
    rollout_status,
    runtime_version_for_turn,
)

router = APIRouter()
logger = logging.getLogger(__name__)
_TASKS: set[asyncio.Task] = set()


def _draining() -> None:
    if settings.TEACHING_RUNTIME_DRAIN_ENABLED:
        raise HTTPException(503, {"code": "RUNTIME_DRAINING", "message": "教学运行时正在排空，请稍后重试"})


async def _run_turn(turn_id: str) -> None:
    try:
        async with async_session() as db:
            turn = await db.get(LearningTurn, turn_id)
            version = runtime_version_for_turn(turn) if turn is not None else VERSION_P3
            await build_teaching_runtime(db, runtime_version=version).run_turn(turn_id)
    except Exception:
        logger.exception("teaching_runtime_background_failed turn_id=%s", turn_id)


def _spawn(turn_id: str) -> None:
    task = asyncio.create_task(_run_turn(turn_id), name=f"teaching-turn-{turn_id}")
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


async def _runtime_for_turn(db: AsyncSession, student: int, turn_id: str):
    """读取/订阅按回合受理版本路由；旧回合缺版本时由 rollout 回退 P3。"""
    turn = (await db.execute(select(LearningTurn).where(
        LearningTurn.id == turn_id,
        LearningTurn.stu_id == student,
        LearningTurn.deleted_at.is_(None),
    ))).scalars().first()
    version = runtime_version_for_turn(turn) if turn is not None else None
    return build_teaching_runtime(db, runtime_version=version)


async def _runtime_for_conversation(
    db: AsyncSession, student: int, course_id: int, conversation_id: str | None,
):
    """教学状态按该会话最近回合的受理版本路由，避免历史 P4/P5 状态被 P3 读空。"""
    target = conversation_id or TeachingRuntime.conversation_id(student, course_id)
    turn = (await db.execute(select(LearningTurn).where(
        LearningTurn.stu_id == student,
        LearningTurn.conversation_id == target,
        LearningTurn.deleted_at.is_(None),
    ).order_by(LearningTurn.created_at.desc()).limit(1))).scalars().first()
    version = runtime_version_for_turn(turn) if turn is not None else None
    return build_teaching_runtime(db, runtime_version=version)


def _sse(event: dict) -> str:
    return (
        f"id: {event.get('seq', 0)}\n"
        f"event: {event.get('type', 'message')}\n"
        f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
    )


@router.post("/workspace/runtime/conversations", response_model=RuntimeConversation)
async def create_runtime_conversation(
    data: CreateRuntimeConversation, user=Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).create_conversation(user["id"], data)


@router.get("/workspace/runtime/conversations", response_model=list[RuntimeConversation])
async def list_runtime_conversations(
    course_id: int = Query(gt=0, lt=2**63),
    query: str = Query(default="", max_length=120),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).list_conversations(
        user["id"], course_id, query=query, include_archived=include_archived, limit=limit, offset=offset,
    )


@router.get("/workspace/runtime/conversations/{conversation_id}", response_model=RuntimeConversation)
async def read_runtime_conversation(
    conversation_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).read_conversation(user["id"], conversation_id)


@router.patch("/workspace/runtime/conversations/{conversation_id}", response_model=RuntimeConversation)
async def update_runtime_conversation(
    conversation_id: str, data: UpdateRuntimeConversation,
    user=Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).update_conversation(user["id"], conversation_id, data)


@router.post("/workspace/runtime/turns", response_model=RuntimeTurnAccepted)
async def accept_runtime_turn(
    data: AcceptRuntimeTurn,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _draining()
    conversation_id = data.conversation_id or (
        f"course:{user['id']}:{data.course_id}" if data.course_id is not None else None
    )
    command_kind = data.command.kind if data.command is not None else None
    version = assigned_version_for_command(conversation_id or "", command_kind)
    if version == VERSION_P3 and command_kind in {"skill_practice", "edit_example", "practice_example"}:
        raise HTTPException(status_code=409, detail="当前会话未开启课程检查点和算例带练。")
    runtime = build_teaching_runtime(db, runtime_version=version)
    accepted = await runtime.accept_turn(user["id"], data)
    if not accepted.idempotent:
        if settings.TEACHING_RUNTIME_INLINE_RUN:
            await runtime.run_turn(accepted.turn_id)
        else:
            _spawn(accepted.turn_id)
    return accepted


@router.get("/workspace/runtime/turns", response_model=list[RuntimeTurnSummary], response_model_exclude_unset=True)
async def list_runtime_turns(
    course_id: int = Query(gt=0, lt=2**63),
    limit: int = Query(default=20, ge=1, le=50),
    conversation_id: str | None = Query(default=None, min_length=1, max_length=64),
    before_revision: int | None = Query(default=None, ge=1),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).list_turns(
        user["id"], course_id, conversation_id=conversation_id, before_revision=before_revision, limit=limit,
    )


@router.get("/workspace/runtime/turns/{turn_id}/trace", response_model=ExecutionTrace)
async def read_execution_trace(turn_id: str, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from app.services.teaching_runtime.execution_trace import execution_trace
    return await execution_trace(db, user["id"], turn_id)


@router.get("/workspace/runtime/turns/{turn_id}", response_model=RuntimeTurnSnapshot)
async def read_runtime_turn(
    turn_id: str,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    runtime = await _runtime_for_turn(db, user["id"], turn_id)
    return await runtime.snapshot(user["id"], turn_id)


@router.post("/workspace/runtime/turns/{turn_id}/visuals", response_model=RuntimeVisualGenerationResult)
async def generate_runtime_visual(
    turn_id: str,
    data: GenerateRuntimeVisualRequest,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.generated_visual_service import generate_visual
    return await generate_visual(db, user["id"], turn_id, data)


@router.get("/workspace/runtime/effects/{effect_id}", response_model=RuntimeEffect)
async def read_runtime_effect(
    effect_id: str,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(LearningTurnEffect).where(
        LearningTurnEffect.id == effect_id,
        LearningTurnEffect.stu_id == user["id"],
    ))).scalars().first()
    if row is None:
        raise HTTPException(404, "效果不存在或不可访问")
    return {
        "effect_id": row.id,
        "action": row.action,
        "status": row.status,
        "target_ref": row.target_ref,
        "result": dict(row.result or {}),
        "error_code": row.error_code,
        "error_message": row.error_message,
        "created_at": row.created_at,
        "finished_at": row.finished_at,
    }


@router.get("/workspace/runtime/exposures", response_model=list[RuntimeExposure])
async def list_runtime_exposures(
    course_id: int = Query(gt=0, lt=2**63),
    limit: int = Query(default=50, ge=1, le=100),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(select(LearningPreviewExposure).where(
        LearningPreviewExposure.stu_id == user["id"],
        LearningPreviewExposure.course_id == course_id,
    ).order_by(LearningPreviewExposure.created_at.desc()).limit(limit))).scalars().all()
    return [{
        "source_kind": row.source_kind,
        "source_id": row.source_id,
        "section_uid": row.section_uid,
        "variant_signature": row.variant_signature,
        "created_at": row.created_at,
    } for row in rows]


@router.get("/workspace/runtime/activity-constraints", response_model=RuntimeActivityConstraints)
async def read_activity_constraints(
    run_id: str = Query(min_length=1, max_length=64),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(LearningRun, run_id)
    if run is None or run.stu_id != user["id"]:
        raise HTTPException(404, "任务不存在或不可访问")
    activities = (await db.execute(select(LearningActivity).where(
        LearningActivity.run_id == run.id,
    ).order_by(LearningActivity.position))).scalars().all()
    return {
        "run_id": run.id,
        "version": run.version,
        "scope": run.scope,
        "status": run.status,
        "policy": policy_for(run),
        "policy_source": policy_source(run),
        "required_checks": required_checks(run),
        "expected_modes": expected_modes_for_run(run),
        "started_prefix": started_prefix(activities),
        "frozen": bool(frozen_completion_policy(run)),
    }


@router.get("/workspace/runtime/rollout", response_model=RuntimeRollout)
async def read_runtime_rollout(
    course_id: int = Query(gt=0, lt=2**63),
    user=Depends(get_current_user),
):
    conversation_id = f"course:{user['id']}:{course_id}"
    return {**rollout_status(conversation_id), "authority": authority_status()}


@router.get("/workspace/runtime/authority", response_model=RuntimeAuthority)
async def read_runtime_authority(user=Depends(get_current_user)):
    """AM-08：默认权威版本、正式写入口与 P4/P5 退场条件。"""
    return authority_status()


@router.get("/workspace/runtime/capabilities", response_model=RuntimeCapabilityList)
async def read_capabilities(user=Depends(get_current_user)):
    """公开能力注册表；前端模式选择器与旧客户端回退都读这里。"""
    return {"default": "tutor", "caps": public_capabilities()}


@router.get("/workspace/runtime/teaching-state", response_model=RuntimeTeachingState)
async def read_teaching_state(
    course_id: int = Query(gt=0, lt=2**63),
    conversation_id: str | None = Query(default=None, min_length=1, max_length=64),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    runtime = await _runtime_for_conversation(db, user["id"], course_id, conversation_id)
    return await runtime.teaching_state(user["id"], course_id, conversation_id=conversation_id)


@router.get("/workspace/runtime/turns/{turn_id}/events")
async def stream_runtime_events(
    turn_id: str,
    after_seq: int = Query(default=0, ge=0),
    follow: bool = Query(default=True),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    runtime = await _runtime_for_turn(db, user["id"], turn_id)
    if last_event_id:
        try:
            after_seq = max(after_seq, int(last_event_id))
        except ValueError:
            pass
    page = await runtime.event_page(user["id"], turn_id, after_seq)
    if not follow:
        return page

    async def generate() -> AsyncIterator[str]:
        seq = after_seq
        started = time.monotonic()
        last_yield = started
        # 初次订阅已读取过一页，先把已有事件发出，再进入增量轮询。
        pending = page
        while True:
            try:
                for event in pending.events:
                    seq = max(seq, int(event["seq"]))
                    yield _sse(event)
                    last_yield = time.monotonic()
                if pending.terminal:
                    return
                if time.monotonic() - started > settings.TEACHING_RUNTIME_FOLLOW_TIMEOUT_SECONDS:
                    yield ": follow-timeout\n\n"
                    return
                if time.monotonic() - last_yield > 15:
                    yield ": keep-alive\n\n"
                    last_yield = time.monotonic()
                await asyncio.sleep(0.4)
                pending = await runtime.event_page(user["id"], turn_id, seq)
            except asyncio.CancelledError:
                raise
            except HTTPException as exc:
                code = "INTERNAL"
                message = str(exc.detail)
                if isinstance(exc.detail, dict):
                    code = str(exc.detail.get("code", code))
                    message = str(exc.detail.get("message", message))
                yield _sse({
                    "type": "error", "seq": seq, "created_at": None,
                    "data": {"code": code, "message": message},
                })
                return

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.post("/workspace/runtime/waits/{wait_id}/resume", response_model=RuntimeWaitResumed)
async def resume_runtime_wait(
    wait_id: str,
    data: ResumeRuntimeWait,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _draining()
    turn = (await db.execute(select(LearningTurn).where(
        LearningTurn.wait_id == wait_id,
        LearningTurn.stu_id == user["id"],
        LearningTurn.deleted_at.is_(None),
    ))).scalars().first()
    version = runtime_version_for_turn(turn) if turn is not None else None
    runtime = build_teaching_runtime(db, runtime_version=version)
    resumed = await runtime.resume_wait(user["id"], wait_id, data)
    if not resumed.idempotent:
        if settings.TEACHING_RUNTIME_INLINE_RUN:
            await runtime.run_turn(resumed.turn_id)
        else:
            _spawn(resumed.turn_id)
    return resumed


@router.post("/workspace/runtime/executions/{execution_id}/cancel", response_model=RuntimeCancelResult)
async def cancel_runtime_execution(
    execution_id: str,
    data: CancelRuntimeExecution,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).cancel_execution(user["id"], execution_id, data)


@router.delete("/workspace/runtime/turns/{turn_id}")
async def delete_runtime_turn(
    turn_id: str,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await build_teaching_runtime(db).delete_turn(user["id"], turn_id)

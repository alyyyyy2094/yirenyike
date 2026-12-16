"""仅投影已发生的执行事件。旧记录不根据当前访问入口猜测位置。"""
from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningAgentDecision
from app.models.teaching_runtime import LearningEvent, LearningTurn
from app.schemas.teaching_runtime import ExecutionTrace, ExecutionTraceStep
from app.services.teaching_runtime.p3.common import iso


async def execution_trace(db, student, turn_id):
    turn = await db.scalar(select(LearningTurn).where(
        LearningTurn.id == turn_id, LearningTurn.stu_id == student, LearningTurn.deleted_at.is_(None)))
    if turn is None:
        raise HTTPException(404, "回合不存在")
    events = await db.scalars(select(LearningEvent).where(
        LearningEvent.turn_id == turn_id, LearningEvent.stu_id == student,
    ).order_by(LearningEvent.seq))
    steps = []
    locations = {}

    def agent_calls(calls, execution_id):
        for call in calls:
            steps.append(ExecutionTraceStep(
                at=call["started_at"], operation=call["operation"], site=call["site"],
                status="rejected" if call.get("rejected") else call["status"],
                execution_id=execution_id, duration_ms=call["duration_ms"], detail=call.get("route_path"),
            ))

    for event in events:
        payload = event.payload or {}
        if event.type == "turn_started" and payload.get("executed_at_site"):
            locations[event.execution_id] = payload["executed_at_site"]
        agent_calls(payload.get("agent_calls", []), event.execution_id)
        location = locations.get(event.execution_id)
        if not location:
            continue
        if event.type not in {
            "turn_started", "tool_finished", "artifact_validated", "lesson_view_ready",
            "lesson_view_retracted", "turn_finished", "turn_failed",
            "capability_selected", "turn_cancelled", "wait_created", "formal_effect_applied",
        }:
            continue
        steps.append(ExecutionTraceStep(
            at=iso(event.created_at), operation=event.type, site=location,
            status=str(payload.get("status") or "recorded"), execution_id=event.execution_id,
            duration_ms=payload.get("duration_ms"),
            detail="恢复执行" if payload.get("recovered") else payload.get("name") or payload.get("capability"),
        ))
    decisions = await db.scalars(select(LearningAgentDecision).where(
        LearningAgentDecision.stu_id == student, LearningAgentDecision.source_turn_id == turn_id,
    ))
    for decision in decisions:
        agent_calls(decision.dispatch_trace or [], decision.id)
    generated = (turn.result or {}).get("generated_visual_trace")
    if isinstance(generated, list):
        for item in generated:
            if not isinstance(item, dict) or not item.get("at"):
                continue
            steps.append(ExecutionTraceStep(
                at=str(item["at"]),
                operation=str(item.get("operation") or "generated_visual"),
                site=str(turn.execution_site or "local"),
                status=str(item.get("status") or "done"),
                execution_id=turn.execution_id,
                duration_ms=item.get("duration_ms") if isinstance(item.get("duration_ms"), int) else None,
                detail=str(item.get("detail") or "")[:120],
            ))
    return ExecutionTrace(turn_id=turn.id, accepted_site=turn.execution_site, status=turn.status,
                          steps=sorted(steps, key=lambda step: step.at))

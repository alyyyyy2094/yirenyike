"""任务控制与删除。"""
from __future__ import annotations
from app.core.unit_of_work import checkpoint_or_commit

from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from app.models.learning_run import (LearningTutoring, LearningDiagnosis, LearningRun,
                                     LearningActivity, LearningExposure, LearningAttempt, LearningCommand,
                                     LearningAgentCall, LearningAgentDecision, LearningWorkspaceContext,
                                     LearningReflection, LearningStrategyAttempt)
from app.models.learning_process_event import LearningProcessEvent
from app.models.ability_mastery import StudentAbilityMastery
from app.services.learning_run.common import now, uid
from app.services.learning_confirmed_goal import route_for_version
from app.services.learning_run_source import validate


class LearningRunControlMixin:
    async def control(self, db, student, run_id, body):
        await self._lock_student(db, student)
        run = await self._run(db, student, run_id, True)
        prior, fingerprint = await self._command(db, student, run_id, body.action, body)
        if prior:
            return await self.read(db, student, run_id)
        self._version(run, body.expected_version)
        payload = None
        if body.action == "confirm":
            if run.status != "awaiting_confirmation" or not run.proposal or body.decision_id != run.proposal.get("decision_id"):
                raise HTTPException(409, "没有可确认的当前建议")
            await validate(db, run)
            ref = (run.planning_input or {}).get("confirmed_goal")
            if ref:
                route = await route_for_version(db, student, ref["session_id"], ref["version"])
                if not route.next_step or route.next_step.run_id != run.id:
                    raise HTTPException(409, "此建议已不属于确认路线的下一步")
            if self._is_general(run):
                await self._validate_general_proposal(db, run, run.proposal)
            else:
                await self._validate_proposal(db, run, run.proposal)
            for index, step in enumerate(run.proposal["activities"]):
                db.add(LearningActivity(id=uid(), stu_id=student, run_id=run.id, position=index,
                    resource_id=step["candidate_id"], resource_version=step["resource_version"], mode=step["mode"], status="pending"))
            run.status, run.phase = "active", "activities"
        elif body.action == "pause" and run.status == "active":
            run.status = "paused"
        elif body.action == "suspend_for_chat" and run.status in ("active", "paused"):
            current = await self._current(db, run)
            if current is not None and current.mode == "independent_check":
                attempt = await db.scalar(select(LearningAttempt).where(
                    LearningAttempt.activity_id == current.id, LearningAttempt.stu_id == student,
                    LearningAttempt.status == "open",
                ).with_for_update())
                if attempt is not None:
                    current.status = attempt.status = "replaced"
                    await self._replacement(db, run, current)
            run.status = "paused"
        elif body.action == "resume" and run.status == "paused":
            await self._catalog(db, run)
            run.status = "active"
            await self._advance(db, run)
            if run.status == "blocked":
                await self._resume_verification(db, run)
        elif body.action == "resume" and run.status == "blocked" and run.phase == "needs_resources":
            if not await self._resume_verification(db, run):
                raise HTTPException(409, "当前任务状态不允许此操作")
        elif body.action == "end" and run.status not in ("completed", "ended"):
            run.status, run.phase = "ended", "ended_by_student"
        elif body.action == "replan" and run.status in ("blocked", "awaiting_confirmation", "planning"):
            if self._is_general(run):
                raise HTTPException(409, "通用任务暂不支持重新规划；请结束或新建目标")
            await validate(db, run)
            if run.status == "planning" and run.planning_started_at and now() - run.planning_started_at < timedelta(seconds=90):
                raise HTTPException(409, "规划仍在进行，请稍后读取结果")
            if await self._activities(db, run):
                raise HTTPException(409, "此任务保留已执行证据；请结束后新建目标或补齐资源")
            mode = (run.planning_input or {}).get("planning_mode", "agent")
            if mode == "agent":
                run.version += 1
            payload = await self._prepare(db, run, body.request_id, mode=mode)
        else:
            raise HTTPException(409, "当前任务状态不允许此操作")
        if payload is None:
            run.version += 1
        self._save_command(db, student, run, body.action, body, fingerprint)
        await checkpoint_or_commit(db)
        if payload:
            await self._call_planner(db, student, run_id, payload)
        return await self.read(db, student, run_id)

    async def delete_run(self, db, student, run_id):
        """彻底删除一次学习历史；只允许已结束的任务，保持学习中的状态不被误删。

        删除范围只覆盖本次任务专属记录：活动、作答、辅导、诊断、命令、反思和
        策略尝试。课程级 ``learning_memory_nodes`` / ``learning_weakness_contests``
        是跨任务长期画像，不随单次任务删除；需要纠正时走各自的失效/异议流程。
        """
        await self._lock_student(db, student)
        run = (await db.execute(select(LearningRun).where(
            LearningRun.id == run_id, LearningRun.stu_id == student).with_for_update())).scalar_one_or_none()
        if run is None:
            raise HTTPException(404, "学习任务不存在。")
        if run.status in ("planning", "awaiting_confirmation", "active", "paused"):
            raise HTTPException(409, "进行中的任务请先结束，再从历史彻底删除。")
        context = await db.get(LearningWorkspaceContext, (student, run.course_id))
        if context is not None:
            context.artifacts = [item for item in (context.artifacts or []) if item["run_id"] != run_id]
            if context.run_id == run_id:
                context.run_id, context.attempt_id = None, None
        activity_ids = (await db.execute(select(LearningActivity.id).where(
            LearningActivity.run_id == run.id, LearningActivity.stu_id == student))).scalars().all()
        # 先删引用活动和作答的子记录，再删活动与任务本身；不依赖数据库级联。
        for model in (LearningTutoring, LearningDiagnosis, LearningAgentDecision,
                      LearningAgentCall, LearningCommand):
            await db.execute(delete(model).where(model.run_id == run.id))
        # 反思和策略尝试是任务专属教学记录；课程级记忆与弱点异议保留，不在此删除。
        await db.execute(delete(LearningReflection).where(
            LearningReflection.stu_id == student, LearningReflection.run_id == run.id))
        await db.execute(delete(LearningStrategyAttempt).where(
            LearningStrategyAttempt.stu_id == student, LearningStrategyAttempt.run_id == run.id))
        # 过程事件按同一任务范围联动删除；其他任务/账号的事件保留。
        await db.execute(delete(LearningProcessEvent).where(
            LearningProcessEvent.stu_id == student, LearningProcessEvent.source_id == run.id))
        # 能力状态联动：删除该任务所属课程/节点的维度状态（其他节点/账号保留）。
        ability_scope = [
            StudentAbilityMastery.stu_id == student,
            StudentAbilityMastery.course_id == run.course_id,
        ]
        if getattr(run, "node_uid", None):
            ability_scope.append(StudentAbilityMastery.kg_node_uid == run.node_uid)
        else:
            ability_scope.append(StudentAbilityMastery.kg_node_name == run.node_name)
        await db.execute(delete(StudentAbilityMastery).where(*ability_scope))
        if activity_ids:
            await db.execute(delete(LearningExposure).where(LearningExposure.activity_id.in_(activity_ids)))
        await db.execute(delete(LearningAttempt).where(LearningAttempt.run_id == run.id))
        await db.execute(delete(LearningActivity).where(LearningActivity.run_id == run.id))
        await db.delete(run)
        await checkpoint_or_commit(db)
        return {"deleted": True, "run_id": run_id}

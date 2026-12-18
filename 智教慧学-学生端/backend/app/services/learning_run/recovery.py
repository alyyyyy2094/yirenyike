"""作答恢复、替换核验与任务推进。"""
from __future__ import annotations

from sqlalchemy import select

from app.core.unit_of_work import UnitOfWork
from app.models.learning_run import (LearningActivity, LearningExposure, LearningAttempt)
from app.services.consolidation_service import ReviewService
from app.services.daily_service import DailyService
from app.services.learning_catalog import SCOPE
from app.services.learning_checkpoint_coaching import (CAPABILITY_METHODS, checkpoint_issue, checkpoint_method)
from app.services.learning_inorder_recall import exposed_review_resources
from app.services.learning_topics import policy_for, required_checks, variant
from app.services.learning_quick_partition_checks import FORMS as QUICK_CHECK_FORMS
from app.services.learning_general_resources import (exposed_rule_variants, replacement_rule_resource,
                                                     reserved_verification_variants)
from app.services.learning_two_evidence import check_forms, evidence_of
from app.services.learning_verification_rules import exposed_checkpoint_structure
from app.services.mastery_service import MasteryService
from app.services.learning_run.common import EFFECTS, logger, uid
from app.schemas.learning_goal import GoalPlan
from app.services.learning_agent_decision_service import enqueue
from app.services.learning_goal_plan import historical_focus_gap
from app.services.learning_inorder_recall import schedule_inorder_recall
from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
from app.services.learning_recall import schedule_method_recall, schedule_queue_recall, schedule_verification_recall
from app.services.learning_verification_rules import method_rule_id


class LearningRunRecoveryMixin:
    async def recover(self, db, student, attempt_id):
        run = None
        try:
            async with UnitOfWork.join(db):
                await self._lock_student(db, student)
                attempt, run, activity = await self._attempt(db, student, attempt_id, True)
                if attempt.status != "graded":
                    return
                await self._catalog(db, run)
                resource = await self._resource(db, run, activity)
                await MasteryService().update_knowledge_mastery(student, run.course_id, run.node_name, resource.content["question_type"],
                    attempt.score, attempt.correct, db, kg_id=run.kg_id, kg_node_uid=run.node_uid,
                    difficulty=resource.difficulty, commit=False, strict=True,
                    ability_dimensions=(
                        ("transfer",) if activity.mode == "independent_check"
                        else (("understand", "operate") if activity.mode in ("practice", "warmup") else None)
                    ),
                    ability_assisted=bool(attempt.assisted),
                    ability_different_shape=activity.mode == "independent_check",
                    ability_source_id=attempt.question_id,
                    ability_occurred_at=attempt.submitted_at)
                await ReviewService().enqueue(student, db, question_id=attempt.question_id, kg_node_name=run.node_name,
                                              wrong=not attempt.correct, transactional=True)
                await DailyService().invalidate_today(student, db, commit=False)
                attempt.effects = {name: "success" for name in ("answer_saved", "grading", *EFFECTS)}
                attempt.status = "synced"
                # 记忆节点是辅助证据：懒创建，失败只记日志，不回滚原判分与账本。
                try:
                    async with db.begin_nested():
                        await LearningMemoryLifecycleService().record_attempt_memory(
                            db, student, run=run, activity=activity, resource=resource, attempt=attempt,
                        )
                except Exception:
                    logger.warning("学习记忆节点写入失败 attempt=%s", attempt.id, exc_info=True)
                if (attempt.correct is False and attempt.submitted_at
                        and (issue := checkpoint_issue(resource.content, attempt.answer))):
                    run.planning_input = {**(run.planning_input or {}), "checkpoint_feedback": {
                        "method": checkpoint_method(resource.content), "label": issue.label, "attempt_id": attempt.id,
                        "activity_id": activity.id, "hint": issue.hint,
                        "submitted_at": attempt.submitted_at.isoformat(),
                    }}
                if activity.mode == "independent_check" and (not attempt.correct or attempt.assisted):
                    activity.status = "replaced"
                    if run.status not in ("ended", "completed"):
                        await self._replacement(db, run, activity)
                else:
                    activity.status = "completed"
                run.version += 1
                run.phase = "activities"
                await self._advance(db, run)
                if (run.planning_input or {}).get("planning_mode") != "rules":
                    await enqueue(db, run)
        except Exception:
            # 答案/判分已在前一事务保存；本事务所有效果一起回滚，恢复不重新判分。
            logger.exception(
                "学习任务恢复失败 attempt=%s run=%s",
                attempt_id, getattr(run, "id", None),
            )

    async def _resume_verification(self, db, run):
        resources = {row.id: row for row in await self._run_resources(db, run)} if (run.planning_input or {}).get("target") else {}
        missing = self._missing_verification(run, await self._activities(db, run), resources)
        if not missing:
            return False
        await self._catalog(db, run)
        run.gaps = []
        for activity in missing:
            await self._replacement(db, run, activity)
        if await self._current(db, run) is not None:
            run.status, run.phase = "active", "activities"
        return True

    async def _replacement(self, db, run, failed):
        activities = await self._activities(db, run)
        used = {a.resource_id for a in activities}
        resources = await self._run_resources(db, run)
        failed_resource = next((resource for resource in resources if resource.id == failed.resource_id), None)
        check_form = self._verification_form(failed_resource) if failed_resource is not None else None
        used_shapes = {variant(r) for r in resources if r.id in used}
        exposed = set((await db.execute(select(LearningExposure.resource_id).where(LearningExposure.stu_id == run.stu_id,
                    LearningExposure.resource_id.in_([r.id for r in resources])))).scalars().all())
        exposed.update(await exposed_review_resources(db, run.stu_id, run.course_id))
        planning = run.planning_input or {}
        seen_variants = (await exposed_rule_variants(db, run.stu_id, run.course_id)
                         if planning.get("general_method") or planning.get("study_points")
                         or policy_for(run).get("capability_id") in CAPABILITY_METHODS else set())
        replacement = next((r for r in resources if "independent_check" in r.modes and r.id not in used | exposed
                            and variant(r) and variant(r) not in used_shapes | seen_variants
                            and not exposed_checkpoint_structure(r.content.get("source"), seen_variants)
                            and (self._verification_form(r) == check_form if check_form else True)
                            and r.content.get("checkpoint_skill") == planning.get("checkpoint_check_skill")), None)
        if replacement and (run.planning_input or {}).get("confirmed_goal"):
            by_id = {row.id: row for row in resources}
            if any(activity.resource_id not in by_id for activity in activities):
                replacement = None
        if replacement is None and failed_resource is not None and planning.get("target"):
            excluded = await exposed_rule_variants(db, run.stu_id, run.course_id, include_pilot_shapes=True)
            excluded.update(await reserved_verification_variants(db, run.stu_id, run.course_id, include_pilot_shapes=True))
            excluded.update(value for value in used_shapes if value)
            course = await self._course(db, run.stu_id, run.course_id)
            replacement = await replacement_rule_resource(db, course, run, failed_resource, check_form, excluded)
            if replacement is not None and "bound_resources" in planning:
                run.planning_input = {**planning, "bound_resources": {
                    **planning["bound_resources"], replacement.id: replacement.version,
                }}
        if replacement:
            await self._validate_bound_resource(db, run, replacement)
        if replacement:
            position = max(a.position for a in activities) + 1
            if check_form:
                position = failed.position + 1
                for activity in reversed(activities):
                    if activity.position >= position:
                        activity.position += 1
                        await db.flush()
            db.add(LearningActivity(id=uid(), stu_id=run.stu_id, run_id=run.id, position=position,
                resource_id=replacement.id, resource_version=replacement.version, mode="independent_check", status="pending"))
            await db.flush()
        else:
            label = next((item["label"] for item in check_forms(planning)
                          if item["form"] == check_form), check_form)
            run.gaps = ([f"缺少「{QUICK_CHECK_FORMS.get(check_form, label)}」的未见新题，稍后可重新安排"]
                        if check_form else [f"没有足够的未见且变式不同的新题，独立验证要求保持{required_checks(run)}题"])

    async def _preferred_retest_form(self, db, run, activities):
        forms = check_forms(run.planning_input or {})
        if not forms:
            return ""
        resources = {row.id: row for row in await self._run_resources(db, run)}
        attempts = {row.activity_id: row for row in (await db.execute(
            select(LearningAttempt).where(LearningAttempt.stu_id == run.stu_id,
                                          LearningAttempt.run_id == run.id))).scalars().all()}
        for item in forms:
            entries = [activity for activity in activities
                       if activity.mode == "independent_check" and activity.resource_id in resources
                       and (evidence_of(resources[activity.resource_id].content) or {}).get("form") == item["form"]]
            first = next((attempts[activity.id] for activity in entries if activity.id in attempts), None)
            if first and (not first.correct or first.assisted):
                return item["form"]
        return forms[-1]["form"]

    async def _advance(self, db, run):
        await db.flush()
        if run.status in ("ended", "completed", "paused"):
            return
        activities = await self._activities(db, run)
        if any(a.status in ("pending", "in_progress") for a in activities):
            return
        if policy_for(run).get("completion_mode") == "learned":
            if activities and all(a.status == "completed" for a in activities):
                run.status, run.phase, run.gaps = "completed", "learned", []
            return
        passed = sum(a.mode == "independent_check" and a.status == "completed" for a in activities)
        bound = (run.planning_input or {}).get("confirmed_goal")
        if bound:
            focus_gap = historical_focus_gap(GoalPlan.model_validate(bound["plan"]))
            if focus_gap:
                run.status, run.phase, run.gaps = "blocked", "needs_resources", [focus_gap]
                return
        if passed >= required_checks(run) and activities:
            run.status, run.phase, run.gaps = "completed", "verified", []
            if run.scope == SCOPE:
                await schedule_inorder_recall(db, run)
            if self._is_general(run) and policy_for(run).get("capability_id") == "queue.circular_counter":
                await schedule_queue_recall(db, run)
            if self._is_general(run) and check_forms(run.planning_input or {}):
                method = str((run.planning_input or {}).get("general_method") or "")
                capability_id = str(policy_for(run).get("capability_id") or "")
                preferred = await self._preferred_retest_form(db, run, activities)
                form_labels = {row["form"]: row["label"] for row in check_forms(run.planning_input or {})}
                if method and capability_id and method_rule_id(capability_id, method):
                    await schedule_method_recall(db, run, capability_id, method, verify_run=True,
                                                 preferred_form=preferred, form_labels=form_labels)
                elif capability_id:
                    await schedule_verification_recall(db, run, capability_id,
                                                       title=run.node_name or run.goal,
                                                       preferred_form=preferred, form_labels=form_labels)
        else:
            run.status, run.phase = "blocked", "needs_resources"
            run.gaps = run.gaps or ["独立验证证据不足，请补齐新题；当前不判定任务完成"]

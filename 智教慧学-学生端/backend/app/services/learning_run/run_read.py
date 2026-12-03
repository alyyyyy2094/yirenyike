"""任务读取、列表与回执投影。"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from app.models.learning_run import (LearningTutoring, LearningDiagnosis, LearningResource, LearningRun,
                                     LearningActivity, LearningAttempt)
from app.services.learning_checkpoint_coaching import (checkpoint_method)
from app.services.learning_topics import policy_for
from app.services.learning_quick_partition_checks import FORMS as QUICK_CHECK_FORMS
from app.services.learning_two_evidence import check_forms, evidence_of


class LearningRunReadMixin:
    async def read(self, db, student, run_id):
        run = await self._run(db, student, run_id)
        activities = await self._activities(db, run)
        attempts = {r.activity_id: r for r in (await db.execute(select(LearningAttempt).where(
            LearningAttempt.run_id == run.id, LearningAttempt.stu_id == student).execution_options(populate_existing=True))).scalars().all()}
        resource_ids = [a.resource_id for a in activities]
        if run.proposal:
            resource_ids += [a["candidate_id"] for a in run.proposal["activities"]]
        resources = {r.id: r for r in (await db.execute(select(LearningResource).where(
            LearningResource.id.in_(resource_ids)))).scalars().all()}
        current = next((a.id for a in activities if a.status in ("pending", "in_progress")), None)
        from app.services.learning_diagnosis_service import public_diagnosis
        from app.services.learning_tutoring_service import public_tutoring
        from app.services.learning_traversal_diagnosis import traversal_family
        tutorings = (await db.execute(select(LearningTutoring).where(LearningTutoring.stu_id == student,
            LearningTutoring.run_id == run.id).order_by(LearningTutoring.started_at).execution_options(populate_existing=True))).scalars().all()
        diagnoses = (await db.execute(select(LearningDiagnosis).where(LearningDiagnosis.stu_id == student,
            LearningDiagnosis.run_id == run.id).order_by(LearningDiagnosis.started_at).execution_options(populate_existing=True))).scalars().all()
        from app.services.learning_agent_budget import usage, tutoring_usage
        from app.services.learning_agent_decision_service import public_decisions
        budget, _ = await usage(db, run)
        decisions = await public_decisions(db, run)
        from app.services.learning_run_source import public_source
        source = await public_source(db, run)
        planning = run.planning_input or {}
        confirmed = planning.get("confirmed_goal") or {}
        # 任务范围可能是知识点；诊断使用已确认小节或创建任务时解析出的归属。
        section_uid = ((confirmed.get("plan") or {}).get("scope") or {}).get("section_uid") \
            or (planning.get("target") or {}).get("section_uid")
        policy = policy_for(run)
        outcome = self._checkpoint_outcome(run, policy, activities, attempts, resources)
        verification_checks = None
        forms = check_forms(planning)
        if not forms and planning.get("quick_partition_checks"):
            forms = [{"form": form, "label": label, "slot": index}
                     for index, (form, label) in enumerate(QUICK_CHECK_FORMS.items())]
        if forms:
            from app.services.learning_recall import quick_retest_status
            checks = []
            for item in forms:
                form = item["form"]
                entries = [row for row in activities if row.resource_id in resources and
                           ((evidence_of(resources[row.resource_id].content) or {}).get("form")
                            or (resources[row.resource_id].content.get("quick_partition_verification") or {}).get("form")) == form]
                first = next((attempts[row.id] for row in entries if row.id in attempts), None)
                checks.append({"form": form, "label": item["label"], "slot": item.get("slot", 0),
                               "passed": any(row.status == "completed" for row in entries),
                               "first_pass": (bool(first.correct and not first.assisted)
                                              if first and (first.submitted_at or first.assisted) else None)})
            verification_checks = {
                "checks": checks,
                "retest": await quick_retest_status(db, run) if run.phase == "verified" else None,
                "fallback_reason": (planning.get("verification_checks") or {}).get("fallback_reason", ""),
            }
        quick_checks = verification_checks if planning.get("quick_partition_checks") else None
        eligible = {
            activity.id: resource for activity in activities
            if (resource := resources.get(activity.resource_id)) and resource.reviewed
            and resource.version == activity.resource_version
            and (attempt := attempts.get(activity.id)) and attempt.status == "synced"
            and attempt.correct is False and attempt.resource_version == resource.version
        }
        return dict(source=source, confirmed_goal=confirmed or None, section_uid=section_uid,
                    planning_mode=(run.planning_input or {}).get("planning_mode", "rules" if self._is_general(run) else "agent"),
                    agent_budget=budget, decisions=decisions, id=run.id, course_id=run.course_id, goal=run.goal, scope=run.scope, minutes=run.minutes,
                    version=run.version, status=run.status, phase=run.phase, gaps=run.gaps,
                    can_resume_verification=bool(self._missing_verification(run, activities, resources)),
                    created_at=run.created_at.isoformat(), updated_at=run.updated_at.isoformat(),
                    proposal=dict(decision_id=run.proposal["decision_id"], goal_summary=run.proposal["goal_summary"],
                                  activities=[dict(mode=a["mode"], title=next((r.title for r in resources.values() if r.id == a["candidate_id"]), "已审核资源"))
                                              for a in run.proposal["activities"]]) if run.proposal and run.status == "awaiting_confirmation" else None,
                    planning_requests=run.planning_requests, completion_policy=policy, current_activity_id=current,
                    learning_outcome=outcome,
                    **({"verification_checks": verification_checks} if verification_checks is not None else {}),
                    **({"quick_partition_checks": quick_checks} if quick_checks is not None else {}),
                    explanation=self._explanation(run), diagnoses=[public_diagnosis(d) for d in diagnoses],
                    tutorings=[public_tutoring(t) for t in tutorings],
                    tutoring_budget=tutoring_usage(run, tutorings, activities, budget),
                    independent_passed=sum(a.mode == "independent_check" and a.status == "completed" for a in activities),
                    activities=[dict(id=a.id, position=a.position, mode=a.mode, status=a.status,
                                     title=resources[a.resource_id].title if a.resource_id in resources else "资源已不可用",
                                     resource_version=a.resource_version,
                                     answer_format=self._answer_format(resources.get(a.resource_id)),
                                     **({"verification_form": ((evidence_of(resources[a.resource_id].content) or {}).get("form")
                                                               or (resources[a.resource_id].content.get("quick_partition_verification") or {}).get("form")),
                                          "verification_slot": (evidence_of(resources[a.resource_id].content) or {}).get("slot")}
                                        if verification_checks and a.resource_id in resources and a.mode == "independent_check" else {}),
                                     **({"quick_verification_form": (resources[a.resource_id].content.get("quick_partition_verification") or {}).get("form")}
                                        if quick_checks and a.resource_id in resources and a.mode == "independent_check" else {}),
                                     diagnostic_check=(
                                         traversal_family(eligible[a.id].content)
                                         if run.scope.startswith("node:") and a.id in eligible else None
                                     ),
                                     checkpoint_method=(checkpoint_method(eligible[a.id].content) if a.id in eligible else None),
                                     attempt=self._receipt(attempts[a.id]) if a.id in attempts else None) for a in activities])

    async def list_runs(self, db, student, *, summary: bool = False, limit: int = 20, offset: int = 0,
                        resumable: bool = False, course_id=None, kg_id=None, node_uid=None, node_uids=None):
        """历史列表默认保持旧的全量读取；summary=True 返回轻量分页投影，避免逐条 read。"""
        query = select(LearningRun).where(LearningRun.stu_id == student)
        if course_id is not None:
            query = query.where(LearningRun.course_id == course_id)
        if kg_id is not None:
            query = query.where(LearningRun.kg_id == kg_id)
        if node_uid is not None:
            query = query.where(LearningRun.node_uid == node_uid)
        if node_uids is not None:
            query = query.where(LearningRun.node_uid.in_(node_uids))
        if not summary and not resumable:
            rows = (await db.execute(query
                                    .order_by(LearningRun.created_at.desc()).limit(100))).scalars().all()
            result = []
            for row in rows:
                try:
                    result.append(await self.read(db, student, row.id))
                except HTTPException as error:
                    if error.status_code not in (404, 409):
                        raise
            return result

        if resumable:
            query = query.where(LearningRun.status.in_(("active", "paused", "awaiting_confirmation")))
        order = LearningRun.updated_at if resumable else LearningRun.created_at
        rows = (await db.execute(query.order_by(order.desc(), LearningRun.id.desc())
                                .offset(offset).limit(limit))).scalars().all()
        ids = [row.id for row in rows]
        passed = {}
        next_mode = {}
        if ids:
            counts = (await db.execute(select(LearningActivity.run_id, func.count()).where(
                LearningActivity.stu_id == student,
                LearningActivity.run_id.in_(ids),
                LearningActivity.mode == "independent_check",
                LearningActivity.status == "completed",
            ).group_by(LearningActivity.run_id))).all()
            passed = {run_id: int(count or 0) for run_id, count in counts}
            if resumable:
                activity = select(
                    LearningActivity.run_id, LearningActivity.mode,
                    func.row_number().over(partition_by=LearningActivity.run_id,
                                           order_by=LearningActivity.position).label("row_num"),
                ).where(LearningActivity.stu_id == student, LearningActivity.run_id.in_(ids),
                        LearningActivity.status.in_(("pending", "in_progress"))).subquery()
                next_mode = dict((await db.execute(select(activity.c.run_id, activity.c.mode)
                                                   .where(activity.c.row_num == 1))).all())
        result = []
        for row in rows:
            try:
                completion = policy_for(row)
            except HTTPException:
                completion = {}
            result.append(dict(
                id=row.id, course_id=row.course_id, goal=row.goal, scope=row.scope,
                minutes=row.minutes, version=row.version, status=row.status, phase=row.phase,
                gaps=row.gaps, created_at=row.created_at.isoformat(), updated_at=row.updated_at.isoformat(),
                planning_requests=row.planning_requests, completion_policy=completion,
                current_activity_id=None, independent_passed=passed.get(row.id, 0),
                **({"next_activity_mode": next_mode.get(row.id)} if resumable else {}),
                proposal=None, activities=[], diagnoses=[], tutorings=[], decisions=[],
                explanation=None, source=None, confirmed_goal=None,
            ))
        return result

    def _explanation(self, run):
        model_input = (run.planning_input or {}).get("model_input", {})
        if model_input.get("schema_version") != "learning-planning-model.v0.2":
            return None
        refs = set((run.proposal or {}).get("evidence_ids", []))
        return dict(analysis=[f["text"] for f in model_input["facts"]],
                    cited_evidence=[f["id"] for f in model_input["facts"] if f["id"] in refs],
                    arrangement="本次按“" + " → ".join({"learn":"学习规则", "practice":"练习检查", "independent_check":"新题独立验证"}[mode]
                        for mode in policy_for(run)["prefix_modes"] + ["independent_check"]) + "”推进。这些记录用于安排活动，能否独立完成以本次验证为准。",
                    completion=policy_for(run)["completion_description"],
                    basis_status="生成时快照，采纳前重新核对；执行后的新记录不改写这份历史依据")

    def _receipt(self, attempt):
        return dict(id=attempt.id, activity_id=attempt.activity_id, status=attempt.status,
                    answer_saved=attempt.status in ("graded", "synced"), correct=attempt.correct,
                    assisted=attempt.assisted, effects=attempt.effects)

    @staticmethod
    def _answer_format(resource):
        if resource and resource.content.get("answer_fields"):
            if (resource.content.get("external_exercise") or {}).get("form") == "tree_order":
                return "tree_order"
            return "fields"
        return None

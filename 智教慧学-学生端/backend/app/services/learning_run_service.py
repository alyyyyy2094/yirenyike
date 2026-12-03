"""确定性任务控制器：可信规划、事务采纳、首次曝光和可恢复的原账本写回。"""
import logging
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import re
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select

from app.core.account_scope import visible
from app.models.course import Course
from app.models.kg_graph import KgGraph
from app.models.learning_run import (LearningTutoring, LearningDiagnosis, LearningCatalog, LearningResource, LearnerCourseState, LearningRun,
                                     LearningActivity, LearningExposure, LearningAttempt, LearningCommand,
                                     LearningAgentCall, LearningAgentDecision, LearningWorkspaceContext,
                                     LearningReflection, LearningStrategyAttempt)
from app.models.question import Question
from app.models.user import Student
from app.schemas.practice import ExerciseRecordCreate
from app.services.consolidation_service import PreferenceService, ReviewService
from app.services.daily_service import DailyService
from app.services.learning_catalog import SCOPE, digest, resource_version, verify_catalog
from app.services.learning_checkpoint_coaching import (CAPABILITY_METHODS, CHECKED_ACTIONS, FOCUSED_PROOFS,
                                                       checkpoint_issue, checkpoint_method, checkpoint_preview)
from app.services.learning_activity_constraints import expected_modes, validate_new_plan
from app.services.learning_inorder_recall import exposed_review_resources
from app.services.learning_topics import topic, policy_for, required_checks, variant
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_evidence import planning_facts
from app.services.learning_general_resources import (exposed_rule_variants, focused_verification_resources,
                                                     prepare_general, replacement_rule_resource,
                                                     reserved_verification_variants)
from app.services.learning_practice_warmups import practice_warmup
from app.services.learning_quick_partition_checks import FORMS as QUICK_CHECK_FORMS
from app.services.learning_two_evidence import check_forms, evidence_of, review_after_miss, variant_practice
from app.services.learning_verification_rules import exposed_checkpoint_structure
from app.services.learning_reading_guide import reading_body, reading_guide, repair_reading_focus
from app.services.learning_external_exercises import publish_exercise, queue_deviation
from app.services.learning_focus_guides import current_study_links, study_review_point
from app.services.mastery_service import MasteryService
from app.services.planning_client import PlanningClient
from app.services.practice_service import PracticeService

logger = logging.getLogger(__name__)

# `plan` 仅作为历史尝试的兼容键保留；旧版计划已删除，不再有新写入。
EFFECTS = ("mastery", "review", "plan", "profile", "task_progress")


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def uid():
    return str(uuid4())


class DeferredCommitSession:
    """既有服务的 commit 在当前任务事务内只 flush，最终由控制器原子提交。"""
    def __init__(self, session):
        self.session = session

    def __getattr__(self, name):
        return getattr(self.session, name)

    async def commit(self):
        await self.session.flush()


class LearningRunService:
    def __init__(self, planner=None):
        self.planner = planner or PlanningClient()

    async def _lock_student(self, db, student):
        row = (await db.execute(select(Student.stu_id).where(Student.stu_id == student).with_for_update())).first()
        if row is None:
            raise HTTPException(401, "学生不存在")

    async def _course(self, db, student, course_id):
        course = (await db.execute(select(Course).where(Course.course_id == course_id, visible(Course, student)))).scalars().first()
        if course is None or course.course_name != "数据结构":
            raise HTTPException(404, "课程不存在或不可访问")
        graph = (await db.execute(select(KgGraph).where(KgGraph.id == course.kg_id, visible(KgGraph, student)))).scalars().first()
        if graph is None:
            raise HTTPException(404, "课程图谱不存在或不可访问")
        if graph.status != "completed":
            raise HTTPException(409, "课程图谱尚未就绪")
        return course

    async def _run(self, db, student, run_id, lock=False):
        query = select(LearningRun).where(LearningRun.id == run_id, LearningRun.stu_id == student).execution_options(populate_existing=True)
        row = (await db.execute(query.with_for_update() if lock else query)).scalars().first()
        if row is None:
            raise HTTPException(404, "学习任务不存在")
        await self._course(db, student, row.course_id)
        return row

    async def _state(self, db, student, course_id):
        state = await db.get(LearnerCourseState, (student, course_id), populate_existing=True)
        preference = await PreferenceService().get(student, db)
        if state is None:
            state = LearnerCourseState(stu_id=student, course_id=course_id, evidence_version=0,
                                       snapshot_version=0, personalization=preference.personalization)
            db.add(state)
            await db.flush()
        elif state.personalization != preference.personalization:
            state.personalization = preference.personalization
            state.snapshot_version += 1
        return state

    async def _catalog(self, db, run):
        if run.scope.startswith("node:"):
            from app.services.learning_target_service import LearningTargetService
            await LearningTargetService().verify_node(db, run.course_id, run.node_uid, run.node_name)
            return SimpleNamespace(kg_id=run.kg_id, node_uid=run.node_uid, node_name=run.node_name, revision=0)
        catalog = await verify_catalog(db, run.course_id, run.scope)
        if (run.kg_id, run.node_uid, run.node_name) != (catalog.kg_id, catalog.node_uid, catalog.node_name):
            raise HTTPException(409, "任务绑定的课程图身份已变化")
        return catalog

    async def _resources(self, db, course_id, scope=SCOPE):
        rows = list((await db.execute(select(LearningResource).where(LearningResource.course_id == course_id, LearningResource.scope == scope).order_by(LearningResource.code).execution_options(populate_existing=True))).scalars().all())
        if not rows or (not scope.startswith("node:") and len(rows) > 100):
            raise HTTPException(409, "本专题审核资源数量不符合接入要求")
        for row in rows:
            if not row.reviewed or row.scope != scope or resource_version(row) != row.version:
                raise HTTPException(409, "资源内容或审核版本已变化，需要重新审核")
        return rows

    async def _resource(self, db, run, activity):
        row = await db.get(LearningResource, activity.resource_id, populate_existing=True)
        if row is None or row.course_id != run.course_id or row.scope != run.scope or not row.reviewed:
            raise HTTPException(409, "活动资源已不可用")
        if row.version != activity.resource_version or row.version != resource_version(row):
            raise HTTPException(409, "活动资源版本已变化，请重新规划")
        await self._validate_bound_resource(db, run, row)
        return row

    async def _run_resources(self, db, run):
        inputs = run.planning_input or {}
        if "bound_resources" not in inputs:
            return [row for row in await self._resources(db, run.course_id, run.scope)
                    if not (row.content or {}).get("method")]
        versions = inputs["bound_resources"]
        return list((await db.execute(select(LearningResource).where(
            LearningResource.id.in_(list(versions)), LearningResource.course_id == run.course_id,
            LearningResource.scope == run.scope, LearningResource.reviewed.is_(True),
        ).order_by(LearningResource.code).execution_options(populate_existing=True))).scalars().all())

    async def _validate_bound_resource(self, db, run, row):
        inputs = run.planning_input or {}
        if "bound_resources" not in inputs:
            if (row.content or {}).get("method"):
                raise HTTPException(409, "活动资源不属于本任务方法")
            return
        method = inputs.get("general_method")
        capability = inputs.get("goal_capability")
        if (inputs["bound_resources"].get(row.id) != row.version or
                (row.content or {}).get("method") != method or resource_version(row) != row.version):
            raise HTTPException(409, "资源与本次确认的活动或方法不一致")
        from app.services.learning_goal_capabilities import FOCUS_BY_ID
        if capability and row.kind == "question" and (
                "independent_check" in row.modes or method or capability["capability_id"] in FOCUS_BY_ID):
            source = row.content.get("source", {})
            if (not capability.get("rule_id") or source.get("rule_id") != capability["rule_id"]
                    or method and source.get("instance", {}).get("method") != method):
                raise HTTPException(409, "此题不覆盖已确认能力的验证规则")
        elif method and row.kind == "question":
            from app.services.learning_verification_rules import method_rule_id
            source = row.content.get("source", {})
            rule_id = method_rule_id(inputs["target"]["capability_id"], method)
            allowed_rules = {rule_id, "tree.huffman_wpl.huffman_code.v1"} if method == "huffman_code" else {rule_id}
            if not rule_id or source.get("rule_id") not in allowed_rules or source.get("instance", {}).get("method") != method:
                raise HTTPException(409, "此题不覆盖已确认的方法，不能用于练习或独立验证")
        if row.kind == "material":
            from app.models.document_chunk import DocumentChunkRow
            from app.services.learning_general_resources import (
                _clean_textbook_body, _merge_textbook_bodies, reading_excerpt,
            )
            source = row.content.get("source", {})
            anchor = source.get("anchor")
            if capability and anchor not in capability.get("materials", []):
                raise HTTPException(409, "教材不属于已确认能力的来源")
            chunk_ids = source.get("chunk_ids") or [source.get("chunk_id")]
            chunks = list((await db.execute(select(DocumentChunkRow).where(
                DocumentChunkRow.id.in_(chunk_ids),
                DocumentChunkRow.kg_graph_id == run.kg_id,
                visible(DocumentChunkRow, run.stu_id),
            ).order_by(DocumentChunkRow.id).execution_options(populate_existing=True))).scalars().all())
            section_name = anchor["section_name"] if anchor else inputs["target"]["section_name"]
            usable = []
            for chunk in chunks:
                metadata = chunk.chunk_metadata or {}
                if (not str(metadata.get("source") or "").endswith("数据结构教材.md")
                        or section_name not in str(metadata.get("chapter_path") or "")):
                    raise HTTPException(409, "教材不可见或内容已变化，请重新核对目标")
                if anchor:
                    from app.services.learning_goal_capabilities import select_excerpt
                    body = select_excerpt(chunk.chunk_text or "", anchor["excerpt"])
                else:
                    body = reading_excerpt(chunk.chunk_text or "", method or "")
                if not body:
                    raise HTTPException(409, "教材不可见或内容已变化，请重新核对目标")
                usable.append((chunk, body))
            expected = (_merge_textbook_bodies(usable, section_name)
                        if source.get("chunk_ids") and usable
                        else _clean_textbook_body(usable[0][1], section_name) if usable else "")
            # 兼容旧任务：旧单切片资源保存的是未清洗正文，不清洗也能继续。
            accepted = {expected}
            if usable and not source.get("chunk_ids"):
                accepted.add(usable[0][1])
            if len(chunks) != len([item for item in chunk_ids if item]) or row.content.get("body") not in accepted:
                raise HTTPException(409, "教材不可见或内容已变化，请重新核对目标")

    async def _activities(self, db, run):
        return list((await db.execute(select(LearningActivity).where(LearningActivity.run_id == run.id,
                    LearningActivity.stu_id == run.stu_id).order_by(LearningActivity.position).execution_options(populate_existing=True))).scalars().all())

    async def _current(self, db, run):
        return next((a for a in await self._activities(db, run) if a.status in ("pending", "in_progress")), None)

    async def _command(self, db, student, run_id, kind, body):
        content = body.model_dump()
        if kind == 'create':
            for field in ('source', 'confirmed_goal'):
                if content.get(field) is None:
                    content.pop(field, None)
            if content.get("planning_mode") == "agent":
                content.pop("planning_mode", None)
        # 新的可选前文不能改变历史独立提问的命令指纹。
        if kind.startswith('tutor:') and content.get('reply_to_id') is None:
            content.pop('reply_to_id', None)
        fingerprint = digest(dict(run_id=run_id, kind=kind, body=content))
        existing = await db.get(LearningCommand, (student, body.request_id))
        if existing and (existing.payload_hash != fingerprint or existing.kind != kind):
            raise HTTPException(409, "请求标识已用于其他操作，请勿改写重试内容")
        return existing, fingerprint

    def _save_command(self, db, student, run, kind, body, fingerprint, **result):
        db.add(LearningCommand(stu_id=student, request_id=body.request_id, run_id=run.id,
                               kind=kind, payload_hash=fingerprint, result=result))

    def _version(self, run, expected):
        if run.version != expected:
            raise HTTPException(409, "任务已有更新，请读取最新状态再操作")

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

    @staticmethod
    def _checkpoint_outcome(run, policy, activities, attempts, resources):
        method = CAPABILITY_METHODS.get(policy.get("capability_id"))
        if not method or run.status not in ("completed", "ended", "blocked"):
            return None
        proofs = set()
        tested_actions = {}
        last_wrong = None
        for activity in activities:
            attempt = attempts.get(activity.id)
            resource = resources.get(activity.resource_id)
            if (not attempt or attempt.status != "synced" or not resource or not resource.reviewed
                    or not (resource.version == attempt.resource_version == activity.resource_version)
                    or checkpoint_method(resource.content) != method):
                continue
            if attempt.correct is False:
                issue = checkpoint_issue(resource.content, attempt.answer)
                if issue:
                    last_wrong = {"attempt_id": attempt.id, "label": issue.label, "observation": issue.observation}
            elif attempt.correct and not attempt.assisted and activity.mode == "independent_check" \
                    and activity.status == "completed" and variant(resource):
                proofs.add(variant(resource))
                instance = resource.content["source"]["instance"]
                targeted = FOCUSED_PROOFS.get(resource.content.get("checkpoint_skill"))
                key = "next" if method == "kmp_next" else instance.get("ask")
                if targeted:
                    tested_actions[targeted[0]] = targeted[1]
                elif key in CHECKED_ACTIONS[method]:
                    tested_actions[key] = CHECKED_ACTIONS[method][key]
        needed = required_checks(run)
        verified = run.phase == "verified" and needed > 0 and len(proofs) >= needed
        actions = CHECKED_ACTIONS[method]
        verified_actions = "、".join(tested_actions.values())
        untested = "、".join(label for key, label in actions.items() if key not in tested_actions)
        if verified:
            pending = (f"这组题还没有验证「{untested}」。" if untested
                       else "隔一段时间能否保持这项能力，还需要复习验证。")
            next_action = (f"按学习路线继续。下次复习优先核对「{untested}」。" if untested
                           else "按学习路线继续。复习到期时再用一道新题检验。")
        elif needed > len(proofs):
            pending = f"还缺 {needed - len(proofs)} 道未受助新题的正确作答。"
            next_action = "继续完成未验证的题；有卡点时先回看相应检查值。"
        else:
            pending = "尚无完整的独立验证结论。"
            next_action = "回到学习路线，选择适合的后续验证。"
        return {"method": method, "last_difficulty": last_wrong,
                "verified_action": verified_actions if verified else None, "unverified": pending,
                "next_action": next_action, "passed": len(proofs), "required": needed}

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
        if activity_ids:
            await db.execute(delete(LearningExposure).where(LearningExposure.activity_id.in_(activity_ids)))
        await db.execute(delete(LearningAttempt).where(LearningAttempt.run_id == run.id))
        await db.execute(delete(LearningActivity).where(LearningActivity.run_id == run.id))
        await db.delete(run)
        await db.commit()
        return {"deleted": True, "run_id": run_id}

    async def create(self, db, student, body):
        await self._lock_student(db, student)
        prior, fingerprint = await self._command(db, student, None, "create", body)
        if prior:
            return await self.read(db, student, prior.run_id)
        course = await self._course(db, student, body.course_id)
        if body.confirmed_goal:
            from app.services.learning_confirmed_goal import bind_confirmed_route, current_confirmation, owned_session
            ref = body.confirmed_goal
            session = await owned_session(db, student, ref.session_id)
            confirmed = await current_confirmation(db, session, ref.version)
            if body.source or session.course_id != body.course_id:
                raise HTTPException(409, "任务课程或来源与已确认目标不一致")
            binding = await bind_confirmed_route(db, student, course, session.id, confirmed)
            step = binding.route.next_step
            if not step or step.scope != body.scope or step.state != "start":
                raise HTTPException(409, "当前范围不能开始新任务，请按已确认路线的下一步继续")
            requested_action = body.confirmed_goal.action_option_id
            requested_method = body.confirmed_goal.method
            if requested_action is not None and step.action_option_id != requested_action:
                raise HTTPException(409, "当前不是所选安排的下一步")
            if requested_method is not None and (step.method or "") != requested_method:
                raise HTTPException(409, "当前不是所选方法的下一步")
            if step.action_option_id and (confirmed.selections or step.capability) and requested_action is None:
                raise HTTPException(409, "请从已确认路线选择具体安排")
            from app.services.learning_goal_contract_service import LearningGoalContractService

            goal_contract = await LearningGoalContractService().ensure(
                db, student, course, session.id, confirmed, binding.route,
            )
            return await self._create_general(
                db, student, body, course, fingerprint,
                confirmed, binding.candidate, binding.inputs, step,
                goal_contract_id=goal_contract.id,
                goal_anchor_id=LearningGoalContractService.anchor_for_step(goal_contract, step),
            )
        if body.scope.startswith("node:"):
            from app.services.learning_goal_focus import FOCUSED_TARGETS, doubly_method, known_focus_gaps
            from app.services.learning_goal_plan import METHODS
            if (any(pattern.search(body.goal) for pattern in METHODS.values())
                    or known_focus_gaps(body.goal) or any(item.pattern.search(body.goal) for item in FOCUSED_TARGETS)
                    or "双链表" in body.goal and doubly_method(body.goal)):
                raise HTTPException(409, "细目标请先在学习目标入口核对并确认")
            if body.source:
                raise HTTPException(422, "通用目标暂不支持卡点/技能树/复习/计划项来源")
            return await self._create_general(db, student, body, course, fingerprint)
        topic(body.scope)
        catalog = await verify_catalog(db, body.course_id, body.scope)
        await self._resources(db, body.course_id, body.scope)
        source = None
        if body.source:
            from app.services.learning_run_source import prepare_ref
            _, source = await prepare_ref(db, student, body.course_id, body.source.model_dump())
            if (source['version'], source['course_id'], source['scope']) != (body.source.version, body.course_id, body.scope):
                raise HTTPException(409, '来源版本、课程或专题与本次目标不一致，请重新核对来源')
        from app.services.learning_agent_budget import new_policy
        run = LearningRun(id=uid(), stu_id=student, course_id=body.course_id, goal=body.goal, scope=body.scope, agent_policy=new_policy(),
                          minutes=body.minutes, kg_id=catalog.kg_id, node_name=catalog.node_name, node_uid=catalog.node_uid,
                          version=1, goal_version=1, planning_requests=0, status="planning", phase="planning", gaps=[])
        db.add(run)
        await db.flush()
        self._save_command(db, student, run, "create", body, fingerprint, **({'source': source} if source else {}))
        payload = await self._prepare(db, run, body.request_id, mode=body.planning_mode)
        await db.commit()
        if payload is not None:
            await self._call_planner(db, student, run.id, payload)
        return await self.read(db, student, run.id)

    async def _create_general(self, db, student, body, course, fingerprint,
                              confirmed=None, candidate=None, prepared=None, step=None,
                              goal_contract_id: str | None = None,
                              goal_anchor_id: str | None = None):
        """通用任务：已确认 UID + 教材/练习快照 + 确定性安排，不调用模型。"""
        from app.schemas.learning_target import ResolveTarget
        from app.services.learning_agent_budget import new_policy
        from app.services.learning_target_service import LearningTargetService

        node_uid = body.scope.split(":", 1)[1].strip()
        if not node_uid:
            raise HTTPException(422, "通用范围缺少节点 UID")
        if confirmed is None:
            resolution = await LearningTargetService().resolve_course(
                db, course, ResolveTarget(course_id=body.course_id, goal=body.goal, node_uid=node_uid)
            )
            if resolution.status != "resolved" or not resolution.candidates:
                raise HTTPException(409, resolution.message or "当前目标不能安排通用任务")
            candidate = resolution.candidates[0]
        if not candidate or confirmed and not prepared:
            raise HTTPException(409, "缺少已确认任务的可执行安排")
        if candidate.node_uid != node_uid:
            raise HTTPException(409, "目标节点与已确认范围不一致")
        if not confirmed and candidate.capability_id == "section.2.4":
            from app.services.learning_goal_focus import doubly_method
            if doubly_method(body.goal):
                raise HTTPException(409, "双链表指针目标请先在学习目标入口核对并确认")
        goal = body.goal
        options = {}
        method = ""
        if confirmed:
            from app.services.learning_goal_focus import METHOD_NAMES
            from app.schemas.learning_goal import GoalScope
            method = step.method if step is not None else confirmed.plan.method
            capability = step.capability if step else None
            label = capability.label if capability else METHOD_NAMES[method] if method else candidate.action
            goal = f"{candidate.section_name} · {label}"
            options = {"method": method, "reading_only": confirmed.reading_only, "untimed": True,
                       "prepared": prepared}
        plan = await prepare_general(db, course, student, candidate, goal, body.minutes, body.request_id, **options)
        if confirmed:
            bound_plan = confirmed.plan
            if step is not None:
                # 多选路线按当前步骤取对应安排的完成依据，避免第二条任务沿用首项 WPL 文案。
                selection = next((item for item in confirmed.selections
                                  if item.action_option_id == step.action_option_id), None)
                bound_plan = bound_plan.model_copy(update={
                    "scope": GoalScope(
                        status="resolved", kind="section", reason="confirmed_step",
                        section_uid=candidate.section_uid or step.section_uid,
                        section_name=candidate.section_name or step.title,
                        message=f"已确认本节目标：{goal}。",
                    ),
                    "method": method,
                    "action": label,
                    "evidence": (
                        "阅读完成；未计独立通过" if capability and capability.reading_only else
                        selection.evidence if selection and selection.evidence else
                        f"两道不同且未受助的{capability.label}题"
                        if capability and method and bound_plan.clauses else bound_plan.evidence
                    ),
                    "action_options": [], "action_question": "",
                    "method_options": [], "method_question": "",
                })
            confirmed_payload = {
                **confirmed.model_dump(exclude={"plan", "capability_steps"}), "plan": bound_plan.model_dump(),
                "capability_steps": [capability.model_dump()] if capability else [],
                "session_id": body.confirmed_goal.session_id,
            }
            if step is not None and step.action_option_id:
                confirmed_payload["action_option_id"] = step.action_option_id
            plan.planning_input["confirmed_goal"] = confirmed_payload
            plan.planning_input["bound_resources"] = {row.id: row.version for row in plan.resources}
            if capability:
                plan.planning_input["goal_capability"] = capability.model_dump()
        run = LearningRun(
            id=uid(), stu_id=student, course_id=body.course_id, goal=goal,
            scope=body.scope, agent_policy=new_policy(), minutes=confirmed.minutes if confirmed else body.minutes,
            kg_id=course.kg_id, node_name=candidate.node_name, node_uid=candidate.node_uid,
            goal_contract_id=goal_contract_id, goal_anchor_id=goal_anchor_id,
            version=1, goal_version=1, planning_requests=0,
            status="awaiting_confirmation", phase="ready", gaps=[],
            proposal=plan.proposal, planning_input=plan.planning_input,
        )
        db.add(run)
        await db.flush()
        self._save_command(db, student, run, "create", body, fingerprint,
                           general={"capability_id": candidate.capability_id, "section_name": candidate.section_name})
        await db.commit()
        return await self.read(db, student, run.id)

    @staticmethod
    def _is_general(run):
        return run.scope.startswith("node:") or (
            (run.planning_input or {}).get("model_input", {}).get("schema_version") == "learning-general.v0.1"
        )

    async def _prepare(self, db, run, request_id, *, mode="agent"):
        catalog = await self._catalog(db, run)
        state = await self._state(db, run.stu_id, run.course_id)
        resources = await self._resources(db, run.course_id, run.scope)
        ids = [r.id for r in resources]
        exposures = {e.resource_id: e for e in (await db.execute(select(LearningExposure).where(
            LearningExposure.stu_id == run.stu_id, LearningExposure.resource_id.in_(ids)))).scalars().all()}
        seen = set(exposures) | await exposed_review_resources(db, run.stu_id, run.course_id)
        snapshot = dict(student_id=str(run.stu_id), course_id=str(run.course_id), snapshot_version=state.snapshot_version,
                        evidence_version=state.evidence_version, history_available=bool(exposures), personalization_enabled=state.personalization,
                        seen_resource_ids=sorted(seen), assisted_resource_ids=[key for key, e in exposures.items() if e.helped])
        candidates = [dict(candidate_id=r.id, resource_id=r.id, resource_version=r.version, course_id=str(run.course_id),
                           scope=run.scope, kind=r.kind, visibility="shared", owner_id=None, reviewed=True, allowed_modes=r.modes,
                           novelty="seen" if r.id in seen else "unseen", tree_shape_id=r.tree_shape_id,
                           estimated_minutes=r.estimated_minutes) for r in resources]
        course = await self._course(db, run.stu_id, run.course_id)
        if not course.is_public:
            for candidate in candidates:
                candidate.update(visibility="private", owner_id=str(course.owner_id))
        basis = dict(student_id=str(run.stu_id), course_id=str(run.course_id), command_request_id=request_id,
                     learning_run_id=run.id, task_version=run.version, goal_version=run.goal_version,
                     snapshot_version=state.snapshot_version, evidence_version=state.evidence_version, catalog_version=catalog.revision)
        facts, facts_digest = await planning_facts(db, run, state.personalization)
        snapshot["history_available"] = bool(exposures) or any(f["id"] == "personal:records" for f in facts)
        policy = deepcopy(topic(run.scope)["policy"])
        for candidate, resource in zip(candidates, resources):
            candidate["variant_id"] = variant(resource)
        payload = dict(model_input=dict(schema_version="learning-planning-model.v0.2", planning_input=dict(
            schema_version="learning-planning.v0.2", command_request_id=request_id,
            goal=dict(text=run.goal, scope=run.scope, scope_confirmed=True, time_budget_minutes=run.minutes),
            task=dict(learning_run_id=run.id, task_version=run.version, goal_version=run.goal_version),
            learner_snapshot=snapshot, catalog_version=catalog.revision, candidates=candidates),
            candidate_briefs=[dict(candidate_id=r.id, resource_version=r.version,
                                   summary=r.title + "；" + topic(run.scope)["focus"], difficulty=r.difficulty) for r in resources],
            facts=facts, facts_digest=facts_digest, policy=policy),
            context=dict(**basis, trace_id="learning:" + uid(), completion_policy=policy, budget=dict(model_requests=1, tool_calls=0)))
        if mode == "rules":
            payload["planning_mode"] = "rules"
            payload["context"]["budget"]["model_requests"] = 0
            run.planning_input = payload
            await self._prepare_rules_proposal(db, run, candidates, basis, payload)
            return None
        from app.services.learning_agent_budget import reserve
        await reserve(db, run, "planning", "plan:" + request_id)
        run.planning_requests += 1
        run.planning_input = payload
        run.planning_started_at = now()
        run.status, run.phase, run.proposal, run.gaps = "planning", "planning", None, []
        return payload

    async def _prepare_rules_proposal(self, db, run, candidates, basis, payload):
        """从审核目录安排活动，独立题只选未见过的不同变式。"""
        policy = policy_for(run)
        modes = expected_modes(policy, required_checks(run))
        available = sorted(candidates, key=lambda candidate: candidate["estimated_minutes"])
        chosen, variants, steps = set(), set(), []
        minutes = 0
        for mode in modes:
            candidate = next((item for item in available if item["candidate_id"] not in chosen
                              and mode in item["allowed_modes"] and (mode != "independent_check" or
                              (item["novelty"] == "unseen" and item["variant_id"]
                               and item["variant_id"] not in variants))), None)
            if candidate is None:
                break
            chosen.add(candidate["candidate_id"])
            if mode == "independent_check":
                variants.add(candidate["variant_id"])
            minutes += candidate["estimated_minutes"]
            steps.append(dict(suggestion_id=uid(), candidate_id=candidate["candidate_id"],
                              resource_version=candidate["resource_version"], mode=mode))
        reason = None
        if len(steps) != len(modes):
            reason = "审核资源或未曝光独立题不足"
        elif minutes > run.minutes:
            reason = "当前时长不足以完成该专题的必要活动"
        proposal = dict(engine="rules", decision_id=uid(), trace_id=payload["context"]["trace_id"],
                        based_on=basis, scope=run.scope, completion_policy=policy, goal_summary=topic(run.scope)["label"],
                        status="needs_resources" if reason else "proposed", activities=[] if reason else steps,
                        reasons=[reason] if reason else [], schema_version="learning-planning-model.v0.2",
                        facts_digest=payload["model_input"]["facts_digest"], strategy="follow_topic_policy",
                        evidence_ids=["scope:boundary", "evidence:limits"])
        await self._validate_proposal(db, run, proposal)
        run.proposal, run.call_record, run.planning_started_at = proposal, None, None
        run.status, run.phase = ("blocked", "needs_resources") if reason else ("awaiting_confirmation", "ready")
        run.gaps = [reason] if reason else []

    async def _call_planner(self, db, student, run_id, payload):
        try:
            result = await self.planner.plan(payload)
        except HTTPException:
            result = {"success": False, "error": {"code": "MODEL_SERVICE_UNAVAILABLE"}}
        await self._lock_student(db, student)
        run = await self._run(db, student, run_id, True)
        if run.status != "planning" or run.planning_input != payload:
            await db.commit()
            return
        from app.services.learning_planning_audit import planning_record
        if not isinstance(result, dict):
            result = dict(success=False, error=dict(code='MODEL_SERVICE_UNAVAILABLE'))
        record = planning_record(result, payload)
        run.call_record = record
        try:
            if result.get("success") is not True:
                raise HTTPException(503, (result.get("error") or {}).get("code", "MODEL_FAILED"))
            await self._validate_proposal(db, run, result.get("proposal"))
            if record.get("based_on") != result["proposal"]["based_on"] or record.get("usage", {}).get("model_requests") != 1:
                raise HTTPException(409, "MODEL_RECORD_INVALID")
            run.proposal, run.call_record = result["proposal"], record
            if run.proposal["status"] == "proposed":
                run.status, run.phase, run.gaps = "awaiting_confirmation", "ready", []
            else:
                run.status, run.phase, run.gaps = "blocked", run.proposal["status"], run.proposal["reasons"]
        except (HTTPException, KeyError, TypeError, ValueError):
            run.status, run.phase = "blocked", "planning_failed"
            run.gaps = ["规划未通过校验或来源已有变化；请重新读取并手动重新规划"]
        from app.services.learning_agent_budget import finish
        await finish(db, run, "plan:" + payload["context"]["command_request_id"], run.status, run.call_record)
        run.version += 1
        await db.commit()

    async def _validate_proposal(self, db, run, proposal):
        engine = "rules" if (run.planning_input or {}).get("planning_mode") == "rules" else "llm"
        if not isinstance(proposal, dict) or proposal.get("status") not in ("proposed", "needs_resources", "needs_clarification") or proposal.get("engine") != engine:
            raise HTTPException(409, "MODEL_PLAN_INVALID")
        payload = run.planning_input
        expected = {k: v for k, v in payload["context"].items() if k not in ("trace_id", "completion_policy", "budget")}
        if (proposal.get("based_on") != expected or proposal.get("trace_id") != payload["context"]["trace_id"]
                or proposal.get("scope") != run.scope or proposal.get("completion_policy") != policy_for(run)):
            raise HTTPException(409, "MODEL_BASIS_INVALID")
        catalog = await self._catalog(db, run)
        state = await self._state(db, run.stu_id, run.course_id)
        if (state.snapshot_version, state.evidence_version, catalog.revision) != (expected["snapshot_version"], expected["evidence_version"], expected["catalog_version"]):
            raise HTTPException(409, "建议生成后来源状态已变化")
        generic = payload["model_input"]["schema_version"] == "learning-planning-model.v0.2"
        if generic:
            if policy_for(run) != topic(run.scope)["policy"]:
                raise HTTPException(409, "专题策略已有更新，待采纳建议需要重新规划")
            facts, current_digest = await planning_facts(db, run, state.personalization)
            evidence_ids = proposal.get("evidence_ids")
            if (proposal.get("schema_version") != "learning-planning-model.v0.2" or
                    proposal.get("facts_digest") != current_digest or current_digest != payload["model_input"]["facts_digest"] or
                    proposal.get("strategy") != "follow_topic_policy" or not isinstance(evidence_ids, list) or not evidence_ids or
                    any(not isinstance(item, str) for item in evidence_ids) or len(set(evidence_ids)) != len(evidence_ids) or
                    not set(evidence_ids) <= {f["id"] for f in facts}):
                raise HTTPException(409, "个人事实已变化或规划引用了不存在的证据，请重新规划")
        if proposal["status"] != "proposed":
            reasons = proposal.get("reasons")
            if proposal.get("activities") != [] or not isinstance(reasons, list) or not 1 <= len(reasons) <= 10 or any(not isinstance(r, str) or not r.strip() or len(r) > 500 for r in reasons):
                raise HTTPException(409, "缺口结果格式不符合要求")
            return
        if proposal.get("reasons") != []:
            raise HTTPException(409, "有效安排不能包含未解决缺口")
        resources = {r.id: r for r in await self._resources(db, run.course_id, run.scope)}
        steps = proposal.get("activities", [])
        validate_new_plan(run, steps, message="活动组成不符合本专题的学习和独立验证策略")
        used, suggestions, shapes, total = set(), set(), set(), 0
        for step in steps:
            resource = resources.get(step.get("candidate_id"))
            if (resource is None or step.get("resource_version") != resource.version or step["mode"] not in resource.modes
                    or resource.id in used or step.get("suggestion_id") in suggestions or not step.get("suggestion_id")):
                raise HTTPException(409, "候选身份、用途或版本不符合要求")
            used.add(resource.id)
            suggestions.add(step["suggestion_id"])
            total += resource.estimated_minutes
            if step["mode"] == "independent_check":
                exposure = await db.get(LearningExposure, (run.stu_id, resource.id))
                if (exposure or resource.id in await exposed_review_resources(db, run.stu_id, run.course_id)
                        or not variant(resource) or variant(resource) in shapes):
                    raise HTTPException(409, "独立验证题已见、用过帮助或变式重复")
                shapes.add(variant(resource))
        if total > run.minutes:
            raise HTTPException(409, "安排超出约定时间")

    async def _validate_general_proposal(self, db, run, proposal):
        if not isinstance(proposal, dict) or proposal.get("status") != "proposed" or proposal.get("engine") != "deterministic":
            raise HTTPException(409, "GENERAL_PLAN_INVALID")
        if proposal.get("scope") != run.scope or proposal.get("completion_policy") != policy_for(run):
            raise HTTPException(409, "通用安排依据已变化，请重新确认目标")
        policy = policy_for(run)
        steps = proposal.get("activities", [])
        validate_new_plan(run, steps, message="活动组成不符合通用学习策略", default_prefix=("learn",))
        resources = {row.id: row for row in await self._run_resources(db, run)}
        planning = run.planning_input or {}
        scoped_rule = (planning.get("goal_capability") or {}).get("capability_id")
        from app.services.learning_goal_capabilities import FOCUS_BY_ID
        seen_variants = (await exposed_rule_variants(db, run.stu_id, run.course_id)
                         if planning.get("general_method") or planning.get("study_points") or scoped_rule in FOCUS_BY_ID
                         or policy_for(run).get("capability_id") in CAPABILITY_METHODS
                         else set())
        used, suggestions, shapes, total = set(), set(), set(), 0
        for step in steps:
            resource = resources.get(step.get("candidate_id"))
            if (resource is None or step.get("resource_version") != resource.version
                    or step.get("mode") not in resource.modes or resource.id in used
                    or step.get("suggestion_id") in suggestions or not step.get("suggestion_id")):
                raise HTTPException(409, "通用候选身份、用途或版本不符合要求")
            used.add(resource.id)
            await self._validate_bound_resource(db, run, resource)
            suggestions.add(step["suggestion_id"])
            total += resource.estimated_minutes
            if step.get("mode") == "independent_check":
                exposure = await db.get(LearningExposure, (run.stu_id, resource.id))
                if (exposure or not variant(resource) or variant(resource) in shapes
                        or variant(resource) in seen_variants
                        or exposed_checkpoint_structure(resource.content.get("source"), seen_variants)):
                    raise HTTPException(409, "通用验证题已见、用过帮助或变式重复")
                shapes.add(variant(resource))
        if total > run.minutes and not (run.planning_input or {}).get("confirmed_goal"):
            raise HTTPException(409, "安排超出约定时间")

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
            from app.services.learning_run_source import validate
            await validate(db, run)
            ref = (run.planning_input or {}).get("confirmed_goal")
            if ref:
                from app.services.learning_confirmed_goal import route_for_version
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
            from app.services.learning_run_source import validate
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
        await db.commit()
        if payload:
            await self._call_planner(db, student, run_id, payload)
        return await self.read(db, student, run_id)

    async def _owned_activity(self, db, student, activity_id):
        activity = (await db.execute(select(LearningActivity).where(LearningActivity.id == activity_id,
                     LearningActivity.stu_id == student))).scalars().first()
        if activity is None:
            raise HTTPException(404, "活动不存在")
        return activity

    async def _activity_command(self, db, student, activity_id, kind, body):
        await self._lock_student(db, student)
        activity = await self._owned_activity(db, student, activity_id)
        run = await self._run(db, student, activity.run_id, True)
        prior, fingerprint = await self._command(db, student, run.id, kind + ":" + activity_id, body)
        if prior:
            return run, activity, prior, fingerprint
        self._version(run, body.expected_version)
        current = await self._current(db, run)
        if run.status != "active" or current is None or current.id != activity.id:
            raise HTTPException(409, "当前不是此活动的执行时点")
        await self._catalog(db, run)
        return run, activity, prior, fingerprint

    async def enter(self, db, student, activity_id, body):
        run, activity, prior, fingerprint = await self._activity_command(db, student, activity_id, "enter", body)
        resource = await self._resource(db, run, activity)
        if not prior:
            exposure = await db.get(LearningExposure, (student, resource.id))
            from app.services.learning_goal_capabilities import FOCUS_BY_ID
            planning = run.planning_input or {}
            scoped_rule = (planning.get("goal_capability") or {}).get("capability_id")
            cross_mode_seen = False
            if activity.mode == "independent_check" and (
                planning.get("general_method") or planning.get("study_points") or scoped_rule in FOCUS_BY_ID
                or policy_for(run).get("capability_id") in CAPABILITY_METHODS
            ):
                seen = await exposed_rule_variants(db, student, run.course_id, except_activity=activity.id)
                cross_mode_seen = (variant(resource) in seen
                                   or exposed_checkpoint_structure(resource.content.get("source"), seen))
            review_seen = resource.id in await exposed_review_resources(db, student, run.course_id)
            if activity.mode == "independent_check" and (review_seen or cross_mode_seen or (exposure and exposure.activity_id != activity.id)):
                activity.status = "replaced"
                await self._replacement(db, run, activity)
                await self._advance(db, run)
                run.version += 1
                self._save_command(db, student, run, "enter:" + activity_id, body, fingerprint, replaced=True)
                await db.commit()
                return {"run": await self.read(db, student, run.id), "content": None, "notice": "该题已在其他活动中看过，已重新选择验证题"}
            if exposure is None:
                db.add(LearningExposure(stu_id=student, resource_id=resource.id, activity_id=activity.id, helped=False))
                state = await self._state(db, student, run.course_id)
                state.evidence_version += 1
                state.snapshot_version += 1
            if resource.kind == "question":
                attempt = (await db.execute(select(LearningAttempt).where(LearningAttempt.activity_id == activity.id,
                           LearningAttempt.stu_id == student))).scalars().first()
                if attempt is None:
                    db.add(LearningAttempt(id=uid(), stu_id=student, run_id=run.id, activity_id=activity.id,
                           resource_id=resource.id, resource_version=resource.version, status="open", assisted=False, effects={}))
            activity.status = "in_progress"
            run.version += 1
            self._save_command(db, student, run, "enter:" + activity_id, body, fingerprint)
            await db.commit()
        elif prior.result.get("replaced"):
            return {"run": await self.read(db, student, run.id), "content": None, "notice": "该活动已换为新题"}
        # 任何内容发出前，首次曝光事务已经提交；独立题绝不附答案、解析或提示。
        content = self._reading_content(run, activity, resource) if resource.kind == "material" else self._question_content(activity, resource)
        if activity.mode == "practice" and (warmup := practice_warmup(run)):
            if not any(item.mode == "practice" and item.position < activity.position
                       for item in await self._activities(db, run)):
                content["practice_warmup"] = warmup
        if review := self._checkpoint_review(run, await self._activities(db, run), activity):
            content["checkpoint_review"] = review
        return {"run": await self.read(db, student, run.id), "content": content, "notice": ""}

    @staticmethod
    def _checkpoint_review(run, activities, activity):
        """只把最近一次检查点反馈带到其后的第一项阅读/练习，不进入独立验证。"""
        if activity.mode not in ("learn", "practice"):
            return None
        feedback = (run.planning_input or {}).get("checkpoint_feedback") or {}
        source_id = feedback.get("activity_id")
        if not source_id:
            return None
        source = next((item for item in activities if item.id == source_id), None)
        if source is None:
            return None
        following = sorted((item for item in activities if item.position > source.position),
                           key=lambda item: item.position)
        first = next((item for item in following
                      if item.mode in ("learn", "practice", "independent_check")), None)
        if first is None or first.id != activity.id:
            return None
        return {
            "label": feedback.get("label", ""),
            "hint": feedback.get("hint", ""),
            "attempt_id": feedback.get("attempt_id", ""),
        }

    @staticmethod
    def _reading_content(run, activity, resource):
        guide = reading_guide(run, resource)
        content = dict(body=reading_body(run, resource), reading_guide=guide)
        if activity.position == 0 and not guide.get("prediction") and (check := practice_warmup(run)):
            content["reading_check"] = check
        if (run.planning_input or {}).get("general_method") == "huffman_code":
            from app.services.learning_section_rules import huffman_worked_example
            content["worked_example"] = huffman_worked_example(run.id)
        if resource.content.get("source", {}).get("anchor", {}).get("role") == "primary":
            from app.services.learning_focus_guides import focus_guide
            focus_id = ((run.planning_input or {}).get("goal_capability") or {}).get("capability_id")
            if guide := focus_guide(focus_id):
                content["public_guide"] = guide
        study_points = (run.planning_input or {}).get("study_points")
        if activity.position == 0 and study_points:
            content["study_points"] = current_study_links(study_points)
        return content

    @staticmethod
    def _question_content(activity, resource, *, reviewed=False):
        content = {"question_description": resource.content["question_description"],
                   "question_options": resource.content["question_options"]}
        if resource.content.get("answer_fields"):
            content["answer_fields"] = resource.content["answer_fields"]
            content["diagram"] = resource.content.get("diagram")
            if resource.content.get("field_input") == "integer":
                content["field_input"] = "integer"
        if resource.content.get("external_exercise"):
            content["external_exercise"] = publish_exercise(
                resource.content["external_exercise"], include_links=reviewed or activity.mode != "independent_check")
        if activity.mode == "practice" and (partition := resource.content.get("quick_partition_practice")):
            content["quick_partition_practice"] = {
                "values": partition["values"], "instructions": partition["instructions"],
            }
        if activity.mode == "independent_check" and (verification := resource.content.get("quick_partition_verification")):
            content["quick_partition_verification"] = verification
        if activity.mode == "independent_check" and (evidence := evidence_of(resource.content)):
            content["verification_evidence"] = evidence
        return content

    async def review_activity(self, db, student, activity_id):
        """回看已读材料和已提交回执，与当前任务执行分开。"""
        await self._lock_student(db, student)
        activity = await self._owned_activity(db, student, activity_id)
        run = await self._run(db, student, activity.run_id)
        await require_answer_tool_access(db, student)
        if activity.mode == "learn" and activity.status == "completed":
            resource = await self._resource(db, run, activity)
            return {"kind": "reading", "content": self._reading_content(run, activity, resource)}

        attempt = await db.scalar(select(LearningAttempt).where(
            LearningAttempt.stu_id == student, LearningAttempt.run_id == run.id,
            LearningAttempt.activity_id == activity.id, LearningAttempt.status.in_(("graded", "synced")),
        ))
        if attempt is None:
            raise HTTPException(409, "完成阅读或提交作答后才能回看这一步。")
        result = {"kind": "answer", "receipt": self._receipt(attempt), "student_answer": attempt.answer}
        try:
            resource = await self._resource(db, run, activity)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            return {**result, "notice": "原题资料已变更，仍可查看当时提交的答案和结果。"}
        if resource.id != attempt.resource_id or resource.version != attempt.resource_version:
            return {**result, "notice": "原题资料已变更，仍可查看当时提交的答案和结果。"}
        feedback = self._general_diagnosis(resource, attempt)
        return {**result, "content": self._question_content(activity, resource, reviewed=True),
                "student_answer": feedback["student_answer_text"], "correct_answer": feedback["correct_answer_text"],
                "explanation": feedback["explanation"]}

    async def acknowledge(self, db, student, activity_id, body):
        run, activity, prior, fingerprint = await self._activity_command(db, student, activity_id, "acknowledge", body)
        if not prior:
            if activity.mode != "learn" or activity.status != "in_progress":
                raise HTTPException(409, "请先阅读当前学习资料")
            await self._resource(db, run, activity)
            activity.status = "completed"
            run.version += 1
            await self._advance(db, run)
            self._save_command(db, student, run, "acknowledge:" + activity_id, body, fingerprint)
            await db.commit()
        return await self.read(db, student, run.id)

    async def _attempt(self, db, student, attempt_id, lock=False):
        # 分阶段提交释放行锁后，其他请求可能已完成回补；必须覆盖本会话旧的 graded 缓存。
        query = select(LearningAttempt).where(LearningAttempt.id == attempt_id, LearningAttempt.stu_id == student).execution_options(populate_existing=True)
        attempt = (await db.execute(query.with_for_update() if lock else query)).scalars().first()
        if attempt is None:
            raise HTTPException(404, "作答尝试不存在")
        run = await self._run(db, student, attempt.run_id, lock)
        activity = await db.get(LearningActivity, attempt.activity_id)
        return attempt, run, activity

    async def help(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        prior, fingerprint = await self._command(db, student, run.id, "help:" + attempt_id, body)
        resource = await self._resource(db, run, activity)
        if not prior:
            self._version(run, body.expected_version)
            current = await self._current(db, run)
            if run.status != "active" or attempt.status != "open" or current is None or current.id != activity.id:
                raise HTTPException(409, "此尝试当前不能请求提示")
            exposure = await db.get(LearningExposure, (student, resource.id))
            if exposure is None:
                raise HTTPException(409, "请先进入此活动")
            attempt.assisted, exposure.helped = True, True
            state = await self._state(db, student, run.course_id)
            state.evidence_version += 1
            state.snapshot_version += 1
            run.version += 1
            self._save_command(db, student, run, "help:" + attempt_id, body, fingerprint)
            await db.commit()
        hint = resource.content["hint"]
        if resource.review_source == "general-bank-v2026-11-08":
            # 旧题库的 hint 实际上可能是完整解析，练习中的提示只引导找条件。
            hint = "先找出题目限定的结构、输入和要求的结果，再用对应规则逐项检查。提交后可以查看完整推导。"
        return {"run": await self.read(db, student, run.id), "hint": hint}

    async def submit(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        prior, fingerprint = await self._command(db, student, run.id, "submit:" + attempt_id, body)
        if not prior:
            self._version(run, body.expected_version)
            current = await self._current(db, run)
            if run.status != "active" or attempt.status != "open" or current is None or current.id != activity.id:
                raise HTTPException(409, "当前尝试不能重复提交或越过活动顺序")
            await self._catalog(db, run)
            resource = await self._resource(db, run, activity)
            answer = body.answer.strip().upper()
            fields = resource.content.get("answer_fields")
            if fields:
                answers = [part.strip() for part in answer.split(",")]
                exercise = resource.content.get("external_exercise") or {}
                form = exercise.get("form")
                if form == "circular_trace":
                    if len(answers) != len(fields) or any(not re.fullmatch(r"[0-9]", part) for part in answers):
                        raise HTTPException(422, "请为每个检查点填写三个 0 到 9 的整数")
                elif form == "tree_order":
                    nodes = {node["id"] for node in resource.content["diagram"]["nodes"]}
                    if len(answers) != len(nodes) or set(answers) != nodes:
                        raise HTTPException(422, "请按访问顺序填写所有节点，每个节点一次")
                elif resource.content.get("field_input") == "integer":
                    if len(answers) != len(fields) or any(not re.fullmatch(r"[0-9]{1,2}", part) for part in answers):
                        raise HTTPException(422, "请为每个检查值填写一个 0 到 99 的整数")
                    answers = [str(int(part)) for part in answers]
                    reasons = (resource.content.get("quick_partition_verification") or {}).get("reasons")
                    if reasons and answers[-1] not in reasons:
                        raise HTTPException(422, "请选择一个有效的停位依据")
                elif len(answers) != len(fields) or any(not re.fullmatch(r"[01]{1,16}", part) for part in answers):
                    raise HTTPException(422, "请为每个字符填写一串由 0 和 1 组成的编码")
                answer = ",".join(answers)
            elif answer not in ("A", "B", "C", "D"):
                raise HTTPException(422, "请选择一个有效选项")
            prior_question = (await db.execute(select(LearningAttempt.question_id).where(LearningAttempt.stu_id == student,
                LearningAttempt.resource_id == resource.id, LearningAttempt.question_id.is_not(None)).limit(1))).scalar_one_or_none()
            question = await db.get(Question, prior_question) if prior_question else None
            if question is None:
                question = Question(**{key: resource.content[key] for key in ("question_description", "question_options", "question_answer", "question_type", "question_explanation")},
                    question_difficulty=resource.difficulty, course_id=run.course_id, kg_id=run.kg_id, kg_node_name=run.node_name,
                    kg_node_uid=run.node_uid, owner_id=student, is_public=False)
                db.add(question)
                await db.flush()
            elif any(getattr(question, key) != resource.content[key] for key in ("question_description", "question_options", "question_answer", "question_type", "question_explanation")) or (question.kg_id, question.kg_node_uid) != (run.kg_id, run.node_uid):
                raise HTTPException(409, "原题身份或内容已变化，不能使用过期题目判分")
            # 题目只在首次提交时进入本人题库；此前所有展示都经受控资源口并已记录曝光。
            exposure = await db.get(LearningExposure, (student, resource.id))
            assisted = attempt.assisted or exposure.helped
            data = ExerciseRecordCreate(question_id=question.question_id, course_id=run.course_id, question_type=question.question_type,
                question_difficulty=question.question_difficulty, do_stu_answer=answer, hint_level=1 if assisted else 0, used_lecture=False)
            record = await PracticeService().submit_exercise(student, data, db, commit=False, apply_effects=False)
            attempt.question_id, attempt.exercise_record_id = question.question_id, record.do_id
            correct = record.do_score == 10.0 if fields else record.do_isTrue
            attempt.answer, attempt.correct, attempt.score, attempt.assisted = answer, correct, record.do_score, assisted
            attempt.status, attempt.submitted_at = "graded", now()
            attempt.effects = {"answer_saved": "success", "grading": "success", **{name: "pending" for name in EFFECTS}}
            run.version += 1
            run.phase = "sync_pending"
            state = await self._state(db, student, run.course_id)
            state.evidence_version += 1
            state.snapshot_version += 1
            self._save_command(db, student, run, "submit:" + attempt_id, body, fingerprint, attempt_id=attempt.id)
            await db.commit()
        await self.recover(db, student, attempt_id)
        return await self.attempt_result(db, student, attempt_id)

    async def replace_assisted_check(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        kind = "replace:" + attempt_id
        prior, fingerprint = await self._command(db, student, run.id, kind, body)
        if not prior:
            self._version(run, body.expected_version)
            current = await self._current(db, run)
            if (run.status != "active" or current is None or current.id != activity.id
                    or activity.mode != "independent_check" or attempt.status != "open" or not attempt.assisted):
                raise HTTPException(409, "只有当前已使用帮助的独立验证题可以直接换题")
            await self._catalog(db, run)
            activity.status = attempt.status = "replaced"
            await self._replacement(db, run, activity)
            await self._advance(db, run)
            run.version += 1
            self._save_command(db, student, run, kind, body, fingerprint, attempt_id=attempt.id)
            await db.commit()
        return await self.read(db, student, run.id)

    async def attempt_result(self, db, student, attempt_id):
        attempt, run, activity = await self._attempt(db, student, attempt_id)
        result = {"run": await self.read(db, student, run.id), "receipt": self._receipt(attempt)}
        if attempt.status in ("graded", "synced"):
            resource = await db.get(LearningResource, activity.resource_id)
            result["explanation"] = resource.content["question_explanation"] if resource and resource.version == attempt.resource_version else "原资源已更新，保留当次判分回执"
            if resource is not None and resource.version == attempt.resource_version and self._is_general(run):
                diagnosis = self._general_diagnosis(resource, attempt)
                if attempt.correct is False:
                    method = checkpoint_method(resource.content)
                    issue = checkpoint_issue(resource.content, attempt.answer) if method else None
                    skill = issue.skill if issue else ""
                    quick_check = resource.content.get("quick_partition_verification")
                    if quick_check:
                        method = "quick_partition"
                        missing = review_after_miss(resource.content, attempt.answer)["missing"]
                        if quick_check["form"] == "bounds":
                            skill = "high_stop"
                        elif missing == "枢轴归位下标":
                            skill = "pivot_index"
                    point = study_review_point(
                        (run.planning_input or {}).get("study_points", []), resource.content,
                        attempt.answer or "",
                    )
                    if point:
                        diagnosis["study_point"] = point
                    if skill or point:
                        for reading in reversed(await self._activities(db, run)):
                            if reading.mode != "learn" or reading.status != "completed" or reading.position >= activity.position:
                                continue
                            try:
                                material = await self._resource(db, run, reading)
                            except HTTPException as exc:
                                if exc.status_code != 409:
                                    raise
                                continue
                            focus = repair_reading_focus(reading_guide(run, material), method or "",
                                                         skill, (point or {}).get("id", ""))
                            if focus:
                                diagnosis["reading_review"] = {"activity_id": reading.id, "focus_id": focus}
                                break
                    if activity.mode == "independent_check" and (evidence_of(resource.content)
                                                                 or resource.content.get("quick_partition_verification")):
                        review = review_after_miss(resource.content, attempt.answer)
                        if issue is not None:
                            review.update(missing=issue.label, chosen=issue.selected,
                                          expected=str(issue.expected))
                        excluded = {item.content.get("variant_id") for item in await self._run_resources(db, run)
                                    if item.content.get("variant_id")}
                        if method and issue and method != "quick_partition":
                            try:
                                preview, hint, correct = checkpoint_preview(
                                    method, issue, f"{attempt.id}:review", content=resource.content, excluded=excluded)
                                options = [item["text"] for item in preview["options"]]
                                correct_text = next(item["text"] for item in preview["options"]
                                                    if item["value"] == correct)
                                review["practice"] = {
                                    "question": preview["question"], "options": options,
                                    "correct": correct_text, "explanation": hint,
                                    "variant_id": preview.get("variant_id"),
                                }
                            except (KeyError, ValueError):
                                pass
                        if not review.get("practice") and not issue:
                            try:
                                review["practice"] = variant_practice(
                                    resource.content, str(policy_for(run).get("capability_id") or ""),
                                    str((run.planning_input or {}).get("general_method") or ""),
                                    f"{attempt.id}:review", excluded,
                                )
                            except ValueError:
                                pass
                        if practice := review.get("practice"):
                            if signature := practice.pop("variant_id", None):
                                from app.services.learning_preview_exposure import record_preview_exposure

                                exposure = await record_preview_exposure(
                                    db, student=student, course_id=run.course_id, source_kind="coaching_preview",
                                    source_id=attempt.id, variant_signature=signature,
                                )
                                if exposure is None:
                                    review.pop("practice")
                                else:
                                    await db.commit()
                        diagnosis["verification_review"] = review
                        if resource.content.get("quick_partition_verification"):
                            diagnosis["quick_verification_review"] = review
                result["diagnosis"] = diagnosis
            if activity.mode == "practice" and attempt.correct is False and attempt.status == "synced":
                result["can_retry_practice"] = bool(await self._practice_reserve(db, run, activity))
        return result

    @staticmethod
    def _answer_format(resource):
        if resource and resource.content.get("answer_fields"):
            if (resource.content.get("external_exercise") or {}).get("form") == "tree_order":
                return "tree_order"
            return "fields"
        return None

    @staticmethod
    def _general_diagnosis(resource, attempt):
        """通用任务的确定性规则诊断；不调用模型，不替代教学审校。"""
        content = resource.content or {}
        focus = "wrong" if attempt.correct is False else ("assisted" if attempt.assisted else "correct")
        options = content.get("question_options") or {}
        fields = content.get("answer_fields") or []
        reasons = (content.get("quick_partition_verification") or {}).get("reasons") or {}
        def display(answer):
            if not answer:
                return answer
            if fields:
                return "；".join(f"{label} = {reasons.get(value, value) if label == fields[-1] else value}"
                               for label, value in zip(fields, answer.split(",")))
            if isinstance(options, dict):
                return options.get(answer, answer)
            if isinstance(options, list) and answer in ("A", "B", "C", "D") and len(options) > ord(answer) - ord("A"):
                return re.sub(r"^\s*[A-D][.、:)：]\s*", "", options[ord(answer) - ord("A")])
            return answer
        exercise = content.get("external_exercise") or {}
        deviation = (queue_deviation(content, attempt.answer or "")
                     if attempt.correct is False and exercise.get("form") == "circular_trace" else None)
        checkpoint = (checkpoint_issue(content, attempt.answer)
                      if attempt.correct is False else None)
        if checkpoint:
            deviation = checkpoint.label, str(checkpoint.expected), checkpoint.selected
        return {
            "kind": "rule_variant",
            "focus": focus,
            "student_answer": attempt.answer,
            "correct_answer": content.get("question_answer"),
            "student_answer_text": display(attempt.answer),
            "correct_answer_text": display(content.get("question_answer")),
            "question": content.get("question_description"),
            "diagram": content.get("diagram"),
            "path_feedback": LearningRunService._path_feedback(content, attempt),
            "checkpoint_deviation": dict(zip(("label", "expected", "chosen"), deviation)) if deviation else None,
            "assisted": bool(attempt.assisted),
            "method": checkpoint.hint if checkpoint else content.get("hint", ""),
            "explanation": content.get("question_explanation", ""),
            "source": content.get("source", {}),
            "next_action": "review_rule" if focus != "correct" else "continue",
        }

    @staticmethod
    def _path_feedback(content, attempt):
        instance = (content.get("source") or {}).get("instance") or {}
        codes = instance.get("codes", {})
        return [
            {"label": char, "chosen": answer, "expected": codes[char]}
            for char, answer in zip(content.get("answer_fields", []), (attempt.answer or "").split(","))
            if char in codes and answer != codes[char]
        ]

    async def _practice_reserve(self, db, run, activity):
        """只有刚做错的练习、还没打开下一活动时，可以插入一次已绑定的补练。"""
        planning = run.planning_input or {}
        reserve_id = planning.get("practice_reserve_id")
        if run.status != "active" or not reserve_id:
            return None
        activities = await self._activities(db, run)
        current = next((item for item in activities if item.status in ("pending", "in_progress")), None)
        if (not current or current.status != "pending" or current.position != activity.position + 1
                or any(item.resource_id == reserve_id for item in activities)):
            return None
        row = next((resource for resource in await self._run_resources(db, run)
                    if resource.id == reserve_id and "practice" in resource.modes), None)
        if row and (await db.get(LearningExposure, (run.stu_id, row.id))
                    or variant(row) in await exposed_rule_variants(db, run.stu_id, run.course_id)):
            return None
        return row

    async def _warmup_reserve(self, db, run, activity):
        """热身补练复用正式错后补练的候选；同一任务最多插入一次。"""
        planning = run.planning_input or {}
        reserve_id = planning.get("practice_reserve_id")
        if not reserve_id:
            return None
        if any(item.resource_id == reserve_id for item in await self._activities(db, run)):
            return None
        row = next((resource for resource in await self._run_resources(db, run)
                    if resource.id == reserve_id and "practice" in resource.modes), None)
        if row and (await db.get(LearningExposure, (run.stu_id, row.id))
                    or variant(row) in await exposed_rule_variants(db, run.stu_id, run.course_id)):
            return None
        return row

    async def warmup_check(self, db, student, activity_id, body):
        """核对练习前热身；答错时在正式练习后追加一次同目标练习。"""
        run, activity, prior, fingerprint = await self._activity_command(
            db, student, activity_id, "warmup-check", body)
        if prior:
            return {"run": await self.read(db, student, run.id), **(prior.result or {})}
        if activity.mode != "practice":
            raise HTTPException(409, "热身自测只属于练习活动")
        warmup = practice_warmup(run)
        if warmup is None:
            raise HTTPException(409, "本题没有热身自测")
        if body.answer not in warmup["options"]:
            raise HTTPException(422, "热身答案不在选项内")
        correct = body.answer == warmup["correct"]
        planning = run.planning_input or {}
        retry_created = False
        if correct:
            message = "热身判断正确，继续当前练习。"
        elif planning.get("warmup_retry"):
            message = "本次任务已经用过热身补练，继续当前练习。"
        else:
            reserve = await self._warmup_reserve(db, run, activity)
            if reserve is None:
                run.planning_input = {**planning, "warmup_retry": {
                    "activity_id": activity.id, "inserted_id": None, "at": now().isoformat(),
                }}
                message = "这次热身答错了，但当前没有可用的同类新题，先继续当前练习。"
            else:
                await self._catalog(db, run)
                await self._validate_bound_resource(db, run, reserve)
                position = activity.position + 1
                for item in reversed(await self._activities(db, run)):
                    if item.position >= position:
                        item.position += 1
                        await db.flush()
                inserted = LearningActivity(
                    id=uid(), stu_id=student, run_id=run.id, position=position,
                    resource_id=reserve.id, resource_version=reserve.version,
                    mode="practice", status="pending",
                )
                db.add(inserted)
                await db.flush()
                run.planning_input = {**planning, "warmup_retry": {
                    "activity_id": activity.id, "inserted_id": inserted.id, "at": now().isoformat(),
                }}
                retry_created = True
                message = "热身答错了，已在当前练习后加练一道同目标题；先完成当前练习。"
        run.version += 1
        payload = {
            "warmup": {"correct": correct, "retry_created": retry_created, "message": message},
            "notice": message,
        }
        self._save_command(db, student, run, "warmup-check:" + activity.id, body, fingerprint, **payload)
        await db.commit()
        return {"run": await self.read(db, student, run.id), **payload}

    async def retry_practice(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        kind = "retry-practice:" + attempt_id
        prior, fingerprint = await self._command(db, student, run.id, kind, body)
        if not prior:
            self._version(run, body.expected_version)
            reserve = (await self._practice_reserve(db, run, activity)
                       if activity.mode == "practice" and attempt.status == "synced" and attempt.correct is False else None)
            if reserve is None:
                raise HTTPException(409, "这次作答已不能追加补练，请继续当前安排")
            await self._catalog(db, run)
            await self._validate_bound_resource(db, run, reserve)
            await self._focus_pending_checks(db, run, activity, attempt, reserve)
            for item in reversed(await self._activities(db, run)):
                if item.position > activity.position:
                    item.position += 1
                    await db.flush()
            db.add(LearningActivity(id=uid(), stu_id=student, run_id=run.id, position=activity.position + 1,
                resource_id=reserve.id, resource_version=reserve.version, mode="practice", status="pending"))
            run.version += 1
            self._save_command(db, student, run, kind, body, fingerprint)
            await db.commit()
        return await self.read(db, student, run.id)

    async def _focus_pending_checks(self, db, run, activity, attempt, reserve):
        capability = policy_for(run).get("capability_id")
        if capability not in ("queue.circular_counter", "section.7.4"):
            return
        planning = run.planning_input or {}
        if "bound_resources" not in planning:
            return
        original = await self._resource(db, run, activity)
        issue = checkpoint_issue(original.content, attempt.answer)
        if issue is None:
            return
        checks = [item for item in await self._activities(db, run)
                  if item.mode == "independent_check" and item.status == "pending"]
        if len(checks) != required_checks(run):
            return
        course = await self._course(db, run.stu_id, run.course_id)
        forms = [(item["form"], item["label"]) for item in check_forms(planning)]
        resources = await focused_verification_resources(db, course, run, capability, issue.skill,
                                                          len(checks), reserve, forms=forms)
        if not resources:
            return
        versions = {**planning["bound_resources"], **{resource.id: resource.version for resource in resources}}
        run.planning_input = {**planning, "bound_resources": versions, "checkpoint_check_skill": issue.skill}
        for row, resource in zip(checks, resources):
            await self._validate_bound_resource(db, run, resource)
            row.resource_id, row.resource_version = resource.id, resource.version

    async def explain_general(self, db, student, attempt_id):
        """通用任务的规则讲解：只对已提交作答返回受控资源说明，不调用模型。"""
        attempt, run, activity = await self._attempt(db, student, attempt_id)
        if not self._is_general(run):
            raise HTTPException(409, "旧双专题请使用原辅导入口")
        if attempt.status not in ("graded", "synced"):
            raise HTTPException(409, "请先提交本题，再查看规则讲解")
        resource = await db.get(LearningResource, activity.resource_id)
        if resource is None or resource.version != attempt.resource_version:
            raise HTTPException(409, "当前资源已更新，不能使用过期内容讲解")
        content = resource.content or {}
        return {
            "attempt_id": attempt.id,
            "activity_id": activity.id,
            "explanation": content.get("question_explanation", ""),
            "hint": content.get("hint", ""),
            "method": content.get("hint", ""),
            "source": content.get("source", {}),
        }

    async def recover(self, db, student, attempt_id):
        run = None
        try:
            await self._lock_student(db, student)
            attempt, run, activity = await self._attempt(db, student, attempt_id, True)
            if attempt.status != "graded":
                return
            await self._catalog(db, run)
            resource = await self._resource(db, run, activity)
            await MasteryService().update_knowledge_mastery(student, run.course_id, run.node_name, resource.content["question_type"],
                attempt.score, attempt.correct, db, kg_id=run.kg_id, kg_node_uid=run.node_uid,
                difficulty=resource.difficulty, commit=False, strict=True)
            await ReviewService().enqueue(student, db, question_id=attempt.question_id, kg_node_name=run.node_name,
                                          wrong=not attempt.correct, transactional=True)
            deferred = DeferredCommitSession(db)
            await DailyService().invalidate_today(student, deferred)
            attempt.effects = {name: "success" for name in ("answer_saved", "grading", *EFFECTS)}
            attempt.status = "synced"
            # 记忆节点是辅助证据：懒创建，失败只记日志，不回滚原判分与账本。
            try:
                async with db.begin_nested():
                    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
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
                from app.services.learning_agent_decision_service import enqueue
                await enqueue(db, run)
            await db.commit()
        except Exception:
            # 答案/判分已在前一事务保存；本事务所有效果一起回滚，恢复不重新判分。
            logger.exception(
                "学习任务恢复失败 attempt=%s run=%s student=%s",
                attempt_id, getattr(run, "id", None), student,
            )
            await db.rollback()

    @staticmethod
    def _verification_form(resource):
        return ((evidence_of(resource.content) or {}).get("form")
                or (resource.content.get("quick_partition_verification") or {}).get("form"))

    def _missing_verification(self, run, activities, resources):
        planning = run.planning_input or {}
        if (run.status != "blocked" or run.phase != "needs_resources" or not planning.get("target")
                or any(row.status in ("pending", "in_progress") for row in activities)):
            return []
        passed = [row for row in activities if row.mode == "independent_check" and row.status == "completed"]
        remaining = required_checks(run) - len(passed)
        if remaining <= 0:
            return []
        covered = {self._verification_form(resources[row.resource_id]) for row in passed if row.resource_id in resources}
        missing = []
        for row in reversed(activities):
            resource = resources.get(row.resource_id)
            if (row.mode != "independent_check" or row.status != "replaced" or resource is None
                    or not (resource.content.get("source") or {}).get("rule_id")):
                continue
            form = self._verification_form(resource)
            if form and form in covered:
                continue
            missing.append(row)
            if form:
                covered.add(form)
            if len(missing) >= remaining:
                break
        return missing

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
            from app.schemas.learning_goal import GoalPlan
            from app.services.learning_goal_plan import historical_focus_gap
            focus_gap = historical_focus_gap(GoalPlan.model_validate(bound["plan"]))
            if focus_gap:
                run.status, run.phase, run.gaps = "blocked", "needs_resources", [focus_gap]
                return
        if passed >= required_checks(run) and activities:
            run.status, run.phase, run.gaps = "completed", "verified", []
            if run.scope == SCOPE:
                from app.services.learning_inorder_recall import schedule_inorder_recall
                await schedule_inorder_recall(db, run)
            if self._is_general(run) and policy_for(run).get("capability_id") == "queue.circular_counter":
                from app.services.learning_recall import schedule_queue_recall
                await schedule_queue_recall(db, run)
            if self._is_general(run) and check_forms(run.planning_input or {}):
                method = str((run.planning_input or {}).get("general_method") or "")
                capability_id = str(policy_for(run).get("capability_id") or "")
                preferred = await self._preferred_retest_form(db, run, activities)
                form_labels = {row["form"]: row["label"] for row in check_forms(run.planning_input or {})}
                from app.services.learning_recall import schedule_method_recall, schedule_verification_recall
                from app.services.learning_verification_rules import method_rule_id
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

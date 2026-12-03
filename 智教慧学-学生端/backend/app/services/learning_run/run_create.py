"""任务创建、规划与提案校验。"""
from __future__ import annotations

from copy import deepcopy
from fastapi import HTTPException
from sqlalchemy import select
from app.models.learning_run import (LearningRun,
                                     LearningExposure)
from app.services.learning_catalog import verify_catalog
from app.services.learning_checkpoint_coaching import (CAPABILITY_METHODS)
from app.services.learning_activity_constraints import expected_modes, validate_new_plan
from app.services.learning_inorder_recall import exposed_review_resources
from app.services.learning_topics import topic, policy_for, required_checks, variant
from app.services.learning_evidence import planning_facts
from app.services.learning_general_resources import (exposed_rule_variants, prepare_general)
from app.services.learning_verification_rules import exposed_checkpoint_structure
from app.services.learning_run.common import now, uid


class LearningRunCreateMixin:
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

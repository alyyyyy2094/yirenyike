"""本人目标版本、路线及建任务的一致性校验。"""
from __future__ import annotations
from app.core.unit_of_work import commit_or_flush

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningGoalSession, LearningGoalSessionTurn
from app.schemas.learning_goal import (
    ConfirmedGoal, ConfirmedGoalRoute, ConfirmedGoalSelection, GoalPlan, GoalRouteStep, GoalScope,
)
from app.schemas.learning_target import TargetCandidate
from app.services.learning_chapter_service import (
    ACTIVE_RUN_STATUSES, _chapter_rows, _load_runs, _section_summary, build_course_data_index,
    build_sequence, section_progress, sections_for_chapter,
)
from app.services.learning_general_resources import ConfirmedInputs, confirmed_inputs
from app.services.learning_goal_capabilities import freeze_step, matching_evidence
from app.services.learning_goal_focus import METHOD_NAMES, READABLE_METHODS, READING_ONLY_METHODS
from app.services.learning_goal_plan import historical_focus_gap, scope_refs
from app.services.learning_target_service import build_index, build_resolution, confirmed_section_match, direct_sections

LEGACY_CONFIRMATION_MINUTES = 20  # 只用于兼容已有客户端和历史字段。


async def owned_session(db, student: int, session_id: str):
    row = await db.get(LearningGoalSession, session_id, populate_existing=True)
    if row is None or row.stu_id != student:
        raise HTTPException(404, "目标会话不存在")
    return row


async def session_pending(db, session) -> bool:
    return await db.scalar(select(LearningGoalSessionTurn.id).where(
        LearningGoalSessionTurn.session_id == session.id,
        LearningGoalSessionTurn.stu_id == session.stu_id,
        LearningGoalSessionTurn.status == "pending",
    ).limit(1)) is not None


async def current_confirmation(db, session, version: int) -> ConfirmedGoal:
    data = (session.result or {}).get("confirmed")
    if (session.status != "intent" or not data or data["version"] != version
            or session.current_turn != version or await session_pending(db, session)):
        raise HTTPException(409, "目标版本已变化或尚未确认，请刷新并核对当前目标")
    return ConfirmedGoal.model_validate(data)


MAX_ACTION_SELECTIONS = 3


def _requested_action_ids(body) -> list[str] | None:
    """兼容旧 action_option_id 与新 action_option_ids；一次只接受一种写法。"""
    ids = getattr(body, "action_option_ids", None)
    single = getattr(body, "action_option_id", None)
    if ids is not None:
        if single is not None and list(ids) != [single]:
            raise HTTPException(409, "请只提交 action_option_id 或 action_option_ids 其中一种")
        return list(ids)
    return [single] if single is not None else None


def _action_selection(plan: GoalPlan, ids: list[str] | None):
    """按计划顺序返回选中的安排；重复、越界和缺省推荐都在这里收敛。"""
    options = plan.action_options
    if not options:
        if ids is not None:
            raise HTTPException(409, "当前目标不需要选择具体安排")
        return []
    if ids is None:
        recommended = next((item for item in options if item.recommended), None)
        if recommended is None:
            raise HTTPException(409, plan.action_question or "请选择本次安排")
        return [recommended]
    if not ids:
        raise HTTPException(409, plan.action_question or "请选择本次安排")
    if len(ids) > MAX_ACTION_SELECTIONS:
        raise HTTPException(409, f"最多同时选择 {MAX_ACTION_SELECTIONS} 项安排")
    if len(set(ids)) != len(ids):
        raise HTTPException(409, "同一安排不能重复选择")
    by_id = {item.option_id: item for item in options}
    chosen = [by_id.get(option_id) for option_id in ids]
    if any(item is None for item in chosen):
        raise HTTPException(409, "所选安排不在当前候选内")
    return chosen


def selection_plan(plan: GoalPlan, choice) -> GoalPlan:
    """把一条已审核安排折叠成可执行的小节计划；多选时逐项复用。"""
    section_uid = choice.section_uid or plan.scope.section_uid
    section_name = choice.section_name or plan.scope.section_name
    if not section_uid or not section_name:
        raise HTTPException(409, "所选安排缺少可确认的小节范围")
    if choice.method and choice.method in plan.excluded_methods:
        raise HTTPException(409, "所选方法已被排除")
    scope = GoalScope(
        status="resolved", kind="section", reason="confirmed_action",
        section_uid=section_uid, section_name=section_name,
        message=f"已确认本节目标：{choice.name}。",
    )
    return plan.model_copy(update={
        "scope": scope,
        "node_uid": choice.node_uid,
        "action": choice.action,
        "method": choice.method,
        "action_options": [], "action_question": "",
        "method_options": [], "method_question": "",
        "evidence": choice.evidence or plan.evidence,
    })


def confirmed_from_plan(plan: GoalPlan, body) -> ConfirmedGoal:
    if plan.clauses and plan.scope.status != "resolved":
        raise HTTPException(409, plan.scope.message)
    if plan.scope.reason == "focused_target" and plan.verification_gap and not (
            plan.reading_offer and body.accept_reading_only):
        raise HTTPException(409, plan.verification_gap)
    requested_ids = _requested_action_ids(body)
    chosen = _action_selection(plan, requested_ids)
    if len(chosen) > 1:
        if body.accept_reading_only:
            raise HTTPException(409, "多选安排暂不支持只阅读")
        if plan.blockers:
            raise HTTPException(409, "；".join(plan.blockers))
        plans = [selection_plan(plan, choice) for choice in chosen]
        selections = [ConfirmedGoalSelection(
            action_option_id=choice.option_id, name=choice.name, action=choice.action,
            method=choice.method, node_uid=choice.node_uid, node_name=choice.node_name,
            section_uid=choice.section_uid or plan.scope.section_uid,
            section_name=choice.section_name or plan.scope.section_name,
            evidence=choice.evidence,
        ) for choice in chosen]
        return ConfirmedGoal(version=body.expected_turn, plan=plans[0], selections=selections,
                             minutes=LEGACY_CONFIRMATION_MINUTES, reading_only=False)

    chosen_method = False
    if chosen:
        plan = selection_plan(plan, chosen[0])
        chosen_method = True
    method = getattr(body, "method", None)
    if plan.method_options:
        if method is None:
            raise HTTPException(409, plan.method_question or "请确认本次使用哪一种算法")
        choice = next((item for item in plan.method_options if item.method == method), None)
        if choice is None:
            raise HTTPException(409, "所选算法不在当前候选内")
        if choice.method in plan.excluded_methods:
            raise HTTPException(409, "所选算法已被排除")
        scope = plan.scope
        if choice.section_uid and choice.section_name:
            scope = GoalScope(status="resolved", kind="section", reason="confirmed_method",
                              section_uid=choice.section_uid, section_name=choice.section_name,
                              message=f"已确认方法：{choice.name}")
        plan = plan.model_copy(update={
            "method": choice.method, "method_options": [], "method_question": "",
            "scope": scope, "node_uid": None,
        })
        chosen_method = True
    elif method is not None and not chosen_method:
        if plan.blockers:
            raise HTTPException(409, "；".join(plan.blockers))
        raise HTTPException(409, "当前目标不需要选择算法")
    if plan.blockers:
        raise HTTPException(409, "；".join(plan.blockers))
    if not chosen_method and plan.scope.status == "needs_clarification" and body.option_uid:
        choice = next((ref for ref in plan.scope.options if ref.uid == body.option_uid), None)
        if choice is None:
            raise HTTPException(409, "所选范围不在当前候选内")
        scope = GoalScope(status="resolved", kind=choice.kind, reason="confirmed_option",
                          **{f"{choice.kind}_uid": choice.uid, f"{choice.kind}_name": choice.name})
        plan = plan.model_copy(update={"scope": scope, "node_uid": None})
    elif not chosen_method and body.option_uid is not None:
        raise HTTPException(409, "当前目标范围已明确")
    if plan.scope.status != "resolved":
        raise HTTPException(409, plan.scope.message or "请先明确学习范围")
    if body.accept_reading_only and plan.method not in READABLE_METHODS and not plan.reading_offer:
        raise HTTPException(409, "当前方法没有需要单独确认的仅阅读安排")
    return ConfirmedGoal(version=body.expected_turn, plan=plan, minutes=LEGACY_CONFIRMATION_MINUTES,
                         reading_only=body.accept_reading_only)


async def confirm_goal(db, student: int, session_id: str, body):
    from app.services.learning_goal_service import LearningGoalService
    from app.services.learning_run_service import LearningRunService
    await LearningRunService()._lock_student(db, student)
    session = await owned_session(db, student, session_id)
    await LearningRunService()._course(db, student, session.course_id)
    if session.status != "intent" or session.current_turn != body.expected_turn or await session_pending(db, session):
        raise HTTPException(409, "目标已修订或尚未理解完成，请刷新后确认")
    data = session.result or {}
    if not data.get("plan"):
        raise HTTPException(409, "该历史会话没有可确认草案，请重新理解学习目标")
    confirmation = confirmed_from_plan(GoalPlan.model_validate(data["plan"]), body)
    if data.get("confirmed"):
        saved = ConfirmedGoal.model_validate(data["confirmed"])
        if saved.model_dump(exclude={"minutes", "capability_steps"}) != confirmation.model_dump(exclude={"minutes", "capability_steps"}):
            raise HTTPException(409, "该版本已确认；请先补充修改，生成新版本")
    if not data.get("confirmed"):
        if confirmation.plan.capability_mode != "off":
            from app.services.course_scope import load_scope
            try:
                _, graph, _ = await load_scope(db, session.course_id)
            except RuntimeError:
                raise HTTPException(503, "课程图谱暂不可用，请稍后重试") from None
            confirmation.capability_steps = freeze_route(build_index(graph), confirmation)
        session.result = {**data, "confirmed": confirmation.model_dump()}
        await commit_or_flush(db)
    return await LearningGoalService()._public_session(db, session)


def section_groups(index, plan: GoalPlan) -> list[list[dict]]:
    """显式顺序先分组；同一组内才允许本人证据影响排序。"""
    chapters = {row["uid"]: row for _, _, row in _chapter_rows(index) if row.get("uid")}
    sections = {row["uid"]: row for row in index.sections.values() if row.get("uid")}
    excluded = {ref.uid for ref in plan.excluded if ref.kind == "section"}
    for ref in plan.excluded:
        if ref.kind == "chapter":
            chapter = chapters.get(ref.uid)
            if chapter is None:
                raise HTTPException(409, "已排除章节的身份变化，请重新核对目标")
            excluded.update(row.get("uid") for row in sections_for_chapter(index, chapter))
        elif ref.uid not in sections:
            raise HTTPException(409, "已排除小节的身份变化，请重新核对目标")
    groups = []
    refs = scope_refs(plan.scope)
    if plan.scope.kind == "course":
        groups = [sections_for_chapter(index, chapter) for chapter in chapters.values()]
    else:
        for ref in refs:
            rows = chapters if ref.kind == "chapter" else sections
            if ref.uid not in rows:
                raise HTTPException(409, "已确认范围的图谱身份变化，请重新核对目标")
            groups.append(sections_for_chapter(index, rows[ref.uid])
                          if ref.kind == "chapter" else [rows[ref.uid]])
    groups = [[row for row in group if row.get("uid") and row["uid"] not in excluded] for group in groups]
    return [group for group in groups if group] if plan.ordered else [[row for group in groups for row in group]]


def next_states(steps: list[GoalRouteStep], ordered: bool) -> GoalRouteStep | None:
    """只提供一个可执行的下一步；显式顺序遇到缺口时停在该步。"""
    next_step = None
    for step in steps:
        if step.state == "done":
            continue
        if step.state == "blocked":
            if ordered and next_step is None:
                break
            continue
        if next_step is None:
            next_step = step
        else:
            step.state = "later"
    for step in steps:
        if step is not next_step and step.state in ("start", "continue"):
            step.state = "later"
    return next_step


@dataclass(frozen=True)
class SelectionPlan:
    plan: GoalPlan
    action_option_id: str | None = None
    label: str = ""


def selection_plans(confirmed: ConfirmedGoal) -> list[SelectionPlan]:
    """多选时按保存顺序展开逐项计划；单选取和旧确认继续只用 plan。"""
    if not confirmed.selections:
        if confirmed.plan.capability_mode == "course" and confirmed.plan.scope.kind == "sections" and confirmed.plan.clauses:
            return [SelectionPlan(
                confirmed.plan.model_copy(update={
                    "scope": clause.scope, "node_uid": None, "method": clause.method,
                    "action": clause.action, "focus_capability": clause.focus_capability,
                    "verification_gap": clause.verification_gap,
                }), f"step:{number}", clause.quote,
            ) for number, clause in enumerate(confirmed.plan.clauses, 1)]
        return [SelectionPlan(confirmed.plan)]
    plans = []
    for selection in confirmed.selections:
        if not selection.section_uid or not selection.section_name:
            raise HTTPException(409, "已确认安排缺少小节范围，请重新核对目标")
        plan = confirmed.plan.model_copy(update={
            "scope": GoalScope(
                status="resolved", kind="section", reason="confirmed_action",
                section_uid=selection.section_uid, section_name=selection.section_name,
                message=f"已确认本节目标：{selection.name}。",
            ),
            "node_uid": selection.node_uid,
            "action": selection.action,
            "method": selection.method,
            "action_options": [], "action_question": "",
            "method_options": [], "method_question": "",
            "evidence": selection.evidence or confirmed.plan.evidence,
        })
        plans.append(SelectionPlan(plan, selection.action_option_id, selection.name))
    return plans


def freeze_route(index, confirmed: ConfirmedGoal):
    steps = []
    for context in selection_plans(confirmed):
        for group in section_groups(index, context.plan):
            for section in group:
                frozen = freeze_step(index, section, context.plan, action_option_id=context.action_option_id)
                if frozen:
                    frozen.reading_only = confirmed.reading_only
                    steps.append(frozen)
    return steps


@dataclass(frozen=True)
class RouteBinding:
    route: ConfirmedGoalRoute
    candidate: TargetCandidate | None = None
    inputs: ConfirmedInputs | None = None


async def bind_confirmed_route(db, student: int, course, session_id: str,
                               confirmed: ConfirmedGoal) -> RouteBinding:
    from app.services.course_scope import load_scope
    try:
        _, graph, _ = await load_scope(db, course.course_id)
    except RuntimeError:
        raise HTTPException(503, "课程图谱暂不可用，请稍后重试") from None
    index = build_index(graph)
    base_plan = confirmed.plan
    contexts = selection_plans(confirmed)
    multi = len(contexts) > 1
    data = await build_course_data_index(db, student, course)
    all_runs = await _load_runs(db, student, course, index)
    frozen_by_anchor = {(item.section_uid, item.action_option_id): item for item in confirmed.capability_steps}
    sections_by_uid = {row.get("uid"): row["name"] for row in index.sections.values()}
    for item in confirmed.capability_steps:
        if (sections_by_uid.get(item.section_uid) != item.materials[0].section_name or
                any(sections_by_uid.get(anchor.section_uid) != anchor.section_name for anchor in item.materials)):
            raise HTTPException(409, "已确认教材锚点已变化，请重新核对目标")
    steps: list[GoalRouteStep] = []
    gaps: list[str] = []
    candidates: dict[str, TargetCandidate] = {}
    step_candidates: dict[int, TargetCandidate] = {}

    def add_gap(text: str):
        if text not in gaps:
            gaps.append(text)

    def bound_of(run):
        return (run.planning_input or {}).get("confirmed_goal") or {}

    for context in contexts:
        if context.plan.method in READING_ONLY_METHODS:
            add_gap(f"{METHOD_NAMES[context.plan.method]} 暂无匹配练习和独立验证。")
        context_gap = historical_focus_gap(context.plan)
        if context_gap and not confirmed.reading_only:
            add_gap(context_gap)

    context_groups = []
    restored_anchors = set()
    for context in contexts:
        groups = section_groups(index, context.plan)
        if base_plan.capability_mode == "course":
            groups = [[row for row in group if (row["uid"], context.action_option_id) in frozen_by_anchor]
                      for group in groups]
            restored_anchors.update((row["uid"], context.action_option_id) for group in groups for row in group)
        if not any(groups):
            add_gap("排除范围后没有可安排的章节或小节，请调整目标。")
        context_groups.append((context, groups))
    if base_plan.capability_mode == "course" and restored_anchors != frozen_by_anchor.keys():
        raise HTTPException(409, "已确认教材范围已变化，请重新核对目标")

    for context, groups in context_groups:
        plan = context.plan
        context_gap = historical_focus_gap(plan)
        for group in groups:
            summaries = []
            bindings = {}
            for section in group:
                section_id = section["uid"]
                frozen = frozen_by_anchor.get((section_id, context.action_option_id))
                node = index.nodes_by_uid.get(plan.node_uid or section_id)
                parents = {row.get("uid") for row in direct_sections(index, node)} if node else set()
                if section_id not in parents:
                    raise HTTPException(409, "确认的知识点与小节归属已变化，请重新核对目标")
                # 多小节共享节点使用已确认的小节 UID，任务与回执不会被算到其他小节。
                target_id = plan.node_uid if plan.node_uid and len(parents) == 1 else section_id
                match = confirmed_section_match(index, section_id, target_id)
                capability = match.capability
                counts = data.counts_for(section, capability)
                resolution = build_resolution(match, counts)
                if resolution.status == "resolved":
                    candidates[section_id] = resolution.candidates[0]
                runs = all_runs.get(section_id, [])
                matching = []
                for run in runs:
                    data_bound = bound_of(run)
                    if (data_bound.get("session_id") != session_id
                            or data_bound.get("version") != confirmed.version
                            or run.scope != f"node:{target_id}"):
                        continue
                    if context.action_option_id and data_bound.get("action_option_id") != context.action_option_id:
                        continue
                    if plan.method and (run.planning_input or {}).get("general_method") != plan.method:
                        continue
                    if frozen and not matching_evidence(run, frozen):
                        continue
                    matching.append(run)
                generic_base = (not multi and not plan.method and not plan.node_uid
                                and capability.capability_id != "tree.huffman_wpl")
                if frozen:
                    equivalent = [run for run in runs if matching_evidence(run, frozen)]
                    evidence_runs = [*matching, *(run for run in equivalent if run.status == "completed"
                                                   and run not in matching)]
                    evidence_source = equivalent
                elif multi:
                    evidence_runs = matching
                    evidence_source = matching
                else:
                    # 旧路线保留原来的口径，不用新能力证据反填历史整节完成状态。
                    evidence_source = [run for run in runs if not (run.planning_input or {}).get("goal_capability")]
                    if generic_base:
                        evidence_runs = evidence_source
                    elif plan.method or plan.node_uid:
                        evidence_runs = matching
                    else:
                        evidence_runs = [
                            run for run in evidence_source if not (run.planning_input or {}).get("general_method")
                        ]
                evidence, priority = data.evidence_for(section, capability, evidence_source)
                progress = section_progress(evidence_runs, capability, method_specific=bool(plan.method),
                                            include_method_runs=generic_base and frozen is None)
                summaries.append(_section_summary(section, capability, counts,
                                                  evidence, priority, progress))
                bindings[section_id] = (target_id, matching, runs, frozen)
            for item in build_sequence(summaries):
                section = next(row for row in summaries if row.section_uid == item.section_uid)
                target_id, matching, section_runs, frozen = bindings[item.section_uid]
                run = next((row for row in reversed(matching)
                            if row.status in ("awaiting_confirmation", "active", "paused", "blocked")), None)
                matching_ids = {row.id for row in matching}
                same_version = {
                    row.id for row in section_runs
                    if bound_of(row).get("session_id") == session_id
                    and bound_of(row).get("version") == confirmed.version
                }
                old_active = any(row.status in ACTIVE_RUN_STATUSES and row.id not in matching_ids
                                 and row.id not in same_version for row in section_runs)
                reading_only = frozen.reading_only if frozen else confirmed.reading_only
                complete = ((item.progress.verification_status == "verified" and not reading_only)
                            or (reading_only and item.progress.status == "completed" and frozen is not None)
                            or (reading_only and any(row.status == "completed" for row in matching)))
                if complete:
                    reason = "阅读完成；未计独立通过" if reading_only else "已独立验证本目标"
                elif run:
                    reason = "继续此确认版本的已有任务"
                elif old_active:
                    reason = "本人有该节旧目标版本的任务；本目标将新建任务"
                else:
                    reason = {
                        "continue_active": "本人在本节有进行中的学习记录",
                        "weak_evidence": "本人错题或卡点提示本节优先", "review_due": "本人复习已到期",
                        "history_without_verification": "本人有学习记录，尚缺独立验证",
                    }.get(item.reason, "本节尚待推进")
                if plan.ordered and not complete:
                    reason = "按已确认顺序；" + reason
                if multi and plan.method:
                    reason += f"；本次只验证{METHOD_NAMES[plan.method]}"
                if section.capability_id == "tree.huffman_wpl":
                    if plan.method == "huffman_code":
                        reason += "；独立验证范围为哈夫曼编码"
                    elif not plan.method:
                        reason += "；独立验证范围为哈夫曼树带权路径长度（WPL）"
                title = item.section_name
                if frozen and plan.focus_capability:
                    title = f"{title} · {frozen.label}"
                if multi:
                    label = context.label or METHOD_NAMES.get(plan.method) or plan.action
                    if label and label not in title:
                        title = f"{title} · {label}"
                gap = ""
                if context_gap and not confirmed.reading_only:
                    blocked_step = GoalRouteStep(
                        section_uid=item.section_uid, title=title, scope=f"node:{target_id}",
                        minutes=confirmed.minutes, reason=context_gap, state="blocked",
                        action_option_id=context.action_option_id, method=plan.method,
                        capability_id=frozen.capability_id if frozen else section.capability_id, capability=frozen,
                    )
                    steps.append(blocked_step)
                    continue
                if run and run.status == "blocked" and not complete:
                    gap = "本次任务受阻；请在任务列表查看缺口，或修订目标后再安排。"
                if not complete and not run:
                    if plan.method in READING_ONLY_METHODS and not confirmed.reading_only:
                        gap = "可先核对是否只安排匹配教材阅读；该方法不能独立验证。"
                    elif not section.readiness.can_study:
                        gap = "缺少本人可见且匹配的教材。"
                    elif item.section_uid not in candidates or not confirmed.reading_only and not section.readiness.can_verify:
                        gap = "缺少对应的独立验证规则。"
                if gap:
                    add_gap(f"{item.section_name}：{gap}")
                step = GoalRouteStep(
                    section_uid=item.section_uid, title=title,
                    scope=f"node:{target_id}", minutes=confirmed.minutes, reason=gap or reason,
                    state="done" if complete else "blocked" if gap else "continue" if run else "start",
                    run_id=run.id if run and not complete else None,
                    action_option_id=context.action_option_id, method=plan.method,
                    capability_id=frozen.capability_id if frozen else section.capability_id, capability=frozen,
                )
                steps.append(step)
                if item.section_uid in candidates:
                    step_candidates[id(step)] = candidates[item.section_uid]

    next_step = next_states(steps, base_plan.ordered)
    candidate, prepared = None, None
    for _ in range(len(steps) + 1):
        if next_step is None or next_step.state != "start":
            break
        candidate = step_candidates.get(id(next_step))
        if candidate is None:
            next_step.state, next_step.reason = "blocked", "缺少可执行的审核安排"
            add_gap(f"{next_step.title}：{next_step.reason}。")
            next_step = next_states(steps, base_plan.ordered)
            candidate = prepared = None
            continue
        seed = (f"{session_id}:{confirmed.version}:{next_step.scope}:"
                f"{next_step.action_option_id or ''}:{next_step.method or ''}")
        try:
            prepared = await confirmed_inputs(
                db, course, student, candidate,
                seed if multi else f"{session_id}:{confirmed.version}:{next_step.scope}",
                method=next_step.method, reading_only=confirmed.reading_only, capability_step=next_step.capability,
            )
            break
        except HTTPException as error:
            if error.status_code != 409:
                raise
            next_step.state, next_step.reason = "blocked", str(error.detail)
            add_gap(f"{next_step.title}：{next_step.reason}。")
            next_step = next_states(steps, base_plan.ordered)
            candidate = prepared = None
    route = ConfirmedGoalRoute(version=confirmed.version, steps=steps,
                               next_step=next_step, gaps=gaps)
    return RouteBinding(route, candidate, prepared)


async def build_confirmed_route(db, student: int, course, session_id: str,
                                confirmed: ConfirmedGoal) -> ConfirmedGoalRoute:
    return (await bind_confirmed_route(db, student, course, session_id, confirmed)).route


async def route_for_version(db, student: int, session_id: str, version: int):
    from app.services.learning_run_service import LearningRunService
    session = await owned_session(db, student, session_id)
    course = await LearningRunService()._course(db, student, session.course_id)
    confirmed = await current_confirmation(db, session, version)
    return await build_confirmed_route(db, student, course, session.id, confirmed)

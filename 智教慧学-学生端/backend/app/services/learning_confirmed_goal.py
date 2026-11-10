"""本人目标版本、路线及建任务的一致性校验。"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningGoalSession, LearningGoalSessionTurn
from app.schemas.learning_goal import ConfirmedGoal, ConfirmedGoalRoute, GoalPlan, GoalRouteStep, GoalScope
from app.schemas.learning_target import TargetCandidate
from app.services.learning_chapter_service import (
    ACTIVE_RUN_STATUSES, _chapter_rows, _load_runs, _section_summary, build_course_data_index,
    build_sequence, section_progress, sections_for_chapter,
)
from app.services.learning_general_resources import ConfirmedInputs, confirmed_inputs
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


def confirmed_from_plan(plan: GoalPlan, body) -> ConfirmedGoal:
    chosen_method = False
    action_option_id = getattr(body, "action_option_id", None)
    if plan.action_options:
        action_choice = (
            next((item for item in plan.action_options if item.option_id == action_option_id), None)
            if action_option_id is not None else
            next((item for item in plan.action_options if item.recommended), None)
        )
        if action_choice is None:
            if action_option_id is None:
                raise HTTPException(409, plan.action_question or "请选择本次安排")
            raise HTTPException(409, "所选安排不在当前候选内")
        section_uid = action_choice.section_uid or plan.scope.section_uid
        section_name = action_choice.section_name or plan.scope.section_name
        if not section_uid or not section_name:
            raise HTTPException(409, "所选安排缺少可确认的小节范围")
        scope = GoalScope(
            status="resolved", kind="section", reason="confirmed_action",
            section_uid=section_uid, section_name=section_name,
            message=f"已确认本节目标：{action_choice.name}。",
        )
        plan = plan.model_copy(update={
            "scope": scope,
            "node_uid": action_choice.node_uid,
            "action": action_choice.action,
            "method": action_choice.method,
            "action_options": [], "action_question": "",
            "method_options": [], "method_question": "",
            "evidence": action_choice.evidence or plan.evidence,
        })
        chosen_method = True
    elif action_option_id is not None:
        raise HTTPException(409, "当前目标不需要选择具体安排")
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
    if body.accept_reading_only and plan.method not in READABLE_METHODS:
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
        if saved.model_dump(exclude={"minutes"}) != confirmation.model_dump(exclude={"minutes"}):
            raise HTTPException(409, "该版本已确认；请先补充修改，生成新版本")
    if not data.get("confirmed"):
        session.result = {**data, "confirmed": confirmation.model_dump()}
        await db.commit()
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
    plan = confirmed.plan
    focus_gap = historical_focus_gap(plan)
    groups = section_groups(index, plan)
    data = await build_course_data_index(db, student, course)
    all_runs = await _load_runs(db, student, course, index)
    steps: list[GoalRouteStep] = []
    gaps: list[str] = []
    candidates: dict[str, TargetCandidate] = {}
    if plan.method in READING_ONLY_METHODS:
        gaps.append(f"{METHOD_NAMES[plan.method]} 暂无匹配练习和独立验证。")
    if focus_gap and not confirmed.reading_only:
        gaps.append(focus_gap)
    if not any(groups):
        gaps.append("排除范围后没有可安排的章节或小节，请调整目标。")
    for group in groups:
        summaries = []
        bindings = {}
        for section in group:
            section_id = section["uid"]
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
            matching = [run for run in runs if
                        (run.planning_input or {}).get("confirmed_goal", {}).get("session_id") == session_id
                        and (run.planning_input or {}).get("confirmed_goal", {}).get("version") == confirmed.version
                        and run.scope == f"node:{target_id}"]
            evidence_runs = matching if plan.method or plan.node_uid else [
                run for run in runs
                if not (run.planning_input or {}).get("general_method")
            ]
            evidence, priority = data.evidence_for(section, capability, runs)
            progress = section_progress(evidence_runs, capability, method_specific=bool(plan.method))
            summaries.append(_section_summary(section, capability, counts,
                                              evidence, priority, progress))
            bindings[section_id] = (target_id, matching, runs)
        for item in build_sequence(summaries):
            section = next(row for row in summaries if row.section_uid == item.section_uid)
            target_id, matching, section_runs = bindings[item.section_uid]
            run = next((row for row in reversed(matching)
                        if row.status in ("awaiting_confirmation", "active", "paused", "blocked")), None)
            matching_ids = {row.id for row in matching}
            old_active = any(row.status in ACTIVE_RUN_STATUSES and row.id not in matching_ids
                             for row in section_runs)
            complete = (item.progress.verification_status == "verified"
                        or (confirmed.reading_only and any(row.status == "completed" for row in matching)))
            if complete:
                reason = "阅读完成；未计独立通过" if confirmed.reading_only else "已独立验证本目标"
            elif run:
                reason = "继续此确认版本的已有任务"
            elif old_active and item.reason == "continue_active":
                reason = "本人有该节旧目标版本的任务；本目标将新建任务"
            else:
                reason = {
                    "continue_active": "本人在本节有进行中的学习记录",
                    "weak_evidence": "本人错题或卡点提示本节优先", "review_due": "本人复习已到期",
                    "history_without_verification": "本人有学习记录，尚缺独立验证",
                }.get(item.reason, "本节尚待推进")
            if plan.ordered and not complete:
                reason = "按已确认顺序；" + reason
            if section.capability_id == "tree.huffman_wpl":
                if plan.method == "huffman_code":
                    reason += "；独立验证范围为哈夫曼编码"
                elif not plan.method:
                    reason += "；独立验证范围为哈夫曼树带权路径长度（WPL）"
            gap = ""
            if focus_gap and not confirmed.reading_only:
                steps.append(GoalRouteStep(section_uid=item.section_uid, title=item.section_name,
                    scope=f"node:{target_id}", minutes=confirmed.minutes, reason=focus_gap, state="blocked"))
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
                gaps.append(f"{item.section_name}：{gap}")
            steps.append(GoalRouteStep(
                section_uid=item.section_uid, title=item.section_name,
                scope=f"node:{target_id}", minutes=confirmed.minutes, reason=gap or reason,
                state="done" if complete else "blocked" if gap else "continue" if run else "start",
                run_id=run.id if run and not complete else None,
            ))
    candidate, prepared = None, None
    for step in steps:
        if step.state == "done":
            continue
        if step.state == "blocked":
            if plan.ordered:
                break
            continue
        if step.state == "continue":
            break
        candidate = candidates[step.section_uid]
        try:
            prepared = await confirmed_inputs(
                db, course, student, candidate, f"{session_id}:{confirmed.version}:{step.scope}",
                method=plan.method, reading_only=confirmed.reading_only,
            )
            break
        except HTTPException as error:
            if error.status_code != 409:
                raise
            candidate = None
            step.state, step.reason = "blocked", str(error.detail)
            gaps.append(f"{step.title}：{step.reason}。")
            if plan.ordered:
                break
    route = ConfirmedGoalRoute(version=confirmed.version, steps=steps,
                               next_step=next_states(steps, plan.ordered), gaps=gaps)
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

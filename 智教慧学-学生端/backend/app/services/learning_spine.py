"""学习主线：把目标、路线、当前任务、复习合成学生可见的一条行动线。

只读组合，不创建任务、不写掌握度；正式任务和判分仍由现有账本决定。
"""
from __future__ import annotations

from sqlalchemy import select

from app.models.learning_run import LearningGoalContract
from app.schemas.learning_course_status import StudyPlanRead, StudyPlanStep
from app.schemas.learning_personalization import (
    LearningSpine,
    LearnerStateSnapshot,
    SpineAction,
    SpineGoal,
    SpineMetacognition,
    SpineNext,
    SpinePlan,
    SpineTask,
)
from app.services.learning_course_status_service import LearningStudyPlanService
from app.services.learning_learner_state import LearningLearnerStateService
from app.services.learning_run_service import LearningRunService


def _step_action(step: StudyPlanStep) -> SpineAction:
    run_id = step.run_id or step.progress.run_id
    if step.action == "review":
        kind = "review"
    elif step.action == "verify":
        kind = "verify"
    elif run_id and step.progress.status == "in_progress":
        kind = "continue_task"
    else:
        kind = "start_task"
    title = step.section_name
    if step.method_label:
        title = f"{title} · {step.method_label}"
    refs: list[str] = []
    if step.evidence_snapshot is not None:
        refs = list(step.evidence_snapshot.evidence.refs)[:8]
    return SpineAction(
        kind=kind,
        title=title[:300],
        description=(step.reason_text or step.stage)[:500],
        minutes=step.estimated_minutes,
        section_uid=step.section_uid,
        chapter_uid=step.chapter_uid,
        capability_id=step.capability_id,
        method=step.method,
        run_id=run_id,
        why=(step.reason_text or f"周计划第 {step.position} 步")[:500],
        evidence_refs=refs,
    )


def _state_action(state: LearnerStateSnapshot) -> SpineAction | None:
    if not state.next_section_uid or not state.next_action:
        return None
    kind = {
        "review": "review",
        "verify": "verify",
        "continue": "continue_task",
        "start": "start_task",
    }[state.next_action]
    refs = []
    for item in state.weaknesses:
        if item.section_uid == state.next_section_uid:
            refs = list(item.evidence_refs)[:8]
            break
    return SpineAction(
        kind=kind,
        title=(state.next_section_name or "下一步学习")[:300],
        description=(state.next_reason or "按当前学情继续")[:500],
        minutes=(state.next_minutes or 20),
        section_uid=state.next_section_uid,
        chapter_uid=state.next_chapter_uid,
        run_id=state.next_run_id,
        why=(state.next_reason or "课程学情建议的下一步")[:500],
        evidence_refs=refs,
    )


def _task_action(task: dict) -> SpineAction:
    return SpineAction(
        kind="continue_task",
        title=str(task.get("goal") or "继续当前任务")[:300],
        description=("任务已生成，等待确认" if task.get("status") == "awaiting_confirmation"
                     else "继续当前任务，先收尾再换目标")[:500],
        minutes=15,
        run_id=str(task.get("id") or "") or None,
        why="你有进行中的任务；先收尾再换目标。",
    )


def _plan_action(plan: StudyPlanRead) -> SpineAction:
    next_step = plan.next_step
    return SpineAction(
        kind="plan",
        title="确认学习路线",
        description=(plan.message or "已有路线草案，确认后才会成为学习主线。")[:500],
        minutes=5,
        section_uid=next_step.section_uid if next_step is not None else None,
        chapter_uid=next_step.chapter_uid if next_step is not None else None,
        capability_id=next_step.capability_id if next_step is not None else None,
        method=next_step.method if next_step is not None else None,
        why="路线草案还没确认；确认后才知道今天先做哪一步。",
    )


def choose_primary_action(state: LearnerStateSnapshot, plan: StudyPlanRead | None,
                          plan_status: str, task: dict | None) -> SpineAction:
    """任务优先收尾；其次确认草案；再次按已确认路线；最后用课程学情兜底。"""
    if task is not None and task.get("status") in ("active", "paused", "awaiting_confirmation"):
        return _task_action(task)
    if plan is not None and plan_status == "draft":
        return _plan_action(plan)
    if plan is not None and plan_status == "active" and plan.next_step is not None:
        return _step_action(plan.next_step)
    action = _state_action(state)
    if action is not None:
        return action
    if state.review_due_total > 0:
        first = state.review_due_items[0] if state.review_due_items else None
        return SpineAction(
            kind="review",
            title="到期复习",
            description=(f"今天有 {state.review_due_total} 个到期复习项，先用短时复习巩固。"),
            minutes=10,
            section_uid=None,
            chapter_uid=None,
            why="复习到期优先于新内容。",
            evidence_refs=[f"review:{first.id}"] if first is not None else [],
        )
    return SpineAction(kind="none", title="先看课程学情", description="还没有可执行的下一步。",
                       minutes=0, why="缺少目标、路线或可执行任务。")


def next_step(primary: SpineAction, plan: StudyPlanRead | None,
              state: LearnerStateSnapshot) -> SpineNext | None:
    if primary.kind == "none":
        return None
    if primary.kind == "plan":
        return SpineNext(kind="plan", title="确认路线后从第一步开始",
                         success_criteria="路线确认并生成可执行任务")
    if primary.kind == "review":
        return SpineNext(kind="verify", title="复习后回到路线下一步",
                         success_criteria="到期项完成，再继续计划")
    if plan is not None and plan.next_step is not None and primary.kind != "plan":
        follow = plan.next_step
        if primary.section_uid and follow.section_uid == primary.section_uid:
            return SpineNext(kind="verify", title="完成当前任务后安排复验",
                             success_criteria="两道未见题独立通过，并安排隔日复验")
        return SpineNext(kind="task", title=f"下一步：{follow.section_name}"[:300],
                         success_criteria="完成当前任务并独立通过验证")
    return SpineNext(kind="task", title="完成后查看学习路线",
                     success_criteria="完成当前任务并独立通过验证")


def _metacognition(primary: SpineAction) -> SpineMetacognition:
    if primary.kind == "review":
        return SpineMetacognition(
            before="先不看资料，回忆这一项的关键步骤和易错点。",
            during="核对答案时只标记差异，不急着看完整解析。",
            after="合上资料，用自己的话复述一次，并写下仍不确定的点。",
        )
    if primary.kind == "continue_task":
        return SpineMetacognition(
            before="先回顾上次卡点和本次目标，再决定第一步。",
            during="每一步先预测，再对照系统反馈；不要只等答案。",
            after="任务结束后写一句“我原来错在哪、现在怎么区分”。",
        )
    return SpineMetacognition()


def _goal(state: LearnerStateSnapshot, contract: LearningGoalContract | None,
          plan: StudyPlanRead | None) -> SpineGoal:
    if contract is not None:
        payload = contract.contract if isinstance(contract.contract, dict) else {}
        evidence = payload.get("success_evidence") if isinstance(payload.get("success_evidence"), list) else []
        constraints = payload.get("constraints") if isinstance(payload.get("constraints"), list) else []
        return SpineGoal(
            goal_id=contract.goal_id,
            outcome=contract.outcome,
            source="contract",
            success_evidence=[str(item)[:160] for item in evidence[:8]],
            constraints=[str(item)[:160] for item in constraints[:12]],
        )
    if plan is not None and plan.goal_text:
        return SpineGoal(outcome=plan.goal_text, source="plan")
    return SpineGoal(outcome=state.course_name, source="course")


class LearningSpineService:
    """只读学习主线；任务/路线/复习都来自现有服务。"""

    async def build(self, db, student: int, course_id: int, *, window_days: int = 30) -> LearningSpine:
        state = await LearningLearnerStateService().build(
            db, student, course_id, window_days=window_days,
        )
        if state.status != "resolved":
            return LearningSpine(
                status="rejected", message=state.message,
                course_id=state.course_id, course_name=state.course_name,
                captured_at=state.captured_at, evidence_version=state.evidence_version,
                note="课程学情暂不可用；不生成学习主线。",
            )
        plan_result = await LearningStudyPlanService().current(db, student, course_id)
        plan = plan_result.current or plan_result.draft
        plan_status = "active" if plan_result.current is not None else (
            "draft" if plan_result.draft is not None else "none"
        )
        runs = await LearningRunService().list_runs(
            db, student, summary=True, resumable=True, course_id=course_id, limit=1,
        )
        task = runs[0] if runs else None
        contract = await self._contract(db, student, course_id)
        primary = choose_primary_action(state, plan, plan_status, task)
        follow = next_step(primary, plan, state)

        why: list[str] = []
        goal = _goal(state, contract, plan)
        if goal.outcome:
            why.append(f"当前目标：{goal.outcome}")
        if plan is not None and plan.next_step is not None:
            why.append(f"路线第 {plan.next_step.position} 步 / 共 {plan.progress.total} 步")
        if primary.why:
            why.append(primary.why)
        if state.review_due_total:
            why.append(f"今天有 {state.review_due_total} 个到期复习")
        if state.weaknesses:
            why.append(f"最近弱点：{state.weaknesses[0].claim}")
        return LearningSpine(
            course_id=state.course_id,
            course_name=state.course_name,
            captured_at=state.captured_at,
            evidence_version=state.evidence_version,
            goal=goal,
            plan=SpinePlan(
                plan_id=(plan.plan_id if plan is not None else None),
                status=plan_status,
                position=(plan.next_step.position if plan is not None and plan.next_step else None),
                total=(plan.progress.total if plan is not None else None),
                step_id=(plan.next_step.id if plan is not None and plan.next_step else None),
                section_uid=(plan.next_step.section_uid if plan is not None and plan.next_step else None),
                section_name=(plan.next_step.section_name if plan is not None and plan.next_step else None),
                chapter_uid=(plan.next_step.chapter_uid if plan is not None and plan.next_step else None),
                capability_id=(plan.next_step.capability_id if plan is not None and plan.next_step else None),
                method=(plan.next_step.method if plan is not None and plan.next_step else None),
                method_label=(plan.next_step.method_label if plan is not None and plan.next_step else None),
                message=(plan.message if plan is not None else "尚未生成学习路线。"),
            ),
            task=SpineTask(
                run_id=(str(task.get("id")) if task else None),
                goal=(str(task.get("goal")) if task else None),
                status=(str(task.get("status")) if task else None),
                current_activity_id=(task.get("current_activity_id") if task else None),
                next_activity_mode=(task.get("next_activity_mode") if task else None),
                independent_passed=(int(task.get("independent_passed") or 0) if task else 0),
                minutes=(int(task.get("minutes") or 0) or None if task else None),
            ),
            primary_action=primary,
            review_due=state.review_due_total,
            next=follow,
            why=why[:8],
            metacognition=_metacognition(primary),
            note="学习主线只读；任务、判分和掌握度仍由现有账本决定。",
        )

    async def _contract(self, db, student: int, course_id: int) -> LearningGoalContract | None:
        return (await db.execute(select(LearningGoalContract).where(
            LearningGoalContract.stu_id == student,
            LearningGoalContract.course_id == course_id,
            LearningGoalContract.status == "confirmed",
        ).order_by(LearningGoalContract.updated_at.desc(), LearningGoalContract.id.desc()).limit(1))).scalars().first()

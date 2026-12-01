"""诊断驱动路线草案：按弱点、先修、复习和预算排序，只读生成，不创建任务。

P4 课程规划 v2：
- 先修闭包来自 requirement-view 快照；先修未通过时标 blocked，未确认时写入理由；
- 使用合同 time_budget_minutes 限制总时长；
- 每步给出启发式成功率、复习到期引用和可解释的 why；
- 仍然是只读草案，正式路线和任务仍走原入口。
"""
from __future__ import annotations

from sqlalchemy import select

from app.models.learning_run import LearningGoalContract
from app.schemas.learning_agent_contracts import (
    Anchor,
    GoalContract,
    GoalRoute,
    RouteStep,
    validate_contract_bundle,
)
from app.schemas.learning_weakness import WeaknessItem, WeaknessProfile
from app.services.learning_prerequisites import closure, prerequisites_for, section_code

_ORDER = {"active": 0, "pending": 1, "resolved": 2}


def _match(anchor: Anchor, weaknesses: list[WeaknessItem]) -> WeaknessItem | None:
    exact = next((item for item in weaknesses
                  if item.status != "resolved"
                  and item.section_uid == anchor.section_uid
                  and (item.method or "") == (anchor.method or "")
                  and (item.node_name or "") == (anchor.micro_topic_id or "")), None)
    if exact is not None:
        return exact
    method_match = next((item for item in weaknesses
                         if item.status != "resolved"
                         and item.section_uid == anchor.section_uid
                         and anchor.method and item.method == anchor.method), None)
    if method_match is not None:
        return method_match
    return next((item for item in weaknesses
                 if item.status != "resolved" and item.section_uid == anchor.section_uid), None)


def _priority(anchor: Anchor, weakness: WeaknessItem | None) -> tuple[int, int, str]:
    if weakness is None:
        return (3, 0, anchor.anchor_id)
    severity = {"high": 0, "medium": 1, "low": 2}.get(weakness.severity, 3)
    return (_ORDER.get(weakness.status, 3), severity, anchor.anchor_id)


def _section_status(profile: WeaknessProfile) -> dict[str, str]:
    """把画像中的小节状态映射为编号状态；unknown 表示没有足够证据。"""
    result: dict[str, str] = {}
    for item in profile.weaknesses:
        code = section_code(item.section_name)
        if code and code not in result:
            result[code] = item.status
    for item in profile.strengths:
        code = section_code(item.section_name)
        if code:
            result.setdefault(code, "resolved")
    for item in profile.unknowns:
        code = section_code(item.section_name)
        if code:
            result.setdefault(code, "unknown")
    return result


def _prerequisite_codes(code: str | None) -> list[str]:
    if not code:
        return []
    direct = list(prerequisites_for(code))
    transitive = [item for item in closure([code])
                  if item != code and item not in direct]
    return [*direct, *transitive]


def _prerequisite_state(anchor: Anchor, profile: WeaknessProfile) -> tuple[list[str], bool, str]:
    """返回（需要提示的先修引用、是否应阻断、理由）。"""
    code = section_code(anchor.section_name, anchor.label)
    prereqs = _prerequisite_codes(code)
    if not prereqs:
        return [], False, ""
    status = _section_status(profile)
    refs: list[str] = []
    blocked = False
    pending: list[str] = []
    for parent in prereqs:
        state = status.get(parent)
        if state == "resolved":
            continue
        refs.append(f"section:{parent}")
        if state == "active":
            blocked = True
            pending.append(f"{parent} 未通过")
        elif state in (None, "unknown"):
            pending.append(f"{parent} 未确认")
        else:
            pending.append(f"{parent} 待验证")
    reason = "先修：" + "、".join(pending[:3]) if pending else ""
    return refs[:8], blocked, reason


def _estimated_success(weakness: WeaknessItem | None, *, blocked: bool) -> float:
    if blocked:
        return 0.2
    if weakness is None:
        value = 0.6
    else:
        value = {"active": 0.35, "pending": 0.55, "resolved": 0.8}.get(weakness.status, 0.6)
        value += {"high": -0.1, "medium": 0.0, "low": 0.05}.get(weakness.severity, 0.0)
    return round(max(0.05, min(0.95, value)), 2)


def _review_refs(weakness: WeaknessItem | None) -> list[str]:
    if weakness is None or not weakness.evidence.review_due:
        return []
    return [f"review:{weakness.section_uid}"]


def _step(anchor: Anchor, index: int, weakness: WeaknessItem | None,
          previous: str | None, *, reading_only: bool,
          prerequisite_refs: list[str], review_due_refs: list[str],
          why: str, blocked: bool = False) -> RouteStep:
    status = "reading_only" if reading_only else "planned"
    if not anchor.can_teach and not anchor.can_verify:
        status = "blocked"
    elif blocked:
        status = "blocked"
    if weakness is not None and weakness.status == "active":
        capability, action = "practice", "先补练再做同形式新题"
    elif weakness is not None and weakness.status == "pending":
        capability, action = "practice", "完成一次独立验证"
    elif weakness is not None and weakness.status == "resolved":
        capability, action = "review", "隔日复验一次"
    elif anchor.can_verify:
        capability, action = "practice", "做一道针对该锚点的题"
    else:
        capability, action = "tutor", "先阅读或讲解该锚点"
    return RouteStep(
        step_id=f"proposal:{index}",
        position=index,
        anchor_id=anchor.anchor_id,
        capability=capability,
        action=action,
        resource_refs=anchor.resource_refs,
        verification_rule=anchor.verification_rule if anchor.can_verify else None,
        can_verify=anchor.can_verify,
        estimated_minutes=20,
        prerequisite_refs=prerequisite_refs,
        review_due_refs=review_due_refs,
        estimated_success=_estimated_success(weakness, blocked=blocked),
        target_success=0.75,
        why=(why or (weakness.claim if weakness is not None else "按已确认锚点推进"))[:500],
        depends_on=[previous] if previous else [],
        status=status,
        note=(weakness.claim if weakness is not None else "按已确认锚点推进")[:240],
    )


def propose_route(contract: GoalContract, anchors: list[Anchor],
                  profile: WeaknessProfile, *, max_steps: int = 8) -> GoalRoute:
    """按 active→pending→resolved→其他 排序；结合先修、复习和时长预算生成草案。"""
    if not anchors:
        raise ValueError("没有可用锚点")
    ranked = sorted(
        ((anchor, _match(anchor, profile.weaknesses)) for anchor in anchors),
        key=lambda pair: _priority(*pair),
    )
    status_map = _section_status(profile)
    anchor_by_code: dict[str, Anchor] = {}
    for anchor in anchors:
        code = section_code(anchor.section_name, anchor.label)
        if code:
            anchor_by_code.setdefault(code, anchor)

    # 复合目标里先修锚点已在合同中时，先插入一个可执行先修步骤；
    # 单目标没有先修锚点，仍只提示 prerequisite_refs 并在需要时标 blocked。
    ordered: list[tuple[Anchor, WeaknessItem | None, bool, str]] = []
    seen: set[str] = set()
    handled: set[str] = set()
    for anchor, weakness in ranked:
        code = section_code(anchor.section_name, anchor.label)
        for prereq_code in _prerequisite_codes(code):
            state = status_map.get(prereq_code)
            if state not in ("active", "pending"):
                continue
            prereq_anchor = anchor_by_code.get(prereq_code)
            if prereq_anchor is None or prereq_anchor.anchor_id in seen:
                continue
            if prereq_anchor.anchor_id == anchor.anchor_id:
                continue
            ordered.append((prereq_anchor, _match(prereq_anchor, profile.weaknesses),
                            True, prereq_code))
            seen.add(prereq_anchor.anchor_id)
            handled.add(prereq_code)
        if anchor.anchor_id in seen:
            continue
        ordered.append((anchor, weakness, False, code or ""))
        seen.add(anchor.anchor_id)

    budget = contract.time_budget_minutes
    steps: list[RouteStep] = []
    previous: str | None = None
    total_minutes = 0
    skipped_for_budget = 0
    for anchor, weakness, is_prereq, anchor_code in ordered:
        if len(steps) >= max_steps:
            break
        prereq_refs, prereq_blocked, prereq_reason = _prerequisite_state(anchor, profile)
        review_refs = _review_refs(weakness)
        why_parts = []
        if is_prereq:
            why_parts.append(f"先修：{anchor_code} 尚未通过或待验证，先补这一节")
        if weakness is not None:
            why_parts.append(f"弱点：{weakness.claim}（{weakness.status}）")
        if prereq_reason:
            why_parts.append(prereq_reason)
        if review_refs:
            why_parts.append(f"到期复习 {weakness.evidence.review_due} 项")
        why = "；".join(why_parts) or "按已确认锚点推进"
        if budget is not None and steps and total_minutes + 20 > budget:
            skipped_for_budget += 1
            continue
        reading_only = not anchor.can_verify and anchor.can_teach
        unhandled = [code for code in _prerequisite_codes(anchor_code) if code not in handled]
        blocked = prereq_blocked and not is_prereq and bool(unhandled)
        step = _step(
            anchor, len(steps), weakness, previous, reading_only=reading_only,
            prerequisite_refs=prereq_refs, review_due_refs=review_refs,
            why=why, blocked=blocked,
        )
        steps.append(step)
        previous = step.step_id
        total_minutes += step.estimated_minutes
    if not steps:
        raise ValueError("时间预算不足以生成至少一个路线步骤")
    blocked = [step.note for step in steps if step.status == "blocked"]
    notes = f"按弱点、先修、复习和预算生成 {len(steps)} 步只读草案；不创建任务"
    if budget is not None:
        notes += f"；预算 {budget} 分钟，已用 {total_minutes} 分钟"
    if skipped_for_budget:
        notes += f"，因预算跳过 {skipped_for_budget} 步"
    route = GoalRoute(
        goal_id=contract.goal_id,
        steps=steps,
        blocked=blocked[:8],
        notes=notes,
    )
    validate_contract_bundle(contract, anchors, route)
    return route


class LearningRoutePlannerService:
    """读取本人已确认合同，结合只读弱点画像生成路线草案。"""

    async def propose_for_contract(self, db, student: int, goal_id: str,
                                   version: int) -> GoalRoute:
        from app.services.learning_weakness_profile import LearningWeaknessProfileService

        row = (await db.execute(select(LearningGoalContract).where(
            LearningGoalContract.stu_id == student,
            LearningGoalContract.goal_id == goal_id,
            LearningGoalContract.version == version,
        ))).scalars().first()
        if row is None:
            raise LookupError("目标合同不存在或不可访问")
        contract = GoalContract.model_validate(row.contract)
        anchors = [Anchor.model_validate(item) for item in (row.anchors or [])]
        profile = await LearningWeaknessProfileService().build(db, student, row.course_id)
        return propose_route(contract, anchors, profile)

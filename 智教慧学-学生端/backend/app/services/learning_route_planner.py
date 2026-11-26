"""诊断驱动路线草案：按弱点和锚点排序，只读生成，不创建任务。"""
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


def _step(anchor: Anchor, index: int, weakness: WeaknessItem | None,
          previous: str | None, *, reading_only: bool) -> RouteStep:
    status = "reading_only" if reading_only else "planned"
    if not anchor.can_teach and not anchor.can_verify:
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
        depends_on=[previous] if previous else [],
        status=status,
        note=(weakness.claim if weakness is not None else "按已确认锚点推进")[:240],
    )


def propose_route(contract: GoalContract, anchors: list[Anchor],
                  profile: WeaknessProfile, *, max_steps: int = 8) -> GoalRoute:
    """按 active→pending→resolved→其他 排序；没有资源的锚点标 blocked。"""
    if not anchors:
        raise ValueError("没有可用锚点")
    ranked = sorted(
        ((anchor, _match(anchor, profile.weaknesses)) for anchor in anchors),
        key=lambda pair: _priority(*pair),
    )[:max_steps]
    steps: list[RouteStep] = []
    previous: str | None = None
    for index, (anchor, weakness) in enumerate(ranked):
        reading_only = not anchor.can_verify and anchor.can_teach
        step = _step(anchor, index, weakness, previous, reading_only=reading_only)
        steps.append(step)
        previous = step.step_id
    blocked = [step.note for step in steps if step.status == "blocked"]
    route = GoalRoute(
        goal_id=contract.goal_id,
        steps=steps,
        blocked=blocked[:8],
        notes=f"按弱点和锚点生成 {len(steps)} 步只读草案；不创建任务",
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

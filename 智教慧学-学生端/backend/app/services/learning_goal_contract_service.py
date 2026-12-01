"""已确认目标的合同、锚点与路线：只生成结构，不创建任务或写账本。"""
from __future__ import annotations

import logging
from uuid import uuid4

from sqlalchemy import func, select, update

from app.models.learning_run import LearningGoalContract
from app.models.study_plan import LearningStudyPlan
from app.schemas.learning_agent_contracts import (
    Anchor,
    GoalContract,
    GoalRoute,
    GoalScopeRef,
    RouteStep,
    validate_contract_bundle,
)
from app.schemas.learning_goal import ConfirmedGoal, ConfirmedGoalRoute, GoalRouteStep
from app.services.learning_micro_topics import micro_topics_for
from app.services.learning_verification_rules import method_rule_id


def _dedupe(values: list[str], limit: int) -> list[str]:
    return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))[:limit]


class LearningGoalContractService:
    """把已确认目标冻结成合同、锚点和路线；同一会话版本只建一次。"""

    async def _supersede_previous(self, db, student: int, course_id: int) -> None:
        """新目标版本确认后，旧合同和旧合同路线失效；旧任务本身保持可读。"""
        previous = (await db.execute(select(LearningGoalContract).where(
            LearningGoalContract.stu_id == student,
            LearningGoalContract.course_id == course_id,
            LearningGoalContract.status == "confirmed",
        ))).scalars().all()
        if not previous:
            return
        for row in previous:
            row.status = "superseded"
        # 只失效由合同自动生成的路线；学生手工草案不因换目标被覆盖。
        await db.execute(update(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == student,
            LearningStudyPlan.course_id == course_id,
            LearningStudyPlan.status.in_(("active", "draft")),
            LearningStudyPlan.request_id.like("contract:%"),
        ).values(status="superseded", ended_at=func.now()))
        await db.flush()

    async def ensure(self, db, student: int, course, session_id: str,
                     confirmed: ConfirmedGoal, route: ConfirmedGoalRoute) -> LearningGoalContract:
        goal_id = f"goal:{session_id}:{confirmed.version}"
        existing = (await db.execute(select(LearningGoalContract).where(
            LearningGoalContract.stu_id == student,
            LearningGoalContract.goal_id == goal_id,
            LearningGoalContract.version == confirmed.version,
        ))).scalars().first()
        if existing is not None:
            return existing
        contract, anchors, goal_route = self.build(
            student=student, course_id=course.course_id, session_id=session_id,
            confirmed=confirmed, confirmed_route=route,
        )
        await self._supersede_previous(db, student, course.course_id)
        row = LearningGoalContract(
            id=f"goal-contract-{uuid4().hex[:24]}",
            stu_id=student,
            course_id=course.course_id,
            goal_id=goal_id,
            version=confirmed.version,
            status="confirmed",
            outcome=contract.outcome,
            contract=contract.model_dump(mode="json"),
            anchors=[anchor.model_dump(mode="json") for anchor in anchors],
            route=goal_route.model_dump(mode="json"),
        )
        db.add(row)
        await db.flush()
        try:
            # 合同路线首次落成学习路线草案；已有 active/draft 时不覆盖。
            # 嵌套事务保证路线写入失败不会回滚正在创建的学习任务；测试替身
            # 没有 begin_nested 时退化为直接调用，由调用方回滚。
            from app.services.learning_course_status_service import LearningStudyPlanService
            nested = getattr(db, "begin_nested", None)
            if nested is None:
                await LearningStudyPlanService().draft_from_contract(db, student, row)
            else:
                async with nested():
                    await LearningStudyPlanService().draft_from_contract(db, student, row)
        except Exception as exc:  # pragma: no cover - 数据缺口时保持任务可创建
            logging.getLogger(__name__).warning("目标合同路线未写入学习路线草案：%s", exc)
        return row

    @staticmethod
    def build(*, student: int, course_id: int, session_id: str,
              confirmed: ConfirmedGoal, confirmed_route: ConfirmedGoalRoute
              ) -> tuple[GoalContract, list[Anchor], GoalRoute]:
        goal_id = f"goal:{session_id}:{confirmed.version}"
        plan = confirmed.plan
        includes: list[GoalScopeRef] = []
        scope = plan.scope
        if scope.kind == "section" and scope.section_uid:
            includes.append(GoalScopeRef(kind="section", ref=scope.section_uid,
                                         label=scope.section_name or scope.section_uid))
        elif scope.kind == "chapter" and scope.chapter_uid:
            includes.append(GoalScopeRef(kind="chapter", ref=scope.chapter_uid,
                                         label=scope.chapter_name or scope.chapter_uid))
        elif scope.kind == "course":
            includes.append(GoalScopeRef(kind="course", ref=str(course_id), label="整门课"))
        else:
            for option in scope.options:
                kind = "section" if option.kind == "section" else "chapter"
                includes.append(GoalScopeRef(kind=kind, ref=option.uid, label=option.name))
        for step in confirmed_route.steps:
            if step.section_uid and not any(item.ref == step.section_uid for item in includes):
                includes.append(GoalScopeRef(kind="section", ref=step.section_uid, label=step.title))
        if not includes and confirmed_route.steps:
            first = confirmed_route.steps[0]
            includes.append(GoalScopeRef(kind="section", ref=first.section_uid, label=first.title))
        if not includes:
            raise ValueError("已确认目标没有可用的包含范围")
        seen: set[tuple[str, str]] = set()
        unique_includes: list[GoalScopeRef] = []
        for item in includes:
            key = (item.kind, item.ref)
            if key not in seen:
                seen.add(key)
                unique_includes.append(item)
        includes = unique_includes

        included_keys = {(item.kind, item.ref) for item in includes}
        excludes = []
        excluded_keys: set[tuple[str, str]] = set()
        for item in plan.excluded:
            kind = "section" if item.kind == "section" else "chapter"
            key = (kind, item.uid)
            if key in included_keys or key in excluded_keys:
                continue
            excluded_keys.add(key)
            excludes.append(GoalScopeRef(kind=kind, ref=item.uid, label=item.name))
        outcome = " ".join(part for part in (plan.action, plan.object) if part).strip()
        outcome = outcome or scope.message or "完成已确认学习目标"
        evidence = _dedupe([plan.evidence], 8)
        if not evidence:
            evidence = [f"完成 {len(confirmed_route.steps)} 个路线步骤并通过独立验证"]
        constraints = _dedupe([
            *plan.conditions,
            *plan.preferences,
            *(f"排除方法：{method}" for method in plan.excluded_methods),
        ], 12)
        contract = GoalContract(
            goal_id=goal_id,
            version=confirmed.version,
            status="confirmed",
            outcome=outcome[:400],
            include=includes[:12],
            exclude=excludes[:12],
            constraints=constraints,
            success_evidence=evidence,
            time_budget_minutes=confirmed.minutes,
            raw_quotes=_dedupe(list(plan.quotes), 12),
            notes=f"由已确认目标 {session_id} 版本 {confirmed.version} 生成",
        )

        anchors: list[Anchor] = []
        steps: list[RouteStep] = []
        previous: str | None = None
        for index, step in enumerate(confirmed_route.steps):
            anchor_id = f"anchor:{session_id}:{confirmed.version}:{index}"
            capability = step.capability
            capability_id = (
                capability.capability_id if capability is not None else (step.capability_id or "")
            )
            rule = None
            if capability is not None and capability.rule_id:
                rule = capability.rule_id
            if rule is None and step.method and capability_id:
                rule = method_rule_id(capability_id, step.method)
            reading_only = bool(capability is not None and capability.reading_only)
            can_verify = bool(rule and not reading_only)
            resource_refs = []
            if capability is not None:
                resource_refs = [f"section:{item.section_uid}" for item in capability.materials]
            resource_refs = _dedupe([*resource_refs, f"section:{step.section_uid}"], 16)
            label = (capability.label if capability is not None else step.title)[:255]
            level = "method" if step.method else "section"
            anchors.append(Anchor(
                anchor_id=anchor_id,
                level=level,
                label=label,
                section_uid=step.section_uid,
                section_name=step.title,
                method=step.method or None,
                can_teach=bool(resource_refs),
                can_verify=can_verify,
                resource_refs=resource_refs,
                verification_rule=rule,
                question_tags=[step.method] if step.method else [],
                confidence="high" if capability is not None else "medium",
                source="confirmed_goal",
                action_option_id=step.action_option_id,
            ))
            for topic in micro_topics_for(step.title, step.method):
                if not topic.can_verify or any(item.micro_topic_id == topic.id for item in anchors):
                    continue
                anchors.append(topic.to_anchor(step.section_uid, step.title))
            micro_anchor = next((item for item in anchors
                                 if item.level == "micro_topic" and item.can_verify
                                 and item.section_uid == step.section_uid
                                 and (item.method or "") == (step.method or "")), None)
            # 没有显式安排时，路线步骤直接引用微知识点锚点；显式安排仍保留原锚点。
            route_anchor = micro_anchor if micro_anchor is not None and not step.action_option_id else None
            route_anchor_id = route_anchor.anchor_id if route_anchor is not None else anchor_id
            step_id = f"route:{session_id}:{confirmed.version}:{index}"
            steps.append(RouteStep(
                step_id=step_id,
                position=index,
                anchor_id=route_anchor_id,
                capability="tutor" if reading_only else "practice",
                action=(step.reason or f"{step.title}：{step.method or '完成本节'}")[:120],
                resource_refs=list(route_anchor.resource_refs) if route_anchor is not None else resource_refs,
                verification_rule=(route_anchor.verification_rule
                                   if route_anchor is not None else rule),
                can_verify=can_verify,
                estimated_minutes=step.minutes,
                depends_on=[previous] if plan.ordered and previous else [],
                status=(
                    "blocked" if step.state == "blocked" else
                    "reading_only" if reading_only else "planned"
                ),
                note=step.scope,
            ))
            previous = step_id
        goal_route = GoalRoute(
            goal_id=goal_id, steps=steps, blocked=list(confirmed_route.gaps or [])[:8],
            notes=f"已确认路线：{len(steps)} 步",
        )
        validate_contract_bundle(contract, anchors, goal_route)
        return contract, anchors, goal_route

    @staticmethod
    def anchor_for_step(contract: LearningGoalContract, step: GoalRouteStep) -> str | None:
        anchors = [Anchor.model_validate(item) for item in (contract.anchors or [])]
        if step.action_option_id:
            matched = next((item for item in anchors
                            if item.action_option_id == step.action_option_id), None)
            if matched is not None:
                return matched.anchor_id
        # 没有显式安排时，优先把任务锚到已登记且有验证规则的微知识点；
        # 这样任务仍只绑一个锚点，但弱点画像和复习能落到更细的节点。
        micro = next((item for item in anchors
                      if item.level == "micro_topic" and item.can_verify
                      and item.section_uid == step.section_uid
                      and (item.method or "") == (step.method or "")), None)
        if micro is not None:
            return micro.anchor_id
        matched = next((item for item in anchors
                        if item.section_uid == step.section_uid and (item.method or "") == (step.method or "")),
                       None)
        if matched is None:
            matched = next((item for item in anchors if item.section_uid == step.section_uid), None)
        return matched.anchor_id if matched is not None else None

    @staticmethod
    def public(contract: LearningGoalContract) -> dict:
        return {
            "id": contract.id,
            "goal_id": contract.goal_id,
            "version": contract.version,
            "status": contract.status,
            "outcome": contract.outcome,
            "contract": contract.contract,
            "anchors": contract.anchors,
            "route": contract.route,
            "created_at": contract.created_at.isoformat() if contract.created_at else None,
        }

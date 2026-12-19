"""学生主动核验：全课程路线步骤旁「我会了，先考我」。

边界：
- 只读路线计划，不改任务、掌握度或正式判分；
- 一次短题通过只追加核验证据；同一路线步骤需要题形数量达到原两项证据
  标准后，才生成待确认的调整草案；
- 提示、退出、路线版本变化都保留原安排。
"""
from __future__ import annotations
from app.core.unit_of_work import commit_or_flush

import hashlib
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_route_verification import LearningRouteVerification
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep
from app.schemas.learning_course_status import StudyPlanRead
from app.schemas.learning_route_verification import (
    RouteVerificationHint,
    RouteVerificationHintRequest,
    RouteVerificationIssueRequest,
    RouteVerificationQuestion,
    RouteVerificationQuestionOption,
    RouteVerificationResult,
    RouteVerificationSubmitRequest,
)
from app.services.learning_course_status_service import LearningStudyPlanService
from app.services.learning_general_resources import (
    exposed_rule_variants,
    reserved_verification_variants,
)
from app.services.learning_preview_exposure import record_preview_exposure
from app.services.learning_run_service import LearningRunService
from app.services.teaching_runtime.p4 import course_checkpoints

# 全课程已登记的知识点都可发起主动核验；具体题面仍由现有规则题生成器决定。
VERIFICATION_TTL_MINUTES = 30


def _now():
    from app.services.teaching_runtime.p3.runtime import utcnow

    return utcnow()


def _section_code(step) -> str:
    import re

    match = re.match(r"\s*(\d+\.\d+)", str(step.section_name or ""))
    if match:
        return match.group(1)
    section = str(step.section_uid or "")
    return section.removeprefix("section.") if section.startswith("section.") else ""


def _topic(step) -> str:
    """把路线步骤映射到现有检查点目录的 topic key。

    方法级步骤优先走方法目录；小节级步骤走 ``section:<编号>``；细目标/检查点
    capability 若已在目录中则直接复用。只复用现有规则题，不新建题库。
    """
    topics = course_checkpoints.course_registry()[0]
    method = str(getattr(step, "method", "") or "")
    if method:
        if method in topics:
            return method
        if f"method:{method}" in topics:
            return f"method:{method}"
    capability = str(getattr(step, "capability_id", "") or "")
    if capability in topics:
        return capability
    code = _section_code(step)
    if code:
        key = f"section:{code}"
        if key in topics:
            return key
    return ""


def _method(step) -> str:
    return str(getattr(step, "method", "") or "")


def _question_payload(question) -> dict:
    return question.model_dump(mode="json")


def _completion_standard(step, forms: list[tuple[str, str]]) -> str:
    labels = "、".join(label for _, label in forms)
    return (
        f"「{step.section_name}」原核验标准需要 {len(forms)} 种题形证据（{labels}）；"
        "标记为通过的短题只追加一种题形，不计分、不写掌握度。"
    )


class LearningRouteVerificationService:
    async def _plan(self, db, student: int, plan_id: int, *, lock: bool = False):
        query = select(LearningStudyPlan).where(
            LearningStudyPlan.id == plan_id,
            LearningStudyPlan.stu_id == student,
        )
        if lock and db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        plan = (await db.execute(query)).scalars().first()
        if plan is None:
            raise HTTPException(404, "学习路线不存在或无权访问")
        await LearningRunService()._course(db, student, int(plan.course_id))
        return plan

    async def _step(self, db, plan, step_id: int) -> LearningStudyPlanStep:
        row = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.id == step_id,
            LearningStudyPlanStep.plan_id == plan.id,
        ))).scalars().first()
        if row is None:
            raise HTTPException(404, "路线步骤不存在或不属于当前路线")
        return row

    @staticmethod
    async def _plan_step_read(db, student: int, plan) -> StudyPlanRead:
        return await LearningStudyPlanService().read(db, student, plan.id)

    async def _existing_request(self, db, student: int, request_id: str):
        return (await db.execute(select(LearningRouteVerification).where(
            LearningRouteVerification.stu_id == student,
            LearningRouteVerification.request_id == request_id,
        ))).scalars().first()

    async def _question_response(self, row: LearningRouteVerification, step) -> RouteVerificationQuestion:
        question = course_checkpoints.RuleQuestion.model_validate(row.question)
        forms = course_checkpoints_forms(step)
        return RouteVerificationQuestion(
            verification_id=row.id,
            plan_id=int(row.plan_id),
            plan_version=int(row.plan_version),
            step_id=int(row.step_id),
            section_uid=row.section_uid,
            section_name=step.section_name,
            method=_method(step) or None,
            method_label=step.section_name or course_checkpoints.exercise_scope(_topic(step))[0],
            basis=f"路线第 {step.position} 步「{step.section_name}」：{step.reason_text or '当前薄弱或待核验'}",
            scope=(
                f"本次只核验「{step.section_name}」的一道未见短题；"
                "不会改任务、掌握度或正式判分，退出后可继续原路线。"
            ),
            prompt=question.prompt(),
            options=[
                RouteVerificationQuestionOption(id=key, label=value)
                for key, value in question.choices.items()
            ],
            allow_free_text=not bool(question.choices),
            hint_available=True,
            expires_at=row.expires_at,
            completion_standard=_completion_standard(step, forms),
        )

    async def issue(self, db, student: int, plan_id: int,
                    body: RouteVerificationIssueRequest) -> RouteVerificationQuestion:
        plan = await self._plan(db, student, plan_id, lock=True)
        if plan.status != "active":
            raise HTTPException(409, "只有当前使用中的路线可以发起核验")
        step = await self._step(db, plan, body.step_id)
        plan_read = await self._plan_step_read(db, student, plan)
        target = next((item for item in plan_read.steps if item.id == step.id), None)
        if target is None:
            raise HTTPException(409, "路线步骤已失效，请刷新路线")
        if target.completed:
            raise HTTPException(409, "该步骤已通过，不需要再核验")
        if not target.available:
            raise HTTPException(409, "该步骤当前不可用，请刷新路线")

        existing = await self._existing_request(db, student, body.request_id)
        if existing is not None:
            if int(existing.plan_id) != int(plan.id) or int(existing.step_id) != int(step.id):
                raise HTTPException(409, "同一请求标识对应了不同路线步骤")
            if existing.status != "open":
                raise HTTPException(409, "这次核验已经结束，请刷新结果或重新发起")
            return await self._question_response(existing, step)

        topic = _topic(target)
        known = set(await exposed_rule_variants(
            db, student, int(plan.course_id), include_pilot_shapes=True,
        ))
        known.update(await reserved_verification_variants(
            db, student, int(plan.course_id), include_pilot_shapes=True,
        ))
        question = course_checkpoints.select_question(topic, "", "probe", known)
        if question is None:
            raise HTTPException(
                409, "当前没有可判定的未见短题；可以继续原路线，或稍后再试。",
            )
        exposure = await record_preview_exposure(
            db, student=student, course_id=int(plan.course_id),
            source_kind="runtime_preview",
            source_id=f"route:{plan.id}:step:{step.id}",
            section_uid=step.section_uid,
            variant_signature=question.shape,
        )
        if exposure is None:
            raise HTTPException(409, "这道题的曝光状态无法确认，请稍后重试")

        row = LearningRouteVerification(
            id=f"rv-{uuid4().hex[:20]}",
            stu_id=student,
            course_id=int(plan.course_id),
            plan_id=int(plan.id),
            plan_version=int(plan.plan_version or 0),
            step_id=int(step.id),
            section_uid=step.section_uid,
            topic=topic,
            question_shape=question.shape,
            question=_question_payload(question),
            status="open",
            hinted=0,
            request_id=body.request_id,
            expires_at=_now() + timedelta(minutes=VERIFICATION_TTL_MINUTES),
            created_at=_now(),
        )
        db.add(row)
        await commit_or_flush(db)
        await db.refresh(row)
        return await self._question_response(row, step)

    async def hint(self, db, student: int, plan_id: int, verification_id: str,
                   body: RouteVerificationHintRequest) -> RouteVerificationHint:
        row = (await db.execute(select(LearningRouteVerification).where(
            LearningRouteVerification.id == verification_id,
            LearningRouteVerification.stu_id == student,
            LearningRouteVerification.plan_id == plan_id,
        ))).scalars().first()
        if row is None:
            raise HTTPException(404, "核验不存在或无权访问")
        if row.status != "open":
            raise HTTPException(409, "这次核验已经结束，请重新发起")
        question = course_checkpoints.RuleQuestion.model_validate(row.question)
        if not row.hinted:
            row.hinted = 1
            await commit_or_flush(db)
        return RouteVerificationHint(
            verification_id=row.id,
            hint=question.hint or "先圈出题面给的条件，按题目指定规则只推一步。",
        )

    async def submit(self, db, student: int, plan_id: int, verification_id: str,
                     body: RouteVerificationSubmitRequest) -> RouteVerificationResult:
        query = select(LearningRouteVerification).where(
            LearningRouteVerification.id == verification_id,
            LearningRouteVerification.stu_id == student,
            LearningRouteVerification.plan_id == plan_id,
        )
        if db.get_bind().dialect.name != "sqlite":
            query = query.with_for_update()
        row = (await db.execute(query)).scalars().first()
        if row is None:
            raise HTTPException(404, "核验不存在或无权访问")
        if row.status != "open":
            if row.result:
                return RouteVerificationResult.model_validate(row.result)
            raise HTTPException(409, "这次核验已经结束，请重新发起")

        plan = await self._plan(db, student, int(row.plan_id), lock=True)
        step = await self._step(db, plan, int(row.step_id))
        if (plan.status != "active" or int(plan.plan_version or 0) != int(row.plan_version)
                or step.section_uid != row.section_uid):
            row.status = "stale"
            row.finished_at = _now()
            await commit_or_flush(db)
            raise HTTPException(409, "路线版本已变化，请刷新路线后重新核验")
        if row.expires_at and row.expires_at < _now():
            row.status = "stale"
            row.finished_at = _now()
            await commit_or_flush(db)
            raise HTTPException(409, "这次核验已过期，请重新发起")

        question = course_checkpoints.RuleQuestion.model_validate(row.question)
        forms = course_checkpoints_forms(step)
        standard = _completion_standard(step, forms)
        basis = f"路线第 {step.position} 步「{step.section_name}」：{step.reason_text or '当前薄弱或待核验'}"
        evidence_ref = f"route-verification:{row.id}"

        if body.exited:
            row.status = "exited"
            row.finished_at = _now()
            result = RouteVerificationResult(
                verification_id=row.id, status="exited", correct=None, independent=False,
                message="已退出核验，原路线和学习任务保持不变。",
                basis=basis, completion_standard=standard, evidence_ref=evidence_ref,
            )
            row.result = result.model_dump(mode="json")
            await commit_or_flush(db)
            return result

        if body.used_hint:
            row.hinted = 1
        answer = question.answer(body.answer)
        if answer is None:
            raise HTTPException(422, "答案格式无法识别，请按题面要求填写。")
        expected = tuple(question.key.split(","))
        correct = answer == expected
        independent = bool(correct and not row.hinted)
        status = "passed" if independent else ("assisted" if correct else "failed")
        row.status = status
        row.answer_digest = hashlib.sha256(",".join(answer).encode("utf-8")).hexdigest()
        row.finished_at = _now()

        verified_forms: list[str] = []
        meets = False
        adjustment: StudyPlanRead | None = None
        if independent:
            passed = (await db.execute(select(LearningRouteVerification).where(
                LearningRouteVerification.stu_id == student,
                LearningRouteVerification.plan_id == row.plan_id,
                LearningRouteVerification.step_id == row.step_id,
                LearningRouteVerification.status == "passed",
                LearningRouteVerification.hinted == 0,
            ))).scalars().all()
            verified_forms = sorted({
                str((item.question or {}).get("field") or item.question_shape)
                for item in passed
            })
            required = max(1, len(forms))
            meets = len(verified_forms) >= required
            if meets:
                adjustment = await self._adjustment_draft(db, plan, step, row)

        required = max(1, len(forms))
        remaining = max(0, required - len(verified_forms)) if independent else required
        if status == "passed" and meets:
            message = "这次短题独立通过，已达到原两项题形证据标准；已生成待确认的路线调整草案。"
        elif status == "passed":
            message = f"这次短题独立通过，已记录一种题形证据；还需要 {remaining} 种不同题形才能达到原完成标准。"
        elif status == "assisted":
            message = "这次作答使用了提示，不能算独立通过；原安排保留，可以换一道未见题再试。"
        else:
            message = "这次短题未通过，原安排保留；可以先复习对应规则，再换一道未见题。"
        result = RouteVerificationResult(
            verification_id=row.id, status=status, correct=correct, independent=independent,
            message=message, basis=basis, completion_standard=standard,
            meets_original_standard=meets, verified_forms=verified_forms,
            remaining_forms=remaining, evidence_ref=evidence_ref,
            explanation=question.explanation if correct else question.hint,
            adjustment=adjustment,
        )
        # 主动核验的独立结果可作为 transfer 维度证据；无方法节点 UID 时不猜不写。
        # 持久化步骤只存 capability_id，方法名从当前路线读取投影解析（与 issue 同源）。
        method_name = _method(step)
        if not method_name:
            try:
                plan_read = await self._plan_step_read(db, student, plan)
                target = next((item for item in plan_read.steps if item.id == step.id), None)
                method_name = str(getattr(target, "method", "") or "")
            except Exception:
                method_name = ""
        if method_name:
            try:
                from app.services.ability_mastery_service import AbilityMasteryService
                from app.services.learning_ability_dimensions import dimensions_for_node

                coverage = json.loads((Path(__file__).with_name("learning_prerequisite_coverage.json"))
                                      .read_text(encoding="utf-8"))
                info = (coverage.get("methods") or {}).get(method_name) or {}
                node_uid = info.get("node_uid")
                node_name = info.get("node_name")
                if node_uid and "transfer" in dimensions_for_node(node_uid, node_name):
                    await AbilityMasteryService().record_evidence(
                        db, student, int(plan.course_id), node_uid, node_name, "transfer",
                        "correct" if correct else "wrong",
                        independent=independent, kg_id=plan.kg_id,
                        occurred_at=_now(), different_shape=True, commit=False,
                    )
            except Exception:
                pass
        row.result = result.model_dump(mode="json")
        await commit_or_flush(db)
        return result

    async def _adjustment_draft(self, db, plan, step, verification) -> StudyPlanRead | None:
        request_id = f"rv-draft:{verification.id}"[:100]
        existing = (await db.execute(select(LearningStudyPlan).where(
            LearningStudyPlan.stu_id == plan.stu_id,
            LearningStudyPlan.course_id == plan.course_id,
            LearningStudyPlan.request_id == request_id,
        ))).scalars().first()
        if existing is not None:
            return await LearningStudyPlanService().read(db, int(plan.stu_id), existing.id)
        rows = (await db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        remaining = [item for item in rows if item.id != step.id]
        if not remaining:
            return None
        await db.execute(
            LearningStudyPlan.__table__.update().where(
                LearningStudyPlan.stu_id == plan.stu_id,
                LearningStudyPlan.course_id == plan.course_id,
                LearningStudyPlan.status == "draft",
            ).values(status="superseded")
        )
        draft = LearningStudyPlan(
            stu_id=plan.stu_id,
            course_id=plan.course_id,
            kg_id=plan.kg_id,
            status="draft",
            goal_text=plan.goal_text,
            deadline=plan.deadline,
            weekly_minutes=plan.weekly_minutes,
            summary=(
                f"按主动核验调整：学生独立通过「{step.section_name}」的两种题形证据，"
                f"从原路线移除该步，保留其余 {len(remaining)} 步。"
            ),
            rationale=(
                f"依据学生主动核验 {verification.id}：{verification.question_shape}；"
                "只生成待确认草案，不自动生效，不写掌握度或正式判分。"
            ),
            evidence_version=plan.evidence_version,
            evidence_captured_at=plan.evidence_captured_at,
            request_id=request_id,
        )
        db.add(draft)
        await db.flush()
        for position, item in enumerate(remaining, start=1):
            db.add(LearningStudyPlanStep(
                plan_id=draft.id,
                position=position,
                chapter_uid=item.chapter_uid,
                chapter_name=item.chapter_name,
                section_uid=item.section_uid,
                section_name=item.section_name,
                capability_id=item.capability_id,
                action=item.action,
                stage=item.stage,
                reason_code="route_verification",
                reason_text=f"原路线第 {item.position} 步；主动核验调整后顺延",
                estimated_minutes=item.estimated_minutes,
                evidence_snapshot=item.evidence_snapshot,
            ))
        await commit_or_flush(db)
        return await LearningStudyPlanService().read(db, int(plan.stu_id), draft.id)


def course_checkpoints_forms(step) -> list[tuple[str, str]]:
    from app.services.learning_two_evidence import forms_for

    return forms_for(str(step.capability_id or ""), _method(step))

"""学生卡：把现有掌握度、弱点、误区、复习、投入度组合成只读快照。

边界：
- 只读投影，不新建第二套掌握度，不写学习账本；
- belief 是 5 分制换算的启发式投影，不是校准概率；
- 个性化关闭时返回空白卡，不把个人记录带入教学决策。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.models.consolidation import ReviewItem, UserPreference
from app.models.learning_run import LearnerCourseState, LearningAttempt, LearningRun
from app.models.mistake_pattern import MistakePattern
from app.schemas.learning_course_status import (
    CourseStatus,
    CourseStatusRequest,
    SectionStatus,
)
from app.schemas.learning_personalization import (
    LearnerEngagement,
    LearnerHintDependence,
    LearnerMasteryItem,
    LearnerMisconception,
    LearnerPreferences,
    LearnerReviewItem,
    LearnerStateSnapshot,
    LearnerStuckPoint,
    LearnerWeakness,
)
from app.schemas.learning_weakness import WeaknessProfile
from app.services.consolidation_service import ReviewService
from app.services.learning_course_status_service import LearningCourseStatusService
from app.services.learning_run_service import now
from app.services.learning_reflection import LearningReflectionService
from app.services.learning_strategy_attempts import LearningStrategyAttemptService
from app.services.learning_weakness_profile import LearningWeaknessProfileService

_UNCERTAINTY = {"strong": 0.10, "medium": 0.20, "weak": 0.35, "insufficient": 0.50}


def _uncertainty(strength: str) -> float:
    return _UNCERTAINTY.get(strength, 0.50)


def _mastery_item(node, section: SectionStatus) -> LearnerMasteryItem:
    degree = max(0.0, min(5.0, float(node.mastery_degree or 0)))
    return LearnerMasteryItem(
        node_name=str(node.node_name)[:160],
        section_uid=section.section_uid,
        section_name=section.section_name,
        belief=round(degree / 5.0, 4),
        uncertainty=_uncertainty(section.evidence.evidence_strength),
        mastery_degree=round(degree, 2),
        mastery_band=node.mastery_band,
        mastery_label=node.mastery_label,
        answered=max(0, int(node.answered or 0)),
        correct=max(0, int(node.correct or 0)),
        accuracy=node.accuracy,
        last_answered_at=node.last_answered_at,
        evidence_refs=list(section.evidence.refs)[:8],
    )


def mastery_items(status: CourseStatus) -> tuple[list[LearnerMasteryItem], list[LearnerMasteryItem]]:
    """按节点聚合弱/强知识点；同一节点保留证据更多的一条。"""
    weak: dict[str, LearnerMasteryItem] = {}
    strong: dict[str, LearnerMasteryItem] = {}
    for chapter in status.chapters:
        for section in chapter.sections:
            for node in section.evidence.weak_nodes:
                item = _mastery_item(node, section)
                current = weak.get(item.node_name)
                if current is None or (item.mastery_degree, -item.answered) < (
                    current.mastery_degree, -current.answered
                ):
                    weak[item.node_name] = item
            for node in section.evidence.strong_nodes:
                item = _mastery_item(node, section)
                current = strong.get(item.node_name)
                if current is None or (item.mastery_degree, item.answered) > (
                    current.mastery_degree, current.answered
                ):
                    strong[item.node_name] = item
    weak_items = sorted(weak.values(), key=lambda item: (item.mastery_degree, -item.answered))[:8]
    strong_items = sorted(strong.values(), key=lambda item: (-item.mastery_degree, -item.answered))[:5]
    return weak_items, strong_items


def weakness_items(profile: WeaknessProfile) -> list[LearnerWeakness]:
    """只保留 active/pending；resolved 的完整列表仍看弱点画像接口。"""
    result: list[LearnerWeakness] = []
    for item in profile.weaknesses:
        if item.status == "resolved":
            continue
        result.append(LearnerWeakness(
            weakness_id=item.weakness_id,
            scope=item.scope,
            status=item.status,
            severity=item.severity,
            confidence=item.confidence,
            claim=item.claim,
            basis=item.basis,
            section_uid=item.section_uid,
            section_name=item.section_name,
            method=item.method,
            method_label=item.method_label,
            node_name=item.node_name,
            evidence_refs=list(item.evidence_refs)[:16],
            first_seen=item.first_seen,
            last_seen=item.last_seen,
            next_probe=item.next_probe,
            resolved_by=item.resolved_by,
        ))
        if len(result) >= 8:
            break
    return result


def stuck_items(status: CourseStatus) -> list[LearnerStuckPoint]:
    result: list[LearnerStuckPoint] = []
    seen: set[str] = set()
    for chapter in status.chapters:
        for section in chapter.sections:
            for item in section.evidence.stuck_items:
                if item.id in seen:
                    continue
                seen.add(item.id)
                result.append(LearnerStuckPoint(
                    id=item.id,
                    node_name=None,
                    description=item.title[:300],
                    section_uid=section.section_uid,
                    section_name=section.section_name,
                    source=item.detail[:32],
                ))
                if len(result) >= 8:
                    return result
    return result


def course_node_names(status: CourseStatus) -> set[str]:
    names: set[str] = set()
    for chapter in status.chapters:
        for section in chapter.sections:
            for node in section.evidence.nodes:
                if node.node_name:
                    names.add(str(node.node_name))
            for node in section.evidence.weak_nodes:
                if node.node_name:
                    names.add(str(node.node_name))
            for node in section.evidence.strong_nodes:
                if node.node_name:
                    names.add(str(node.node_name))
    return names


def review_items(payload: dict, allowed_nodes: set[str]) -> list[LearnerReviewItem]:
    result: list[LearnerReviewItem] = []
    for item in payload.get("items") or []:
        node_name = item.get("kg_node_name")
        if not node_name or str(node_name) not in allowed_nodes:
            continue
        result.append(LearnerReviewItem(
            id=int(item["id"]),
            target_type=item["target_type"],
            node_name=str(node_name)[:160],
            question_stem=(str(item.get("question_stem"))[:300]
                           if item.get("question_stem") else None),
            due_date=item["due_date"],
            overdue_days=max(0, int(item.get("overdue_days") or 0)),
            reps=max(0, int(item.get("reps") or 0)),
            interval_days=max(0, int(item.get("interval_days") or 0)),
            ease_factor=float(item.get("ease_factor") or 2.5),
            course_scoped=True,
        ))
        if len(result) >= 5:
            break
    return result


def hint_dependence(total: int, assisted: int, window_days: int) -> LearnerHintDependence:
    total = max(0, int(total))
    assisted = max(0, min(int(assisted), total))
    return LearnerHintDependence(
        window_days=window_days,
        total_attempts=total,
        assisted_attempts=assisted,
        assisted_rate=(round(assisted / total, 4) if total else None),
    )


def preferences(row: UserPreference | None, enabled: bool) -> LearnerPreferences:
    return LearnerPreferences(
        explanation_style=(row.explanation_style if row is not None else "neutral"),
        strictness=(row.strictness if row is not None else "direct"),
        personalization=enabled,
        goal=(row.goal if row is not None else None),
        exam_date=(row.exam_date if row is not None else None),
        answer_policy=(getattr(row, "answer_policy", "full") if row is not None else "full"),
        examples_first=bool(getattr(row, "examples_first", False)) if row is not None else False,
        pace=(getattr(row, "pace", "normal") if row is not None else "normal"),
    )


def compact_learner_state(snapshot: LearnerStateSnapshot, *, limit: int = 3) -> dict:
    """给协调者的最小学生卡；只带当前任务最相关的字段，控制上下文。"""
    return {
        "personalization_enabled": snapshot.personalization_enabled,
        "weak_nodes": [
            {
                "node_name": item.node_name,
                "section_name": item.section_name,
                "mastery_degree": item.mastery_degree,
                "mastery_band": item.mastery_band,
                "uncertainty": item.uncertainty,
            }
            for item in snapshot.weak_nodes[:limit]
        ],
        "weaknesses": [
            {
                "claim": item.claim,
                "section_name": item.section_name,
                "method": item.method,
                "severity": item.severity,
                "next_probe": item.next_probe,
            }
            for item in snapshot.weaknesses[:limit]
        ],
        "misconceptions": [
            {
                "description": item.description,
                "node_name": item.node_name,
                "suggestion": item.suggestion,
            }
            for item in snapshot.misconceptions[:2]
        ],
        "review_due_total": snapshot.review_due_total,
        "hint_assisted_rate": snapshot.hint_dependence.assisted_rate,
        "next": {
            "section_uid": snapshot.next_section_uid,
            "section_name": snapshot.next_section_name,
            "action": snapshot.next_action,
            "reason": snapshot.next_reason,
            "minutes": snapshot.next_minutes,
        },
        "preferences": {
            "explanation_style": snapshot.preferences.explanation_style,
            "strictness": snapshot.preferences.strictness,
            "answer_policy": snapshot.preferences.answer_policy,
            "examples_first": snapshot.preferences.examples_first,
            "pace": snapshot.preferences.pace,
        },
        "last_reflection": (
            {
                "phase": snapshot.reflections[0].phase,
                "score": snapshot.reflections[0].feedback.score,
                "suggestion": snapshot.reflections[0].feedback.suggestion,
                "next_prompt": snapshot.reflections[0].feedback.next_prompt,
            }
            if snapshot.reflections else None
        ),
        "note": "只读学生卡；薄弱不等于已掌握，不能替代独立验证。",
    }


class LearningLearnerStateService:
    """组合现有账本，输出只读学生卡；不提交事务。"""

    async def build(self, db, student: int, course_id: int, *, window_days: int = 30) -> LearnerStateSnapshot:
        state = await db.get(LearnerCourseState, (student, course_id))
        pref = await db.get(UserPreference, student)
        enabled = bool(state.personalization) if state is not None else (
            bool(pref.personalization) if pref is not None else True
        )
        status = await LearningCourseStatusService().status(
            db, student, CourseStatusRequest(course_id=course_id, window_days=window_days),
        )
        if status.status != "resolved":
            return LearnerStateSnapshot(
                status="rejected", message=status.message,
                course_id=status.course_id, course_name=status.course_name,
                captured_at=status.captured_at, evidence_version=status.evidence_version,
                window_days=window_days, personalization_enabled=enabled,
                preferences=preferences(pref, enabled),
                note="课程学情暂不可用；不读取个人记录，不生成学生卡。",
            )
        if not enabled:
            return LearnerStateSnapshot(
                course_id=status.course_id, course_name=status.course_name,
                captured_at=status.captured_at, evidence_version=status.evidence_version,
                window_days=window_days, personalization_enabled=False,
                preferences=preferences(pref, False),
                note="个性化已关闭，只返回空白学生卡；未把个人记录带入教学决策。",
            )

        profile = LearningWeaknessProfileService.from_status(status, personalization_enabled=True)
        weak_nodes, strong_nodes = mastery_items(status)
        next_section = status.next_step
        next_recommendation = next_section.recommendation if next_section is not None else None
        misconceptions = await self._misconceptions(db, student, course_id)
        allowed_nodes = course_node_names(status)
        due_payload = await ReviewService().due_items(student, db, limit=50)
        hint = await self._hint_dependence(db, student, course_id, window_days)
        engagement = await self._engagement(db, student, course_id, status)
        try:
            strategy_history = await LearningStrategyAttemptService().list(
                db, student, course_id, limit=12,
            )
            strategy_available = True
        except Exception:
            # 迁移 054 尚未执行时保持学生卡可用；不把缺表错误带进教学回合。
            strategy_history, strategy_available = [], False
        try:
            reflections = await LearningReflectionService().recent(
                db, student, course_id, limit=3,
            )
            reflection_available = True
        except Exception:
            # 迁移 055 尚未执行时保持学生卡可用。
            reflections, reflection_available = [], False
        return LearnerStateSnapshot(
            course_id=status.course_id,
            course_name=status.course_name,
            captured_at=status.captured_at,
            evidence_version=status.evidence_version,
            window_days=window_days,
            personalization_enabled=True,
            weak_nodes=weak_nodes,
            strong_nodes=strong_nodes,
            weaknesses=weakness_items(profile),
            misconceptions=misconceptions,
            stuck_points=stuck_items(status),
            review_due_total=status.learner.review_due,
            review_due_items=review_items(due_payload, allowed_nodes),
            next_section_uid=(next_section.section_uid if next_section is not None else None),
            next_section_name=(next_section.section_name if next_section is not None else None),
            next_chapter_uid=(next_section.chapter_uid if next_section is not None else None),
            next_action=(next_recommendation.action if next_recommendation is not None else None),
            next_reason=(next_recommendation.reason_text if next_recommendation is not None else ""),
            next_minutes=(next_recommendation.estimated_minutes if next_recommendation is not None else None),
            next_run_id=(next_section.progress.run_id if next_section is not None else None),
            hint_dependence=hint,
            engagement=engagement,
            preferences=preferences(pref, True),
            strategy_history=strategy_history,
            strategy_history_available=strategy_available,
            reflections=reflections,
            reflection_available=reflection_available,
            note="只读学生卡：掌握度是账本投影，误区/卡点是观察，模型不能写掌握度。",
        )

    async def _misconceptions(self, db, student: int, course_id: int) -> list[LearnerMisconception]:
        rows = (await db.execute(select(MistakePattern).where(
            MistakePattern.stu_id == student,
            MistakePattern.course_id == course_id,
            MistakePattern.status == "active",
        ).order_by(MistakePattern.id.desc()).limit(8))).scalars().all()
        return [
            LearnerMisconception(
                id=f"mistake:{row.id}",
                description=str(row.description or "")[:300] or "活跃错题共性",
                suggestion=str(row.suggestion or "")[:300],
                node_name=(str(row.kg_node_name)[:160] if row.kg_node_name else None),
                question_type=(str(row.question_type)[:32] if row.question_type else None),
                evidence=str(row.evidence or "")[:500],
                status="active" if row.status == "active" else "resolved",
                first_seen=getattr(row, "first_seen", None),
                last_seen=getattr(row, "last_seen", None),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]

    async def _hint_dependence(self, db, student: int, course_id: int,
                               window_days: int) -> LearnerHintDependence:
        since = now() - timedelta(days=window_days)
        rows = (await db.execute(select(
            LearningAttempt.assisted, func.count(),
        ).join(
            LearningRun, LearningAttempt.run_id == LearningRun.id,
        ).where(
            LearningRun.stu_id == student,
            LearningRun.course_id == course_id,
            LearningAttempt.submitted_at.is_not(None),
            LearningAttempt.submitted_at >= since,
        ).group_by(LearningAttempt.assisted))).all()
        total = sum(int(count or 0) for _, count in rows)
        assisted = sum(int(count or 0) for value, count in rows if value)
        return hint_dependence(total, assisted, window_days)

    async def _engagement(self, db, student: int, course_id: int,
                          status: CourseStatus) -> LearnerEngagement:
        active = await db.scalar(select(func.count()).select_from(LearningRun).where(
            LearningRun.stu_id == student,
            LearningRun.course_id == course_id,
            LearningRun.status == "active",
        ))
        paused = await db.scalar(select(func.count()).select_from(LearningRun).where(
            LearningRun.stu_id == student,
            LearningRun.course_id == course_id,
            LearningRun.status == "paused",
        ))
        since = now() - timedelta(days=7)
        completed = await db.scalar(select(func.count()).select_from(LearningRun).where(
            LearningRun.stu_id == student,
            LearningRun.course_id == course_id,
            LearningRun.status == "completed",
            LearningRun.updated_at >= since,
        ))
        return LearnerEngagement(
            recent_answered=status.learner.recent_answered,
            recent_accuracy=status.learner.recent_accuracy,
            active_runs=int(active or 0),
            paused_runs=int(paused or 0),
            completed_runs_7d=int(completed or 0),
        )

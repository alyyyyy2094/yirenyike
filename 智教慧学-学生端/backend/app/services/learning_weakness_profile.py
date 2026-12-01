"""只读弱点画像：从现有课程学情投影弱点，不写第二套掌握度。"""
from __future__ import annotations

from sqlalchemy import select

from app.models.consolidation import UserPreference
from app.schemas.learning_agent_contracts import WeaknessEvidenceSummary
from app.schemas.learning_course_status import CourseStatus, CourseStatusRequest, SectionEvidence, SectionStatus
from app.schemas.learning_weakness import (
    StrengthItem,
    TeachingNote,
    UnknownArea,
    WeaknessItem,
    WeaknessProfile,
    WeaknessSummary,
)
from app.services.learning_course_status_service import LearningCourseStatusService

_NOTE_LIMIT = 40


def _evidence(evidence: SectionEvidence) -> WeaknessEvidenceSummary:
    return WeaknessEvidenceSummary(
        answered=evidence.answered,
        wrong_total=evidence.wrong_total,
        recent_answered=evidence.recent_answered,
        recent_accuracy=evidence.recent_accuracy,
        open_stuck=evidence.open_stuck,
        active_mistakes=evidence.active_mistakes,
        review_due=evidence.review_due,
        mastery_degree=evidence.mastery_degree,
        mastery_band=evidence.mastery_band,
        evidence_strength=evidence.evidence_strength,
    )


def _verified(section: SectionStatus) -> bool:
    return bool(section.flags.verified or section.progress.verification_status == "verified")


def _has_errors(evidence: SectionEvidence) -> bool:
    return evidence.wrong_total > 0 or evidence.open_stuck > 0 or evidence.active_mistakes > 0


def _has_records(section: SectionStatus) -> bool:
    evidence = section.evidence
    return bool(
        evidence.answered
        or evidence.recent_answered
        or evidence.wrong_total
        or evidence.open_stuck
        or evidence.active_mistakes
        or evidence.run_ids
        or section.progress.status == "in_progress"
        or section.progress.verification_status in {"learned", "verified"}
    )


def _severity(evidence: SectionEvidence, status: str) -> str:
    if status == "resolved":
        return "medium" if evidence.wrong_total >= 3 or evidence.open_stuck >= 2 else "low"
    if status == "pending":
        return "low"
    if (evidence.wrong_total >= 3 or evidence.open_stuck >= 2 or evidence.active_mistakes >= 2
            or (evidence.recent_answered >= 3 and evidence.recent_accuracy is not None
                and evidence.recent_accuracy < 0.5)):
        return "high"
    if evidence.wrong_total or evidence.open_stuck or evidence.active_mistakes:
        return "medium"
    return "low"


def _confidence(evidence: SectionEvidence) -> str:
    if evidence.evidence_strength == "strong":
        return "high"
    if evidence.evidence_strength == "medium" or evidence.wrong_total >= 2:
        return "medium"
    return "low"


def _basis(evidence: SectionEvidence) -> str:
    parts = []
    if evidence.wrong_total:
        parts.append(f"错题 {evidence.wrong_total}")
    if evidence.open_stuck:
        parts.append(f"卡点 {evidence.open_stuck}")
    if evidence.active_mistakes:
        parts.append(f"错题共性 {evidence.active_mistakes}")
    if evidence.review_due:
        parts.append(f"到期复习 {evidence.review_due}")
    if evidence.recent_answered:
        accuracy = (
            f"{evidence.recent_accuracy:.0%}"
            if evidence.recent_accuracy is not None else "暂无"
        )
        parts.append(f"近期作答 {evidence.recent_answered}，正确率 {accuracy}")
    if evidence.mastery_band != "untracked":
        parts.append(f"掌握度 {evidence.mastery_degree}/5（{evidence.mastery_label}）")
    return "；".join(parts) or "有学习记录，但尚无独立验证结论"


def _next_probe(status: str, scope: str) -> str:
    if status == "resolved":
        return "隔日复验一次，确认保持"
    if status == "pending":
        return "完成一次独立验证"
    if scope == "node":
        return "针对该知识点做一道变式并核对"
    if scope == "method":
        return "按检查点提示重做该步骤，再换同形式新题"
    return "先做一次不计分补练，再做同形式未见题"


def _section_item(section: SectionStatus, status: str) -> WeaknessItem:
    evidence = section.evidence
    claim = {
        "active": f"本节有 {evidence.wrong_total} 条错题、{evidence.open_stuck} 个卡点或 "
                  f"{evidence.active_mistakes} 条错题共性，尚未独立验证",
        "pending": "本节有学习记录，但尚未完成独立验证",
        "resolved": "本节曾出现错题或卡点，现已独立验证通过",
    }[status]
    return WeaknessItem(
        weakness_id=f"weakness:section:{section.section_uid}",
        scope="section",
        status=status,
        severity=_severity(evidence, status),
        confidence=_confidence(evidence),
        claim=claim,
        basis=_basis(evidence),
        section_uid=section.section_uid,
        section_name=section.section_name,
        evidence_refs=list(evidence.refs)[:16],
        evidence=_evidence(evidence),
        first_seen=evidence.first_evidence_at,
        last_seen=evidence.last_evidence_at,
        next_probe=_next_probe(status, "section"),
        resolved_by="independent_verification" if status == "resolved" else None,
    )


def _strength(section: SectionStatus, scope: str, *, method: str | None = None,
              method_label: str | None = None, node_name: str | None = None,
              strength_id: str | None = None) -> StrengthItem:
    label = node_name or method_label or section.section_name
    return StrengthItem(
        strength_id=strength_id or f"strength:{scope}:{section.section_uid}",
        scope=scope,
        claim=f"{label}已独立验证通过",
        section_uid=section.section_uid,
        section_name=section.section_name,
        method=method,
        method_label=method_label,
        node_name=node_name,
        evidence_refs=list(section.evidence.refs)[:16],
        evidence=_evidence(section.evidence),
    )


def _checkpoint_item(section: SectionStatus, *, status: str) -> WeaknessItem | None:
    feedback = section.evidence.checkpoint_feedback
    if feedback is None:
        return None
    return WeaknessItem(
        weakness_id=f"weakness:method:{section.section_uid}:{feedback.method}",
        scope="method",
        status=status,
        severity="medium" if status == "active" else "low",
        confidence="medium",
        claim=f"「{feedback.label}」最近检查点：{feedback.hint[:180]}",
        basis="最近一次检查点反馈，尚未确认已掌握",
        section_uid=section.section_uid,
        section_name=section.section_name,
        method=feedback.method,
        method_label=feedback.label,
        evidence_refs=[f"attempt:{feedback.attempt_id}", *list(section.evidence.refs)[:15]],
        evidence=_evidence(section.evidence),
        first_seen=section.evidence.first_evidence_at,
        last_seen=section.evidence.last_evidence_at,
        next_probe=_next_probe(status, "method"),
        resolved_by="independent_verification" if status == "resolved" else None,
    )


class LearningWeaknessProfileService:
    """从课程学情投影弱点；只读，不提交事务，不写掌握度。"""

    async def build(self, db, student: int, course_id: int) -> WeaknessProfile:
        status = await LearningCourseStatusService().status(
            db, student, CourseStatusRequest(course_id=course_id)
        )
        personalization = await db.scalar(
            select(UserPreference.personalization).where(UserPreference.stu_id == student)
        )
        return self.from_status(
            status,
            personalization_enabled=bool(personalization) if personalization is not None else True,
        )

    @classmethod
    def from_status(cls, status: CourseStatus, *, personalization_enabled: bool = True) -> WeaknessProfile:
        if status.status != "resolved":
            return WeaknessProfile(
                status="rejected",
                message=status.message,
                course_id=status.course_id,
                captured_at=status.captured_at,
                evidence_version=status.evidence_version,
                window_days=status.window_days,
                personalization_enabled=personalization_enabled,
            )
        if not personalization_enabled:
            return WeaknessProfile(
                course_id=status.course_id,
                captured_at=status.captured_at,
                evidence_version=status.evidence_version,
                window_days=status.window_days,
                personalization_enabled=False,
                note="个性化已关闭，只返回空白画像；未读取本人学习记录。",
            )

        weaknesses: list[WeaknessItem] = []
        strengths: list[StrengthItem] = []
        unknowns: list[UnknownArea] = []
        notes: list[TeachingNote] = []

        for chapter in status.chapters:
            for section in chapter.sections:
                evidence = section.evidence
                verified = _verified(section)
                has_errors = _has_errors(evidence)
                if verified:
                    if has_errors:
                        weaknesses.append(_section_item(section, "resolved"))
                    else:
                        strengths.append(_strength(section, "section"))
                    checkpoint_status = "resolved"
                elif has_errors:
                    weaknesses.append(_section_item(section, "active"))
                    checkpoint_status = "active"
                elif _has_records(section) or section.flags.pending_verification:
                    weaknesses.append(_section_item(section, "pending"))
                    checkpoint_status = "pending"
                else:
                    unknowns.append(UnknownArea(
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                    ))
                    checkpoint_status = "pending"

                checkpoint = _checkpoint_item(section, status=checkpoint_status)
                if checkpoint is not None:
                    weaknesses.append(checkpoint)
                    notes.append(TeachingNote(
                        note_id=f"note:checkpoint:{section.section_uid}:{checkpoint.method}",
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                        method=checkpoint.method,
                        note=f"最近检查点提示：{section.evidence.checkpoint_feedback.hint[:240]}",
                        source="checkpoint_feedback",
                        evidence_ref=f"attempt:{section.evidence.checkpoint_feedback.attempt_id}",
                    ))

                for node in evidence.weak_nodes[:3]:
                    weaknesses.append(WeaknessItem(
                        weakness_id=f"weakness:node:{section.section_uid}:{node.node_name}",
                        scope="node",
                        status="active",
                        severity="high" if node.mastery_band == "weak" else "medium",
                        confidence=(
                            "high" if node.answered >= 5 else
                            "medium" if node.answered >= 3 else "low"
                        ),
                        claim=f"知识点「{node.node_name}」掌握度 {node.mastery_degree}/5（{node.mastery_label}）",
                        basis=f"作答 {node.answered} 次，正确 {node.correct} 次",
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                        node_name=node.node_name,
                        evidence_refs=list(evidence.refs)[:16],
                        evidence=_evidence(evidence),
                        first_seen=evidence.first_evidence_at,
                        last_seen=evidence.last_evidence_at,
                        next_probe=_next_probe("active", "node"),
                    ))
                for node in evidence.strong_nodes[:3]:
                    strengths.append(_strength(
                        section, "node", node_name=node.node_name,
                        strength_id=f"strength:node:{section.section_uid}:{node.node_name}",
                    ))

                for method in section.methods:
                    if method.progress.verification_status == "verified" and len(section.methods) > 1:
                        strengths.append(_strength(
                            section, "method", method=method.method, method_label=method.label,
                            strength_id=f"strength:method:{section.section_uid}:{method.method}",
                        ))
                    if not method.can_verify:
                        unknowns.append(UnknownArea(
                            section_uid=section.section_uid,
                            section_name=section.section_name,
                            method=method.method,
                            method_label=method.label,
                            reason="仅阅读方法，暂不能独立验证",
                        ))

                for item in evidence.mistake_items[:2]:
                    notes.append(TeachingNote(
                        note_id=f"note:mistake:{section.section_uid}:{item.id}",
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                        note=f"{item.title}：{item.detail}"[:300],
                        source="mistake_pattern",
                        evidence_ref=item.id,
                    ))
                for item in evidence.stuck_items[:2]:
                    notes.append(TeachingNote(
                        note_id=f"note:stuck:{section.section_uid}:{item.id}",
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                        note=f"{item.title}：{item.detail}"[:300],
                        source="stuck_point",
                        evidence_ref=item.id,
                    ))
                if evidence.review_due:
                    notes.append(TeachingNote(
                        note_id=f"note:review:{section.section_uid}",
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                        note=f"有 {evidence.review_due} 个到期复习项",
                        source="review_due",
                        evidence_ref=f"review:{section.section_uid}",
                    ))

        order = {"active": 0, "pending": 1, "resolved": 2, "insufficient": 3}
        severity_order = {"high": 0, "medium": 1, "low": 2}
        weaknesses.sort(key=lambda item: (
            order[item.status], severity_order[item.severity],
            item.section_name, item.weakness_id,
        ))
        weaknesses = weaknesses[:120]
        strengths = strengths[:120]
        unknowns = unknowns[:120]
        notes = notes[:_NOTE_LIMIT]
        summary = WeaknessSummary(
            active=sum(1 for item in weaknesses if item.status == "active"),
            pending=sum(1 for item in weaknesses if item.status == "pending"),
            resolved=sum(1 for item in weaknesses if item.status == "resolved"),
            strengths=len(strengths),
            unknowns=len(unknowns),
            high_severity=sum(1 for item in weaknesses if item.severity == "high"),
        )
        return WeaknessProfile(
            course_id=status.course_id,
            captured_at=status.captured_at,
            evidence_version=status.evidence_version,
            window_days=status.window_days,
            personalization_enabled=True,
            summary=summary,
            weaknesses=weaknesses,
            strengths=strengths,
            unknowns=unknowns,
            teaching_notes=notes,
        )

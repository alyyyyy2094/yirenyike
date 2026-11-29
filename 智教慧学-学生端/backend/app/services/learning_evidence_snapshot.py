# -*- coding: utf-8 -*-
"""P7/A701 学情证据快照服务。

只读复用 `LearningCourseStatusService` 的原账本聚合：
- facts：已落库的 verified/learned/attempt/review 记录；
- hypotheses：错题、卡点、错题共性、到期复习等观察，不冒充掌握度；
- unknowns：没有本人记录的节/方法。
不创建第二套掌握度，不写学习账本。
"""
from __future__ import annotations

from sqlalchemy import select

from app.models.consolidation import UserPreference
from app.schemas.learning_course_status import CourseStatus, CourseStatusRequest
from app.schemas.learning_evidence import (
    DiagnosticEvidence,
    EvidenceCounts,
    EvidenceFact,
    EvidenceHypothesis,
    EvidenceSnapshot,
    EvidenceUnknown,
)
from app.services.learning_course_status_service import LearningCourseStatusService
from app.services.learning_skill_diagnostics import attach_sections, observations, summarize


class LearningEvidenceSnapshotService:
    async def build(self, db, student: int, course_id: int) -> EvidenceSnapshot:
        status = await LearningCourseStatusService().status(
            db, student, CourseStatusRequest(course_id=course_id)
        )
        personalization = await db.scalar(
            select(UserPreference.personalization).where(UserPreference.stu_id == student)
        )
        snapshot = self.from_status(status, bool(personalization) if personalization is not None else True)
        if snapshot.personalization_enabled:
            checks = summarize(await observations(db, student, course_id))
            sections = (section for chapter in status.chapters for section in chapter.sections)
            snapshot.diagnostics = [DiagnosticEvidence.model_validate(check) for check in attach_sections(checks, sections)]
        return snapshot

    @classmethod
    def from_status(cls, status: CourseStatus, personalization_enabled: bool = True) -> EvidenceSnapshot:
        """纯映射：便于离线测试；输入仍是现有课程学情，不重新计算掌握度。"""
        facts: list[EvidenceFact] = []
        hypotheses: list[EvidenceHypothesis] = []
        unknowns: list[EvidenceUnknown] = []

        for chapter in status.chapters:
            for section in chapter.sections:
                ref = f"section:{section.section_uid}"
                progress = section.progress
                if progress.verification_status == "verified":
                    facts.append(EvidenceFact(
                        kind="verified_section", ref=ref, label=section.section_name,
                        detail=section.conclusion, count=progress.independent_passed,
                    ))
                elif progress.verification_status == "learned":
                    facts.append(EvidenceFact(
                        kind="learned_section", ref=ref, label=section.section_name,
                        detail=section.conclusion,
                    ))
                if progress.run_status == "completed":
                    facts.append(EvidenceFact(
                        kind="completed_run", ref=f"run:{progress.run_id}",
                        label=section.section_name, detail=section.conclusion,
                    ))
                elif progress.run_status in {"active", "in_progress"}:
                    facts.append(EvidenceFact(
                        kind="in_progress_run", ref=f"run:{progress.run_id}",
                        label=section.section_name, detail="任务进行中",
                    ))
                if section.evidence.answered:
                    facts.append(EvidenceFact(
                        kind="attempt_record", ref=f"{ref}:attempts",
                        label=section.section_name,
                        detail=f"作答 {section.evidence.answered} 次，正确 {section.evidence.correct} 次",
                        count=section.evidence.answered,
                    ))
                if section.evidence.review_due:
                    facts.append(EvidenceFact(
                        kind="review_due", ref=f"{ref}:review",
                        label=section.section_name,
                        detail=f"到期复习 {section.evidence.review_due} 项",
                        count=section.evidence.review_due,
                    ))
                for method in section.methods:
                    method_ref = f"{ref}:method:{method.method}"
                    if method.progress.verification_status == "verified":
                        facts.append(EvidenceFact(
                            kind="verified_method", ref=method_ref,
                            label=f"{section.section_name} · {method.label}",
                            method=method.method, count=method.progress.independent_passed,
                        ))
                    elif method.progress.verification_status == "learned":
                        facts.append(EvidenceFact(
                            kind="learned_method", ref=method_ref,
                            label=f"{section.section_name} · {method.label}",
                            method=method.method,
                        ))
                if section.status in {"observed_difficulty", "pending_verification"}:
                    basis = []
                    if section.flags.observed_difficulty:
                        basis.append("错题/卡点/错题共性/到期复习")
                    if section.flags.pending_verification:
                        basis.append("有学习记录但未独立验证")
                    if section.flags.in_progress:
                        basis.append("任务进行中")
                    evidence_refs = list(section.evidence.refs)[:12]
                    confidence = "high" if section.evidence.wrong_total >= 3 or section.evidence.open_stuck >= 2 else (
                        "medium" if basis else "low"
                    )
                    hypotheses.append(EvidenceHypothesis(
                        id=f"obs:{section.section_uid}",
                        claim=section.conclusion or "；".join(basis) or "观察到学习困难",
                        basis="；".join(basis) or "原学情分类",
                        status="observed" if basis else "insufficient",
                        confidence=confidence,
                        evidence_refs=evidence_refs,
                        scope=section.section_name,
                    ))
                if section.status == "unevaluated":
                    unknowns.append(EvidenceUnknown(
                        section_uid=section.section_uid,
                        section_name=section.section_name,
                    ))

        counts = EvidenceCounts(
            verified_sections=sum(1 for fact in facts if fact.kind == "verified_section"),
            verified_methods=sum(1 for fact in facts if fact.kind == "verified_method"),
            learned_methods=sum(1 for fact in facts if fact.kind == "learned_method"),
            observed_difficulty=sum(1 for item in hypotheses if item.status == "observed"),
            pending_verification=sum(1 for item in hypotheses if item.status == "insufficient"),
            unknown_sections=len(unknowns),
        )
        return EvidenceSnapshot(
            course_id=status.course_id,
            captured_at=status.captured_at,
            evidence_version=status.evidence_version,
            personalization_enabled=personalization_enabled,
            facts=facts,
            hypotheses=hypotheses,
            unknowns=unknowns,
            counts=counts,
        )

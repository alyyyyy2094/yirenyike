"""P7/A701 学情证据快照：事实、观察假设和未知分区。"""
import unittest
from datetime import datetime

from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus,
    CourseStatus,
    EvidenceFlags,
    MethodProgress,
    SectionEvidence,
    SectionStatus,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService


def _readiness() -> TargetReadiness:
    return TargetReadiness(can_study=True, can_practice=True, can_verify=True,
                          textbook_chunks=1, bank_questions=1, practice_questions=1)


def _section(uid: str, name: str, status: str, *, verified: bool = False, method: str = "",
             wrong_total: int = 0, refs: list[str] | None = None) -> SectionStatus:
    return SectionStatus(
        section_uid=uid,
        section_name=name,
        chapter_uid="ch-1",
        chapter_name="第一章",
        readiness=_readiness(),
        status=status,
        flags=EvidenceFlags(
            verified=verified,
            observed_difficulty=wrong_total > 0,
            pending_verification=status == "pending_verification",
            missing_records=status == "unevaluated",
        ),
        evidence=SectionEvidence(
            answered=wrong_total,
            wrong_total=wrong_total,
            refs=refs or [f"attempt:{uid}"],
        ),
        progress=ChapterSectionProgress(
            verification_status="verified" if verified else "not_started",
            independent_passed=2 if verified else 0,
        ),
        methods=[MethodProgress(
            method=method, label="示例方法", capability_id=f"section.{uid}:{method}",
            progress=ChapterSectionProgress(verification_status="verified" if verified else "not_started",
                                            independent_passed=2 if verified else 0),
        )] if method else [],
        conclusion="已独立验证" if verified else ("观察到多次错题" if wrong_total else ""),
    )


def _status() -> CourseStatus:
    return CourseStatus(
        status="resolved",
        message="ok",
        course_id=1,
        course_name="数据结构",
        captured_at=datetime(2026, 11, 22, 12, 0),
        evidence_version="ev-1",
        chapters=[ChapterStatus(
            chapter_uid="ch-1",
            chapter_name="第一章",
            progress=ChapterProgress(total=3, verified=1, not_started=1),
            sections=[
                _section("s1", "1.1 已验证节", "verified", verified=True, method="heap_sort"),
                _section("s2", "1.2 薄弱节", "observed_difficulty", wrong_total=3,
                         refs=["attempt:a", "stuck:b", "mistake:c"]),
                _section("s3", "1.3 未评估节", "unevaluated", refs=[]),
            ],
        )],
    )


class EvidenceSnapshotTests(unittest.TestCase):
    def test_facts_hypotheses_and_unknowns_are_separated(self):
        snapshot = LearningEvidenceSnapshotService.from_status(_status(), personalization_enabled=False)
        self.assertFalse(snapshot.personalization_enabled)
        kinds = [fact.kind for fact in snapshot.facts]
        self.assertIn("verified_section", kinds)
        self.assertIn("verified_method", kinds)
        self.assertEqual(snapshot.counts.verified_sections, 1)
        self.assertEqual(snapshot.counts.verified_methods, 1)
        self.assertEqual(len(snapshot.hypotheses), 1)
        hypothesis = snapshot.hypotheses[0]
        self.assertEqual(hypothesis.status, "observed")
        self.assertEqual(hypothesis.confidence, "high")
        self.assertEqual(hypothesis.evidence_refs, ["attempt:a", "stuck:b", "mistake:c"])
        self.assertEqual([item.section_uid for item in snapshot.unknowns], ["s3"])
        self.assertEqual(snapshot.counts.unknown_sections, 1)

    def test_hypothesis_is_not_a_mastery_fact(self):
        snapshot = LearningEvidenceSnapshotService.from_status(_status())
        self.assertFalse(any(fact.kind == "verified_section" and "1.2" in fact.label
                             for fact in snapshot.facts))
        self.assertIn("观察", snapshot.note)

    def test_empty_course_has_no_fake_evidence(self):
        status = CourseStatus(
            status="resolved", message="ok", course_id=1, course_name="数据结构",
            captured_at=datetime(2026, 11, 22, 12, 0), evidence_version="ev-0",
        )
        snapshot = LearningEvidenceSnapshotService.from_status(status)
        self.assertEqual(snapshot.facts, [])
        self.assertEqual(snapshot.hypotheses, [])
        self.assertEqual(snapshot.unknowns, [])
        self.assertTrue(snapshot.personalization_enabled)

    def test_tool_output_accepts_json_snapshot(self):
        from app.services.teaching_runtime.catalog import LearningEvidenceOutput
        snapshot = LearningEvidenceSnapshotService.from_status(_status())
        output = LearningEvidenceOutput.model_validate({
            "course_id": 1, "status": "resolved", "section_uid": "s1", "section_name": "1.1",
            "learner_evidence": snapshot.model_dump(mode="json"),
        })
        self.assertEqual(output.learner_evidence.counts.verified_methods, 1)


if __name__ == "__main__":
    unittest.main()

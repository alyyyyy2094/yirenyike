"""P7/A702 路线修订建议：只提议，不建任务。"""
import unittest
from datetime import datetime

from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus,
    CourseStatus,
    EvidenceFlags,
    SectionEvidence,
    SectionStatus,
    StudyPlanRead,
    StudyPlanStep,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_plan_revision_service import LearningPlanRevisionService


def _readiness() -> TargetReadiness:
    return TargetReadiness(can_study=True, can_practice=True, can_verify=True,
                          textbook_chunks=1, bank_questions=1, practice_questions=1)


def _section(uid: str, name: str, status: str, *, verified: bool = False) -> SectionStatus:
    return SectionStatus(
        section_uid=uid, section_name=name, chapter_uid="ch-1", chapter_name="第一章",
        readiness=_readiness(), status=status,
        flags=EvidenceFlags(verified=verified, observed_difficulty=status == "observed_difficulty"),
        evidence=SectionEvidence(refs=[f"attempt:{uid}"]),
        progress=ChapterSectionProgress(verification_status="verified" if verified else "not_started",
                                        independent_passed=2 if verified else 0),
    )


def _step(uid: str, name: str, position: int, *, completed: bool = False, available: bool = True) -> StudyPlanStep:
    return StudyPlanStep(
        id=position, position=position, chapter_uid="ch-1", chapter_name="第一章",
        section_uid=uid, section_name=name, action="review", stage="weak",
        reason_code="weak", reason_text="练习", estimated_minutes=20,
        status="verified" if completed else "observed_difficulty",
        flags=EvidenceFlags(verified=completed),
        progress=ChapterSectionProgress(verification_status="verified" if completed else "not_started"),
        completed=completed, available=available,
    )


class PlanRevisionTests(unittest.TestCase):
    def test_proposal_separates_remove_keep_add_and_stale(self):
        status = CourseStatus(
            status="resolved", message="ok", course_id=1, course_name="数据结构",
            captured_at=datetime(2026, 11, 22, 12, 0), evidence_version="ev-1",
            chapters=[ChapterStatus(
                chapter_uid="ch-1", chapter_name="第一章", progress=ChapterProgress(total=4),
                sections=[
                    _section("s1", "1.1 已验证", "verified", verified=True),
                    _section("s2", "1.2 薄弱", "observed_difficulty"),
                    _section("s3", "1.3 失效", "unevaluated"),
                    _section("s4", "1.4 新增薄弱", "observed_difficulty"),
                ],
            )],
        )
        plan = StudyPlanRead(
            plan_id=1, status="active", plan_version=1, course_id=1, course_name="数据结构",
            steps=[_step("s1", "1.1 已验证", 1, completed=True),
                   _step("s2", "1.2 薄弱", 2),
                   _step("s3", "1.3 失效", 3, available=False)],
        )
        proposal = LearningPlanRevisionService.from_status_and_plan(status, plan, 1)
        kinds = [(change.kind, change.section_uid) for change in proposal.changes]
        self.assertIn(("remove_verified", "s1"), kinds)
        self.assertIn(("keep_weak", "s2"), kinds)
        self.assertIn(("stale", "s3"), kinds)
        self.assertIn(("add_weak", "s4"), kinds)
        self.assertTrue(proposal.requires_confirmation)
        self.assertEqual(proposal.plan_id, 1)
        self.assertIn("可移除已验证 1 步", proposal.summary)

    def test_empty_plan_has_no_changes(self):
        proposal = LearningPlanRevisionService.from_status_and_plan(
            CourseStatus(status="resolved", message="ok", course_id=1, course_name="数据结构",
                         captured_at=datetime(2026, 11, 22), evidence_version="ev"),
            StudyPlanRead(plan_id=0, status="draft", course_id=1, course_name="数据结构"),
            1,
        )
        self.assertEqual(proposal.status, "resolved")
        self.assertEqual(proposal.changes, [])


if __name__ == "__main__":
    unittest.main()

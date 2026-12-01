"""只读弱点画像：active/pending/resolved 与证据链接。"""
import unittest
from datetime import datetime

from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus,
    CheckpointFeedback,
    CourseStatus,
    EvidenceFlags,
    EvidenceItem,
    MethodProgress,
    NodeMastery,
    SectionEvidence,
    SectionStatus,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_weakness_profile import LearningWeaknessProfileService


def _readiness() -> TargetReadiness:
    return TargetReadiness(can_study=True, can_practice=True, can_verify=True,
                           textbook_chunks=1, bank_questions=1, practice_questions=1)


def _section(uid: str, name: str, status: str, *, verified: bool = False,
             learned: bool = False, wrong_total: int = 0, open_stuck: int = 0,
             active_mistakes: int = 0, review_due: int = 0, answered: int = 0,
             recent_answered: int = 0, recent_accuracy: float | None = None,
             mastery_degree: float = 0, mastery_band: str = "untracked",
             evidence_strength: str = "insufficient",
             weak_nodes: list[NodeMastery] | None = None,
             strong_nodes: list[NodeMastery] | None = None,
             checkpoint: CheckpointFeedback | None = None,
             methods: list[MethodProgress] | None = None,
             first_seen: datetime | None = None,
             last_seen: datetime | None = None) -> SectionStatus:
    flags = EvidenceFlags(
        verified=verified,
        observed_difficulty=bool(wrong_total or open_stuck or active_mistakes),
        pending_verification=status == "pending_verification",
        missing_records=status == "unevaluated",
    )
    verification = "verified" if verified else ("learned" if learned else "not_started")
    progress = ChapterSectionProgress(
        status="completed" if verified or learned else
               ("in_progress" if status == "in_progress" else "not_started"),
        verification_status=verification,
        independent_passed=2 if verified else 0,
    )
    refs = [f"attempt:{uid}"] if answered or wrong_total else []
    if wrong_total:
        refs.append(f"stuck:{uid}")
    evidence = SectionEvidence(
        answered=answered or wrong_total,
        correct=max(0, (answered or wrong_total) - wrong_total),
        wrong_total=wrong_total,
        recent_answered=recent_answered,
        recent_correct=max(0, recent_answered - wrong_total),
        recent_accuracy=recent_accuracy,
        open_stuck=open_stuck,
        active_mistakes=active_mistakes,
        review_due=review_due,
        mastery_degree=mastery_degree,
        mastery_band=mastery_band,
        mastery_label="薄弱" if mastery_band == "weak" else "发展中" if mastery_band == "developing" else "暂无掌握度记录",
        evidence_strength=evidence_strength,
        weak_nodes=weak_nodes or [],
        strong_nodes=strong_nodes or [],
        refs=refs,
        checkpoint_feedback=checkpoint,
        first_evidence_at=first_seen,
        last_evidence_at=last_seen,
    )
    return SectionStatus(
        section_uid=uid, section_name=name, chapter_uid="ch-1", chapter_name="第一章",
        readiness=_readiness(), status=status, flags=flags, evidence=evidence,
        progress=progress, methods=methods or [],
    )


def _status() -> CourseStatus:
    weak_node = NodeMastery(
        node_name="BFS 标记", mastery_degree=1.0, mastery_band="weak",
        mastery_label="薄弱", answered=5, correct=2, accuracy=0.4,
    )
    strong_node = NodeMastery(
        node_name="堆排序", mastery_degree=4.2, mastery_band="proficient",
        mastery_label="熟练", answered=6, correct=6, accuracy=1.0,
    )
    checkpoint = CheckpointFeedback(
        method="bfs_queue", label="队列检查", attempt_id="a-queue",
        hint="先写队首，再检查未发现的邻点", submitted_at=datetime(2026, 11, 25, 10, 0),
    )
    return CourseStatus(
        status="resolved", message="ok", course_id=1, course_name="数据结构",
        captured_at=datetime(2026, 11, 26, 12, 0), evidence_version="ev-weak",
        chapters=[ChapterStatus(
            chapter_uid="ch-1", chapter_name="第一章",
            progress=ChapterProgress(total=5, verified=2, not_started=2),
            sections=[
                _section("s1", "1.1 曾错后验证", "verified", verified=True,
                         wrong_total=3, answered=4, methods=[]),
                _section("s2", "1.2 活跃薄弱", "observed_difficulty",
                         wrong_total=4, open_stuck=2, active_mistakes=1, review_due=1,
                         answered=5, recent_answered=4, recent_accuracy=0.25,
                         mastery_degree=1.2, mastery_band="weak", evidence_strength="medium",
                         weak_nodes=[weak_node], checkpoint=checkpoint,
                         first_seen=datetime(2026, 11, 20, 9, 0),
                         last_seen=datetime(2026, 11, 25, 10, 0),
                         methods=[
                             MethodProgress(
                                 method="bfs_queue", label="BFS 队列", capability_id="section.6.3",
                                 progress=ChapterSectionProgress(verification_status="not_started"),
                             ),
                         ]),
                _section("s3", "1.3 待验证", "pending_verification",
                         answered=2, recent_answered=2, recent_accuracy=1.0,
                         mastery_degree=2.0, mastery_band="developing", evidence_strength="weak"),
                _section("s4", "1.4 未评估", "unevaluated"),
                _section("s5", "1.5 已验证", "verified", verified=True,
                         answered=3, recent_answered=3, recent_accuracy=1.0,
                         mastery_degree=4.2, mastery_band="proficient", evidence_strength="strong",
                         strong_nodes=[strong_node],
                         methods=[
                             MethodProgress(
                                 method="heap_sort", label="堆排序", capability_id="section.8.4",
                                 progress=ChapterSectionProgress(verification_status="verified",
                                                                 independent_passed=2),
                             ),
                             MethodProgress(
                                 method="shell_sort", label="希尔排序", capability_id="section.8.2",
                                 progress=ChapterSectionProgress(verification_status="verified",
                                                                 independent_passed=2),
                             ),
                         ]),
            ],
        )],
    )


class WeaknessProfileTests(unittest.TestCase):
    def setUp(self):
        self.profile = LearningWeaknessProfileService.from_status(_status())

    def test_summary_and_status_lifecycle(self):
        self.assertEqual(self.profile.status, "resolved")
        self.assertGreaterEqual(self.profile.summary.active, 3)
        self.assertGreaterEqual(self.profile.summary.pending, 1)
        self.assertGreaterEqual(self.profile.summary.resolved, 1)
        self.assertGreaterEqual(self.profile.summary.unknowns, 1)
        statuses = {item.weakness_id: item.status for item in self.profile.weaknesses}
        self.assertEqual(statuses["weakness:section:s2"], "active")
        self.assertEqual(statuses["weakness:section:s3"], "pending")
        self.assertEqual(statuses["weakness:section:s1"], "resolved")

    def test_active_and_resolved_keep_evidence(self):
        active = next(item for item in self.profile.weaknesses
                      if item.weakness_id == "weakness:section:s2")
        self.assertEqual(active.severity, "high")
        self.assertIn("attempt:s2", active.evidence_refs)
        self.assertIn("错题 4", active.basis)
        resolved = next(item for item in self.profile.weaknesses
                        if item.weakness_id == "weakness:section:s1")
        self.assertEqual(resolved.resolved_by, "independent_verification")

    def test_weakness_has_cross_session_lifecycle_dates(self):
        active = next(item for item in self.profile.weaknesses
                      if item.weakness_id == "weakness:section:s2")
        self.assertEqual(active.first_seen, datetime(2026, 11, 20, 9, 0))
        self.assertEqual(active.last_seen, datetime(2026, 11, 25, 10, 0))
        node = next(item for item in self.profile.weaknesses
                    if item.weakness_id.startswith("weakness:node:s2:"))
        self.assertEqual(node.first_seen, datetime(2026, 11, 20, 9, 0))
        self.assertEqual(node.last_seen, datetime(2026, 11, 25, 10, 0))

    def test_node_and_checkpoint_are_separate_views(self):
        node = next(item for item in self.profile.weaknesses
                    if item.weakness_id.startswith("weakness:node:s2:"))
        self.assertEqual(node.scope, "node")
        self.assertEqual(node.node_name, "BFS 标记")
        self.assertEqual(node.status, "active")
        checkpoint = next(item for item in self.profile.weaknesses
                           if item.weakness_id == "weakness:method:s2:bfs_queue")
        self.assertEqual(checkpoint.scope, "method")
        self.assertIn("attempt:a-queue", checkpoint.evidence_refs)
        self.assertTrue(any(note.source == "checkpoint_feedback"
                            for note in self.profile.teaching_notes))

    def test_strength_and_unknowns(self):
        strengths = {item.strength_id for item in self.profile.strengths}
        self.assertIn("strength:section:s5", strengths)
        self.assertIn("strength:node:s5:堆排序", strengths)
        self.assertIn("strength:method:s5:heap_sort", strengths)
        unknown_sections = {item.section_uid for item in self.profile.unknowns}
        self.assertIn("s4", unknown_sections)

    def test_personalization_off_returns_empty(self):
        profile = LearningWeaknessProfileService.from_status(
            _status(), personalization_enabled=False,
        )
        self.assertFalse(profile.personalization_enabled)
        self.assertEqual(profile.weaknesses, [])
        self.assertIn("个性化已关闭", profile.note)

    def test_rejected_status_is_not_a_diagnosis(self):
        status = CourseStatus(
            status="rejected", message="课程不可用", course_id=1,
            course_name="数据结构", captured_at=datetime(2026, 11, 26, 12, 0),
            evidence_version="ev-0",
        )
        profile = LearningWeaknessProfileService.from_status(status)
        self.assertEqual(profile.status, "rejected")
        self.assertEqual(profile.weaknesses, [])


if __name__ == "__main__":
    unittest.main()

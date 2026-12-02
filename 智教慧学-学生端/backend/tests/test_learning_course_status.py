"""课程学情与学习路线：分类、建议顺序、计划进展与导航边界。"""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.schemas.learning_chapter import ChapterSectionProgress
from app.schemas.learning_course_status import (
    CourseStatusLearner, CourseStatusRequest, EvidenceFlags, EvidenceItem, NavigationRequest,
    SectionEvidence, StudyPlanDraftRequest,
)
from app.schemas.learning_target import TargetReadiness
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep
from app.services.learning_capabilities import capability_for_section
from app.services.learning_chapter_service import _chapter_rows, sections_for_chapter
from app.services.learning_course_status_service import (
    CourseContext, EvidenceRowSet, _category_counts, _chapter_conclusion,
    _chapter_metrics, _course_conclusions, _filter_sections, _ordered_recommendations, _plan_read,
    _section_evidence, build_course_status, build_explanation_payload,
    build_plan_steps, build_section_status, summary_progress,
)
from app.services.learning_target_service import build_index
from app.schemas.learning_course_status import ChapterStatus


COURSE = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
CAPTURED = datetime(2026, 11, 16, 8, 0, 0)


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
        {"id": "ch3", "name": "第3章 栈和队列", "type": "Chapter", "uid": "u-3"},
        {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
    ]
    edges = [
        {"source": "root", "target": "ch3", "relationship_name": "包含"},
        {"source": "root", "target": "ch6", "relationship_name": "包含"},
    ]
    for node_id, name, uid, parent in (
        ("s31", "3.1 栈的定义与实现", "u-3.1", "ch3"),
        ("s33", "3.3 队列的定义与实现", "u-3.3", "ch3"),
        ("s61", "6.1 图的定义与基本术语", "u-6.1", "ch6"),
        ("s62", "6.2 图的存储结构", "u-6.2", "ch6"),
        ("s63", "6.3 图的遍历", "u-6.3", "ch6"),
    ):
        nodes.append({"id": node_id, "name": name, "type": "Chapter", "uid": uid})
        edges.append({"source": parent, "target": node_id, "relationship_name": "包含"})
    return {"nodes": nodes, "edges": edges}


def _readiness(can_verify=True):
    return TargetReadiness(
        can_study=True, can_practice=True, can_verify=can_verify,
        textbook_chunks=1, bank_questions=1, practice_questions=1,
    )


def _evidence(**overrides):
    values = dict(
        answered=0, correct=0, wrong_total=0, wrong_recent=0, open_stuck=0,
        active_mistakes=0, review_total=0, review_due=0, mastery_degree=0,
        last_evidence_at=None, run_ids=[], refs=[], sources=[],
    )
    values.update(overrides)
    return SectionEvidence(**values)


def _progress(status="not_started", verification="not_started", run_id=None):
    return ChapterSectionProgress(
        status=status, verification_status=verification,
        run_id=run_id, run_status="active" if run_id else None,
        completion_mode="verified" if verification == "verified" else None,
        independent_passed=2 if verification == "verified" else 0,
        required_checks=2,
    )


def _course_status(evidence_by_uid=None, progress_by_uid=None):
    index = build_index(_graph())
    evidence_by_uid = evidence_by_uid or {}
    progress_by_uid = progress_by_uid or {}
    chapters = []
    for _, _, chapter in _chapter_rows(index):
        sections = []
        for section in sections_for_chapter(index, chapter):
            uid = section["uid"]
            capability = capability_for_section(section["name"])
            status = build_section_status(
                section, chapter, capability, _readiness(),
                evidence_by_uid.get(uid, _evidence()),
                progress_by_uid.get(uid, _progress()),
                priority=0,
            )
            sections.append(status)
        ordered = _ordered_recommendations(sections)
        chapter_name = str(chapter.get("name") or "")
        metrics = _chapter_metrics(sections)
        chapters.append(ChapterStatus(
            chapter_uid=str(chapter.get("uid") or ""),
            chapter_name=chapter_name,
            progress=summary_progress(sections),
            counts=_category_counts(sections),
            sections=sections,
            recommended_section_uid=ordered[0].section_uid if ordered else None,
            **metrics,
            conclusion=_chapter_conclusion(chapter_name, sections, metrics),
        ))
    return build_course_status(COURSE, chapters, CAPTURED, 30), index


def _context_for(status):
    chapter_by_uid = {chapter.chapter_uid: chapter for chapter in status.chapters}
    section_map = {}
    for chapter in status.chapters:
        for section in chapter.sections:
            section_map[section.section_uid] = (chapter, section)
    return CourseContext(
        course=COURSE, index=build_index(_graph()), status=status,
        section_map=section_map, chapter_map=chapter_by_uid,
    )


class CourseStatusTests(unittest.TestCase):
    def test_two_students_get_different_evidence_based_suggestions(self):
        bfs_wrong = _evidence(
            answered=3, correct=1, wrong_total=2, wrong_recent=2,
            mastery_degree=1.0, last_evidence_at=datetime(2026, 11, 15, 9),
            run_ids=["run-bfs"], refs=["run:run-bfs", "wrong:9"],
            sources=["mastery", "exercise_record", "learning_run"],
        )
        first, _ = _course_status(
            evidence_by_uid={"u-6.3": bfs_wrong},
            progress_by_uid={"u-6.3": _progress("completed", "learned", "run-bfs")},
        )
        second, _ = _course_status()
        self.assertEqual(first.suggestions[0].section_uid, "u-6.3")
        self.assertEqual(first.suggestions[0].status, "observed_difficulty")
        self.assertEqual(first.learner.observed_difficulty, 1)
        self.assertNotEqual(second.suggestions[0].section_uid, "u-6.3")
        self.assertEqual(second.suggestions[0].status, "unevaluated")
        self.assertNotEqual(first.evidence_version, second.evidence_version)
        self.assertIn("观察到困难", first.message)

    def test_verified_methods_are_reported_separately_from_sections(self):
        learner = CourseStatusLearner(
            total=47, verified=0, verified_methods=1, evidence_coverage=1,
            recent_answered=3, recent_correct=3, recent_accuracy=1.0,
            has_records=True,
        )
        conclusions = _course_conclusions(learner, [])
        self.assertTrue(any("1 个具体方法独立通过" in item for item in conclusions))
        self.assertTrue(any("不等同整节 verified" in item for item in conclusions))

    def test_verified_section_is_counted_and_not_recommended(self):
        verified = _evidence(
            answered=4, correct=4, mastery_degree=4.6,
            run_ids=["run-63"], refs=["run:run-63"], sources=["mastery", "learning_run"],
        )
        status, _ = _course_status(
            evidence_by_uid={"u-6.3": verified},
            progress_by_uid={"u-6.3": _progress("completed", "verified", "run-63")},
        )
        section = next(item for item in status.suggestions if item.section_uid == "u-6.3") \
            if any(item.section_uid == "u-6.3" for item in status.suggestions) else None
        self.assertIsNone(section)
        self.assertEqual(status.learner.verified, 1)
        self.assertFalse(any(item.section_uid == "u-6.3" for item in status.suggestions))

    def test_goal_filter_limits_to_selected_chapter(self):
        status, index = _course_status()
        rows, label = _filter_sections(status, index, "第6章 图")
        self.assertEqual(label, "第6章 图")
        self.assertTrue(rows)
        self.assertTrue(all(row.section_uid.startswith("u-6") for row in rows))

    def test_plan_prefers_continue_then_weak_then_new(self):
        status, index = _course_status(
            evidence_by_uid={
                "u-6.3": _evidence(wrong_total=2, mastery_degree=1.0),
                "u-3.3": _evidence(review_due=1, review_total=1),
            },
            progress_by_uid={
                "u-3.3": _progress("in_progress", "not_started", "run-33"),
                "u-6.2": _progress("completed", "learned", "run-62"),
            },
        )
        steps, label = build_plan_steps(status, index, "", 120)
        self.assertEqual(label, "整门课")
        self.assertEqual(steps[0].section_uid, "u-3.3")
        self.assertEqual(steps[0].action, "continue")
        self.assertEqual(steps[0].stage, "continue")
        self.assertTrue(any(step.section_uid == "u-6.2" and step.action == "verify" for step in steps))
        self.assertFalse(any(step.completed for step in steps))

    def test_section_and_course_conclusions_explain_evidence(self):
        rich = _evidence(
            answered=12, correct=9, wrong_total=3, wrong_recent=2,
            recent_answered=8, recent_correct=6, recent_accuracy=0.75,
            open_stuck=1, active_mistakes=1, review_total=3, review_due=1,
            mastery_degree=3.4, mastery_band="solid", mastery_label="基本掌握",
            wrong_items=[EvidenceItem(id="wrong:1", title="BFS 入队标记判断错误", detail="答错 2 次", count=2)],
            mistake_items=[EvidenceItem(id="mistake:1", title="把访问标记与入队标记混用", detail="先讲清两者区别", count=1)],
            run_ids=["run-63"], sources=["mastery", "exercise_record", "learning_run"],
        )
        status, _ = _course_status(
            evidence_by_uid={"u-6.3": rich},
            progress_by_uid={"u-6.3": _progress("in_progress", "not_started", "run-63")},
        )
        section = next(item for chapter in status.chapters for item in chapter.sections
                      if item.section_uid == "u-6.3")
        self.assertIn("掌握度 3.4/5（基本掌握）", section.conclusion)
        self.assertIn("仍需留意", section.conclusion)
        self.assertIn("访问标记与入队标记", section.conclusion)
        self.assertEqual(section.evidence.evidence_strength, "medium")
        self.assertIn("近期正确率 75%", section.conclusion)
        self.assertTrue(status.conclusions)
        self.assertIn("75%", status.conclusions[1])
        self.assertEqual(status.learner.recent_accuracy, 0.75)
        self.assertEqual(status.learner.average_mastery, 3.4)
        self.assertEqual(status.learner.evidence_coverage, 1)

    def test_section_evidence_adds_node_mastery_and_trend(self):
        name = "6.3 图的遍历"
        rows = EvidenceRowSet(
            mastery={name: [(4, 3, 2.2, CAPTURED - timedelta(days=2), CAPTURED, "uid-6.3")]},
            records={name: [
                (5, 451, "BFS 入队标记", False, CAPTURED - timedelta(days=2)),
                (4, 450, "BFS 访问序列", True, CAPTURED - timedelta(days=5)),
                (3, 449, "BFS 邻接点顺序", False, CAPTURED - timedelta(days=8)),
                (2, 448, "BFS 队列变化", True, CAPTURED - timedelta(days=35)),
                (1, 447, "BFS 标记时机", True, CAPTURED - timedelta(days=40)),
            ]},
        )
        evidence, flags, _ = _section_evidence(
            rows, {"uid": "u-6.3", "name": name}, None, [], CAPTURED, 30,
        )
        self.assertEqual(evidence.recent_answered, 3)
        self.assertEqual(evidence.recent_accuracy, 0.3333)
        self.assertEqual(evidence.previous_answered, 2)
        self.assertEqual(evidence.previous_accuracy, 1.0)
        self.assertEqual(evidence.accuracy_delta, -0.6667)
        self.assertEqual(len(evidence.nodes), 1)
        self.assertEqual(evidence.nodes[0].mastery_band, "developing")
        self.assertEqual(evidence.nodes[0].node_uid, "uid-6.3")
        self.assertEqual(evidence.weak_nodes[0].node_name, name)
        self.assertFalse(flags.missing_records)

    def test_section_evidence_keeps_first_and_last_lifecycle(self):
        name = "6.3 图的遍历"
        first = CAPTURED - timedelta(days=12)
        rows = EvidenceRowSet(
            records={name: [(1, 451, "BFS 入队标记", False, CAPTURED - timedelta(days=2))]},
            mistake_lifecycle={name: (first, CAPTURED - timedelta(days=1))},
        )
        evidence, _, _ = _section_evidence(
            rows, {"uid": "u-6.3", "name": name}, None, [], CAPTURED, 30,
        )
        self.assertEqual(evidence.first_evidence_at, first)
        self.assertEqual(evidence.last_evidence_at, CAPTURED - timedelta(days=1))

    def test_explanation_payload_only_carries_summary_evidence(self):
        status, _ = _course_status(
            evidence_by_uid={"u-6.3": _evidence(
                answered=4, correct=2, wrong_total=2, recent_answered=3,
                recent_correct=1, recent_accuracy=0.3333, mastery_degree=2.1,
                mastery_band="developing", mastery_label="发展中",
                wrong_items=[EvidenceItem(id="wrong:9", title="入队标记混淆", detail="答错 2 次", count=2)],
                sources=["mastery", "exercise_record"],
            )},
        )
        payload = build_explanation_payload(status)
        self.assertEqual(payload["course_name"], "数据结构")
        self.assertEqual(len(payload["conclusions"]), len(status.conclusions))
        chapter = next(item for item in payload["chapters"] if "第6章" in item["name"])
        self.assertTrue(chapter["sections"])
        section = next(item for item in chapter["sections"] if item["name"] == "6.3 图的遍历")
        self.assertEqual(section["issues"], ["入队标记混淆"])
        self.assertNotIn("refs", section)
        self.assertNotIn("run_ids", section)

    def test_schedule_projects_finish_and_lateness(self):
        status, index = _course_status()
        steps, _ = build_plan_steps(status, index, "第6章", 20)
        plan = LearningStudyPlan(
            id=9, stu_id=1, course_id=1, kg_id=6, status="draft",
            plan_version=None, weekly_minutes=20, summary="", rationale="",
            deadline=datetime.now().date() + timedelta(days=1),
            evidence_version=status.evidence_version,
            evidence_captured_at=status.captured_at,
        )
        rows = [
            LearningStudyPlanStep(
                id=index, plan_id=9, position=step.position,
                chapter_uid=step.chapter_uid, chapter_name=step.chapter_name,
                section_uid=step.section_uid, section_name=step.section_name,
                capability_id=step.capability_id, action=step.action, stage=step.stage,
                reason_code=step.reason_code, reason_text=step.reason_text,
                estimated_minutes=step.estimated_minutes,
                evidence_snapshot=None,
            )
            for index, step in enumerate(steps, start=1)
        ]
        read = _plan_read(plan, rows, _context_for(status))
        self.assertEqual(read.schedule.remaining_steps, len(steps))
        self.assertGreaterEqual(read.schedule.weeks_needed, len(steps))
        self.assertFalse(read.schedule.on_time)
        self.assertIsNotNone(read.schedule.estimated_finish_date)
        self.assertIn("比期限晚", read.schedule.note)
        self.assertEqual(len(read.schedule.weeks), read.schedule.weeks_needed)

    def test_steps_use_current_evidence_snapshot(self):
        status, index = _course_status(
            evidence_by_uid={"u-6.3": _evidence(wrong_total=2, mastery_degree=1.0)},
        )
        steps, _ = build_plan_steps(status, index, "6.3 图的遍历", 120)
        self.assertEqual([step.section_uid for step in steps], ["u-6.3"])
        snapshot = steps[0].evidence_snapshot
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.evidence.wrong_total, 2)
        self.assertEqual(snapshot.captured_at, CAPTURED)


class PlanReadTests(unittest.TestCase):
    def _context(self, status):
        return _context_for(status)

    def test_verified_step_completes_and_next_step_moves(self):
        first, _ = _course_status(
            evidence_by_uid={"u-6.3": _evidence(wrong_total=2, mastery_degree=1.0)},
        )
        steps, _ = build_plan_steps(first, build_index(_graph()), "第6章", 120)
        plan = LearningStudyPlan(
            id=7, stu_id=1, course_id=1, kg_id=6, status="active",
            plan_version=1, weekly_minutes=120, summary="", rationale="",
            evidence_version=first.evidence_version,
            evidence_captured_at=first.captured_at,
        )
        rows = [
            LearningStudyPlanStep(
                id=index, plan_id=7, position=step.position,
                chapter_uid=step.chapter_uid, chapter_name=step.chapter_name,
                section_uid=step.section_uid, section_name=step.section_name,
                capability_id=step.capability_id, action=step.action, stage=step.stage,
                reason_code=step.reason_code, reason_text=step.reason_text,
                estimated_minutes=step.estimated_minutes,
                evidence_snapshot=step.evidence_snapshot.model_dump(mode="json"),
            )
            for index, step in enumerate(steps, start=1)
        ]
        changed, _ = _course_status(
            evidence_by_uid={
                "u-6.3": _evidence(
                    answered=4, correct=4, mastery_degree=4.5, run_ids=["run-63"],
                    sources=["mastery", "learning_run"],
                ),
            },
            progress_by_uid={"u-6.3": _progress("completed", "verified", "run-63")},
        )
        read = _plan_read(plan, rows, self._context(changed))
        completed = next(step for step in read.steps if step.section_uid == "u-6.3")
        self.assertTrue(completed.completed)
        self.assertEqual(completed.progress.verification_status, "verified")
        self.assertIsNotNone(read.next_step)
        self.assertNotEqual(read.next_step.section_uid, "u-6.3")
        self.assertTrue(read.evidence_changed)
        self.assertEqual(read.progress.completed, 1)

    def test_missing_section_is_not_remapped(self):
        first, _ = _course_status()
        steps, _ = build_plan_steps(first, build_index(_graph()), "第6章", 120)
        plan = LearningStudyPlan(
            id=8, stu_id=1, course_id=1, kg_id=6, status="active",
            plan_version=1, weekly_minutes=120, summary="", rationale="",
            evidence_version=first.evidence_version,
            evidence_captured_at=first.captured_at,
        )
        rows = [LearningStudyPlanStep(
            id=1, plan_id=8, position=1,
            chapter_uid="u-6", chapter_name="第6章 图",
            section_uid="u-missing", section_name="已移除小节",
            capability_id="section.6.3", action="start", stage="new",
            reason_code="not_started", reason_text="", estimated_minutes=20,
            evidence_snapshot=None,
        )]
        read = _plan_read(plan, rows, self._context(first))
        self.assertEqual(read.steps[0].status, "unevaluated")
        self.assertFalse(read.steps[0].available)
        self.assertFalse(read.steps[0].completed)
        self.assertIsNone(read.next_step)
        self.assertIn("需重新生成", read.message)


class CourseAttentionTests(unittest.TestCase):
    def test_continue_task_precedes_review_and_weak_without_duplicate_section(self):
        status, _ = _course_status(
            evidence_by_uid={
                "u-6.3": _evidence(
                    answered=4, correct=2, wrong_total=2, open_stuck=1, review_due=2,
                    mastery_degree=1.0, refs=["wrong:1", "stuck:2"],
                    sources=["exercise_record", "stuck_point", "review_item"],
                ),
                "u-3.3": _evidence(review_due=2, sources=["review_item"]),
            },
            progress_by_uid={"u-6.3": _progress("in_progress", run_id="run-bfs")},
        )
        kinds = [item.kind for item in status.attention]
        self.assertEqual(kinds[0], "continue_task")
        self.assertIn("review_due", kinds)
        self.assertEqual(
            sum(1 for item in status.attention if item.section_uid == "u-6.3"), 1,
        )
        self.assertEqual(status.attention[0].run_id, "run-bfs")
        self.assertEqual(status.attention[0].section_uid, "u-6.3")
        self.assertIn("先收尾进行中的任务", status.headline)

    def test_no_records_offers_start_and_readable_headline(self):
        status, _ = _course_status()
        self.assertEqual(status.attention[0].kind, "start")
        self.assertEqual(status.attention[0].action_label, "开始学习")
        self.assertIn("还没有学习记录", status.headline)

    def test_all_verified_has_no_attention(self):
        uids = ["u-3.1", "u-3.3", "u-6.1", "u-6.2", "u-6.3"]
        evidence = {
            uid: _evidence(
                answered=2, correct=2, run_ids=[f"run:{uid}"], sources=["learning_run"],
            )
            for uid in uids
        }
        progress = {
            uid: _progress("completed", "verified", f"run:{uid}") for uid in uids
        }
        status, _ = _course_status(evidence_by_uid=evidence, progress_by_uid=progress)
        self.assertEqual(status.attention, [])
        self.assertIn("全部", status.headline)

    def test_attention_is_capped_and_keeps_one_item_per_section(self):
        status, _ = _course_status(
            evidence_by_uid={
                uid: _evidence(
                    answered=2, wrong_total=2, mastery_degree=1.0,
                    sources=["exercise_record"],
                )
                for uid in ["u-3.1", "u-3.3", "u-6.1", "u-6.2", "u-6.3"]
            },
        )
        self.assertLessEqual(len(status.attention), 5)
        self.assertEqual(
            len({item.section_uid for item in status.attention if item.section_uid}),
            len([item for item in status.attention if item.section_uid]),
        )


class ApiRegistrationTests(unittest.TestCase):
    def test_endpoints_are_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        for path in (
            "/api/learning/courses/status",
            "/api/learning/courses/status/explain",
            "/api/learning/navigation/resolve",
            "/api/learning/study-plans/draft",
            "/api/learning/study-plans/{plan_id}/confirm",
            "/api/learning/study-plans/current",
            "/api/learning/study-plans/history",
            "/api/learning/study-plans/{plan_id}",
            "/api/learning/study-plans/{plan_id}/archive",
            "/api/learning/study-plans/{plan_id}/end",
            "/api/learning/study-plans/{plan_id}/verification",
            "/api/learning/study-plans/{plan_id}/verification/{verification_id}/hint",
            "/api/learning/study-plans/{plan_id}/verification/{verification_id}/submit",
        ):
            self.assertIn(path, paths)


class RequestValidationTests(unittest.TestCase):
    def test_requests_are_strict_and_bounded(self):
        with self.assertRaises(Exception):
            CourseStatusRequest(course_id=1, extra=1)
        with self.assertRaises(Exception):
            StudyPlanDraftRequest(course_id=1, weekly_minutes=10)
        with self.assertRaises(Exception):
            StudyPlanDraftRequest(course_id=1, request_id="x" * 81)
        request = StudyPlanDraftRequest(course_id=1, deadline="2026-12-20")
        self.assertEqual(request.deadline, datetime(2026, 12, 20).date())
        with self.assertRaises(Exception):
            StudyPlanDraftRequest(course_id=1, deadline="2026/12/20")
        with self.assertRaises(Exception):
            NavigationRequest(course_id=1, section_uid="x" * 200)


if __name__ == "__main__":
    unittest.main()

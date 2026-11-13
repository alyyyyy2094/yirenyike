"""章节级只读汇总与单节任务序列：解析、进展、排序与汇总编排。"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.schemas.learning_chapter import (
    ChapterEvidence,
    ChapterSectionProgress,
    ChapterSectionSummary,
    ChapterSummaryRequest,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_capabilities import capability_for_section
from app.services.learning_chapter_service import (
    LearningChapterService,
    RunSnapshot,
    build_progress,
    build_route,
    build_sequence,
    resolve_chapter,
    run_section_uid,
    section_progress,
    sections_for_chapter,
)
from app.services.learning_target_service import build_index


def _graph():
    nodes = [{"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
             {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
             {"id": "s31", "name": "3.1 栈的定义与实现", "type": "Chapter", "uid": "u-3.1"}]
    edges = [{"source": "root", "target": "ch6", "relationship_name": "包含"},
             {"source": "root", "target": "s31", "relationship_name": "包含"}]
    for index, (code, title) in enumerate((
        ("6.1", "图的定义与基本术语"), ("6.2", "图的存储结构"), ("6.3", "图的遍历"),
        ("6.4", "最小生成树"), ("6.5", "最短路径"), ("6.6", "拓扑排序与关键路径"),
    ), start=1):
        node_id = f"s{index}"
        nodes.append({"id": node_id, "name": f"{code} {title}", "type": "Chapter", "uid": f"u-{code}"})
        edges.append({"source": "ch6", "target": node_id, "relationship_name": "包含"})
    nodes.append({"id": "n65", "name": "最短路径算法", "type": "DataStructure", "uid": "u-n65"})
    edges.append({"source": "s5", "target": "n65", "relationship_name": "包含"})
    return {"nodes": nodes, "edges": edges}


def _run(scope: str, status: str, *, node_uid: str = "", node_name: str = "",
         required: int = 2, mode: str = "verified", minute: int = 0,
         method: str = "") -> RunSnapshot:
    policy = {"context": {"completion_policy": {
        "required_distinct_new_variants": required, "completion_mode": mode,
    }}, "general_method": method}
    return RunSnapshot(
        id=f"run-{scope}-{status}-{minute}", scope=scope, status=status,
        node_uid=node_uid, node_name=node_name, planning_input=policy,
        updated_at=datetime(2026, 11, 8, 12, minute),
    )


def _evidence(**overrides) -> ChapterEvidence:
    values = dict(mastery_degree=0, answered=0, correct=0, wrong_count=0, open_stuck=0,
                  active_mistakes=0, review_total=0, review_due=0, plan_pending=0,
                  runs_completed=0, runs_active=0)
    values.update(overrides)
    return ChapterEvidence(**values)


def _section(code: str, *, priority: float, progress: ChapterSectionProgress,
             evidence: ChapterEvidence | None = None, can_verify: bool = True) -> ChapterSectionSummary:
    title = {
        "6.1": "图的定义与基本术语", "6.2": "图的存储结构", "6.3": "图的遍历",
        "6.4": "最小生成树", "6.5": "最短路径", "6.6": "拓扑排序与关键路径",
    }[code]
    return ChapterSectionSummary(
        section_uid=f"u-{code}", section_name=f"{code} {title}",
        capability_id=f"section.{code}",
        readiness=TargetReadiness(
            can_study=True, can_practice=False, can_verify=can_verify,
            textbook_chunks=1, bank_questions=0, practice_questions=0,
        ),
        evidence=evidence or _evidence(), priority=priority, progress=progress,
    )


class ChapterResolveTests(unittest.TestCase):
    def setUp(self):
        self.index = build_index(_graph())

    def test_resolve_title_with_suffix(self):
        chapter, options, reason = resolve_chapter(self.index, "图这一章")
        self.assertEqual(chapter["name"], "第6章 图")
        self.assertIsNone(reason)
        self.assertEqual(len(options), 1)

    def test_resolve_chapter_number(self):
        chapter, _, reason = resolve_chapter(self.index, "第6章")
        self.assertEqual(chapter["name"], "第6章 图")
        self.assertIsNone(reason)

    def test_resolve_unknown_returns_all_options(self):
        chapter, options, reason = resolve_chapter(self.index, "没有这一章")
        self.assertIsNone(chapter)
        self.assertEqual(reason, "chapter_missing")
        self.assertEqual([row[2]["name"] for row in options], ["第6章 图"])

    def test_sections_are_ordered(self):
        chapter, _, _ = resolve_chapter(self.index, "图")
        sections = sections_for_chapter(self.index, chapter)
        self.assertEqual([section["name"] for section in sections], [
            "6.1 图的定义与基本术语", "6.2 图的存储结构", "6.3 图的遍历",
            "6.4 最小生成树", "6.5 最短路径", "6.6 拓扑排序与关键路径",
        ])


class ChapterRunMappingTests(unittest.TestCase):
    def setUp(self):
        self.index = build_index(_graph())

    def test_section_scope_maps_to_itself(self):
        run = _run("node:u-6.1", "active", node_uid="u-6.1", node_name="6.1 图的定义与基本术语")
        self.assertEqual(run_section_uid(self.index, run), "u-6.1")

    def test_child_node_maps_to_direct_section(self):
        run = _run("node:u-n65", "active", node_uid="u-n65", node_name="最短路径算法")
        self.assertEqual(run_section_uid(self.index, run), "u-6.5")

    def test_legacy_topic_maps_to_known_section(self):
        run = _run("stack.lifo", "completed", node_name="栈")
        self.assertEqual(run_section_uid(self.index, run), "u-3.1")

    def test_unknown_scope_is_not_guessed(self):
        run = _run("node:missing", "active", node_uid="missing", node_name="图外节点")
        self.assertIsNone(run_section_uid(self.index, run))


class ChapterProgressTests(unittest.TestCase):
    def setUp(self):
        self.capability = capability_for_section("6.1 图的定义与基本术语")

    def test_completed_verified_run(self):
        progress = section_progress([_run("node:u-6.1", "completed")], self.capability)
        self.assertEqual(progress.status, "completed")
        self.assertEqual(progress.verification_status, "verified")
        self.assertEqual(progress.independent_passed, 2)
        self.assertEqual(progress.required_checks, 2)

    def test_completed_learned_run_is_not_verified(self):
        progress = section_progress(
            [_run("node:u-6.1", "completed", required=0, mode="learned")], self.capability
        )
        self.assertEqual(progress.status, "completed")
        self.assertEqual(progress.verification_status, "learned")
        self.assertEqual(progress.independent_passed, 0)

    def test_active_run_keeps_previous_verification_status(self):
        runs = [_run("node:u-6.1", "completed", minute=1), _run("node:u-6.1", "active", minute=2)]
        progress = section_progress(runs, self.capability)
        self.assertEqual(progress.status, "in_progress")
        self.assertEqual(progress.verification_status, "verified")
        self.assertEqual(progress.run_status, "active")

    def test_no_run_is_not_started(self):
        progress = section_progress([], self.capability)
        self.assertEqual(progress.status, "not_started")
        self.assertEqual(progress.verification_status, "not_started")
        self.assertIsNone(progress.run_id)

    def test_generic_base_can_include_method_runs(self):
        method_run = _run("node:u-6.1", "completed", method="bfs")
        self.assertEqual(section_progress([method_run], self.capability).status, "not_started")
        progress = section_progress([method_run], self.capability, include_method_runs=True)
        self.assertEqual(progress.status, "completed")
        self.assertEqual(progress.verification_status, "verified")


class ChapterSequenceTests(unittest.TestCase):
    def _sections(self):
        return [
            _section("6.1", priority=8, progress=ChapterSectionProgress(status="not_started"),
                     evidence=_evidence(wrong_count=2, answered=3)),
            _section("6.2", priority=2, progress=ChapterSectionProgress(status="in_progress")),
            _section("6.3", priority=1, progress=ChapterSectionProgress(status="not_started")),
            _section("6.4", priority=5, progress=ChapterSectionProgress(
                status="completed", verification_status="learned")),
            _section("6.5", priority=7, progress=ChapterSectionProgress(
                status="completed", verification_status="verified")),
            _section("6.6", priority=20, progress=ChapterSectionProgress(status="not_started"),
                     can_verify=False),
        ]

    def test_sequence_prioritizes_active_then_weak_verifiable_sections(self):
        sequence = build_sequence(self._sections())
        self.assertEqual([step.section_uid for step in sequence], [
            "u-6.2", "u-6.1", "u-6.3", "u-6.6", "u-6.4", "u-6.5",
        ])
        self.assertEqual([step.order for step in sequence], [1, 2, 3, 4, 5, 6])
        self.assertEqual(sequence[0].action, "continue")
        self.assertEqual(sequence[0].reason, "continue_active")
        self.assertEqual(sequence[1].reason, "weak_evidence")
        self.assertEqual(sequence[4].reason, "learned")
        self.assertEqual(sequence[5].reason, "verified")
        self.assertTrue(all(step.action == "review" for step in sequence[4:]))

    def test_progress_counts_are_separate(self):
        progress = build_progress(self._sections())
        self.assertEqual((progress.total, progress.completed, progress.in_progress,
                          progress.not_started, progress.verified), (6, 2, 1, 3, 1))

    def test_route_groups_stages_estimates_time_and_skips_verified(self):
        sections = self._sections()
        route = build_route(sections, build_sequence(sections))
        self.assertEqual([phase.phase_id for phase in route.phases],
                         ["continue", "weak", "new", "verify"])
        self.assertEqual([step.section_uid for step in route.phases[0].steps], ["u-6.2"])
        self.assertEqual([step.section_uid for step in route.phases[1].steps], ["u-6.1"])
        self.assertEqual([step.section_uid for step in route.phases[2].steps], ["u-6.3", "u-6.6"])
        self.assertEqual([step.section_uid for step in route.phases[3].steps], ["u-6.4"])
        self.assertNotIn("u-6.5", [step.section_uid for phase in route.phases for step in phase.steps])
        self.assertEqual(route.total_minutes, 100)
        self.assertEqual(route.estimated_sessions, 5)
        self.assertEqual(route.next_step.section_uid, "u-6.2")
        self.assertEqual(route.phases[2].milestone, "完成剩余小节的阅读与练习")

    def test_route_is_empty_when_all_sections_are_verified(self):
        sections = [_section("6.5", priority=1, progress=ChapterSectionProgress(
            status="completed", verification_status="verified"))]
        route = build_route(sections, build_sequence(sections))
        self.assertEqual(route.phases, [])
        self.assertEqual(route.total_minutes, 0)
        self.assertIsNone(route.next_step)
        self.assertIn("已完成独立验证", route.message)


class ChapterSummaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_summary_builds_six_sections_and_sequence(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        counts = {
            "textbook_chunks": 4, "textbook_total": 4, "bank_questions": 2, "bank_total": 2,
            "practice_questions": 1, "practice_total": 1,
        }
        evidence = ChapterEvidence(mastery_degree=2.5, answered=4, correct=3, wrong_count=1,
                                   open_stuck=1, review_due=1, runs_completed=1)
        with patch("app.services.learning_chapter_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_chapter_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)), \
             patch("app.services.learning_chapter_service.LearningTargetService._counts",
                   new=AsyncMock(return_value=counts)), \
             patch("app.services.learning_chapter_service._load_runs",
                   new=AsyncMock(return_value={})), \
             patch("app.services.learning_chapter_service._evidence",
                   new=AsyncMock(return_value=(evidence, 4.0))):
            result = await LearningChapterService().summary(
                None, 1, ChapterSummaryRequest(course_id=1, chapter="图这一章")
            )
        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.chapter_name, "第6章 图")
        self.assertEqual(len(result.sections), 6)
        self.assertTrue(result.sections[0].readiness.can_verify)
        self.assertEqual(result.sections[0].evidence.mastery_degree, 2.5)
        self.assertEqual(result.sections[0].priority, 4.0)
        self.assertEqual(result.progress.total, 6)
        self.assertEqual(result.progress.not_started, 6)
        self.assertEqual(len(result.sequence), 6)
        self.assertEqual(result.next_section_uid, result.sequence[0].section_uid)
        self.assertIsNotNone(result.route)
        self.assertEqual(result.route.total_minutes, 120)
        self.assertEqual(result.route.estimated_sessions, 6)
        self.assertEqual(result.route.next_step.section_uid, result.sequence[0].section_uid)

    async def test_summary_marks_active_section_first(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        counts = {
            "textbook_chunks": 4, "textbook_total": 4, "bank_questions": 2, "bank_total": 2,
            "practice_questions": 1, "practice_total": 1,
        }
        evidence = ChapterEvidence(mastery_degree=2.5, answered=4, correct=3)
        runs = {"u-6.2": [_run("node:u-6.2", "active", node_uid="u-6.2",
                               node_name="6.2 图的存储结构")]}
        with patch("app.services.learning_chapter_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_chapter_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)), \
             patch("app.services.learning_chapter_service.LearningTargetService._counts",
                   new=AsyncMock(return_value=counts)), \
             patch("app.services.learning_chapter_service._load_runs",
                   new=AsyncMock(return_value=runs)), \
             patch("app.services.learning_chapter_service._evidence",
                   new=AsyncMock(return_value=(evidence, 4.0))):
            result = await LearningChapterService().summary(
                None, 1, ChapterSummaryRequest(course_id=1, chapter="第6章")
            )
        self.assertEqual(result.sequence[0].section_uid, "u-6.2")
        self.assertEqual(result.sequence[0].action, "continue")
        self.assertEqual(result.progress.in_progress, 1)
        self.assertEqual(result.route.next_step.section_uid, "u-6.2")
        self.assertEqual(result.route.phases[0].phase_id, "continue")
        self.assertEqual(result.progress.not_started, 5)


if __name__ == "__main__":
    unittest.main()

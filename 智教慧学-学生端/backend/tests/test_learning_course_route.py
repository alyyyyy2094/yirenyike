"""整门课路线：批量聚合、全局下一步与只读边界。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.schemas.learning_chapter import (
    ChapterEvidence,
    ChapterSectionProgress,
    ChapterSectionSummary,
    CourseRouteChapter,
    CourseRouteRequest,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_capabilities import capability_for_section
from app.services.learning_chapter_service import (
    CourseDataIndex,
    LearningChapterService,
    build_course_route,
    build_progress,
    build_route,
    build_sequence,
)


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
        {"id": "ch1", "name": "第1章 绪论", "type": "Chapter", "uid": "u-1"},
        {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
    ]
    edges = [
        {"source": "root", "target": "ch1", "relationship_name": "包含"},
        {"source": "root", "target": "ch6", "relationship_name": "包含"},
    ]
    for node_id, name, uid, parent in (
        ("s11", "1.1 数据结构的基本概念", "u-1.1", "ch1"),
        ("s12", "1.2 逻辑结构与存储结构", "u-1.2", "ch1"),
        ("s61", "6.1 图的定义与基本术语", "u-6.1", "ch6"),
        ("s62", "6.2 图的存储结构", "u-6.2", "ch6"),
    ):
        nodes.append({"id": node_id, "name": name, "type": "Chapter", "uid": uid})
        edges.append({"source": parent, "target": node_id, "relationship_name": "包含"})
    return {"nodes": nodes, "edges": edges}


def _evidence(**overrides):
    values = dict(mastery_degree=0, answered=0, correct=0, wrong_count=0, open_stuck=0,
                  active_mistakes=0, review_total=0, review_due=0, plan_pending=0,
                  runs_completed=0, runs_active=0)
    values.update(overrides)
    return ChapterEvidence(**values)


def _section(uid, name, status="not_started", verification="not_started", evidence=None,
             review_due=0):
    return ChapterSectionSummary(
        section_uid=uid, section_name=name, capability_id="section.test",
        readiness=TargetReadiness(
            can_study=True, can_practice=True, can_verify=True,
            textbook_chunks=1, bank_questions=1, practice_questions=1,
        ),
        evidence=evidence or _evidence(review_due=review_due),
        priority=float(review_due),
        progress=ChapterSectionProgress(status=status, verification_status=verification),
    )


def _chapter(name, uid, sections):
    sequence = build_sequence(sections)
    return CourseRouteChapter(
        chapter_uid=uid, chapter_name=name,
        progress=build_progress(sections), route=build_route(sections, sequence, 20),
        message="本章还有待推进小节。",
    )


class CourseRoutePureTests(unittest.TestCase):
    def _chapters(self):
        first = _chapter("第1章 绪论", "u-1", [
            _section("u-1.1", "1.1 数据结构的基本概念", status="in_progress"),
            _section("u-1.2", "1.2 逻辑结构与存储结构"),
        ])
        second = _chapter("第6章 图", "u-6", [
            _section("u-6.1", "6.1 图的定义与基本术语",
                     evidence=_evidence(wrong_count=2, review_due=1)),
            _section("u-6.2", "6.2 图的存储结构", status="completed",
                     verification="verified"),
        ])
        all_sections = [
            _section("u-1.1", "1.1 数据结构的基本概念", status="in_progress"),
            _section("u-1.2", "1.2 逻辑结构与存储结构"),
            _section("u-6.1", "6.1 图的定义与基本术语",
                     evidence=_evidence(wrong_count=2, review_due=1)),
            _section("u-6.2", "6.2 图的存储结构", status="completed",
                     verification="verified"),
        ]
        return [first, second], all_sections

    def test_course_route_aggregates_and_prioritizes_continue(self):
        chapters, sections = self._chapters()
        route = build_course_route(chapters, sections, 20, 1, "数据结构")
        self.assertEqual(route.status, "resolved")
        self.assertEqual(route.progress.total, 4)
        self.assertEqual(route.progress.in_progress, 1)
        self.assertEqual(route.progress.verified, 1)
        self.assertEqual(route.learner.weak_sections, 1)
        self.assertEqual(route.learner.review_due_sections, 1)
        self.assertEqual(route.total_minutes, 60)
        self.assertEqual(route.estimated_sessions, 3)
        self.assertEqual(route.next_step.section_uid, "u-1.1")
        self.assertEqual(route.next_step.chapter_name, "第1章 绪论")
        self.assertIn("已汇总 2 章 4 个小节", route.message)

    def test_empty_route_has_no_next_step(self):
        sections = [_section("u-6.2", "6.2 图的存储结构", status="completed",
                             verification="verified")]
        chapters = [_chapter("第6章 图", "u-6", sections)]
        route = build_course_route(chapters, sections, 20, 1, "数据结构")
        self.assertIsNone(route.next_step)
        self.assertEqual(route.total_minutes, 0)
        self.assertEqual(route.estimated_sessions, 0)
        self.assertIn("没有待推进", route.message)


class CourseDataIndexTests(unittest.TestCase):
    def test_counts_and_evidence_from_batched_index(self):
        section = {"uid": "u-6.1", "name": "6.1 图的定义与基本术语"}
        capability = capability_for_section(section["name"])
        index = CourseDataIndex(
            mastery={section["name"]: [(2, 1, 3.0)]},
            wrong={section["name"]: 2},
            stuck={section["name"]: 1},
            mistakes={section["name"]: 1},
            review_total={section["name"]: 3},
            review_due={section["name"]: 2},
            plan_pending={section["name"]: 1},
            visible_paths=["数据结构/第6章 图/6.1 图的定义与基本术语"],
            total_paths=[
                "数据结构/第6章 图/6.1 图的定义与基本术语",
                "数据结构/第6章 图/6.1 图的定义与基本术语/隐藏",
            ],
            visible_questions=[
                (section["name"], "图的基本术语单选", "single_choice"),
                (section["name"], "图的基本术语多选", "multiple_choice"),
            ],
            total_questions=[
                (section["name"], "图的基本术语单选", "single_choice"),
                (section["name"], "图的基本术语多选", "multiple_choice"),
                (section["name"], "隐藏单选", "single_choice"),
            ],
        )
        counts = index.counts_for(section, capability)
        self.assertEqual(counts["textbook_chunks"], 1)
        self.assertEqual(counts["textbook_total"], 2)
        self.assertEqual(counts["bank_questions"], 2)
        self.assertEqual(counts["bank_total"], 3)
        self.assertEqual(counts["practice_questions"], 1)
        self.assertEqual(counts["practice_total"], 2)
        evidence, priority = index.evidence_for(section, capability, [])
        self.assertEqual((evidence.mastery_degree, evidence.answered, evidence.correct),
                         (3.0, 2, 1))
        self.assertEqual((evidence.wrong_count, evidence.open_stuck, evidence.active_mistakes),
                         (2, 1, 1))
        self.assertEqual((evidence.review_total, evidence.review_due, evidence.plan_pending),
                         (3, 2, 1))
        self.assertGreater(priority, 0)


class CourseRouteApiTests(unittest.TestCase):
    def test_endpoint_is_registered(self):
        from app.main import app
        paths = app.openapi()["paths"]
        self.assertIn("/api/learning/courses/route", paths)
        self.assertIn("post", paths["/api/learning/courses/route"])


class CourseRouteServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_course_route_builds_chapters_without_per_section_queries(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        counts = {
            "textbook_chunks": 1, "textbook_total": 1, "bank_questions": 1, "bank_total": 1,
            "practice_questions": 1, "practice_total": 1,
        }
        evidence = _evidence(mastery_degree=1.0, answered=2, correct=1)
        fake_index = SimpleNamespace(
            counts_for=lambda section, capability: counts,
            evidence_for=lambda section, capability, runs: (evidence, 2.0),
        )
        with patch("app.services.learning_chapter_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_chapter_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)), \
             patch("app.services.learning_chapter_service._load_runs",
                   new=AsyncMock(return_value={})), \
             patch("app.services.learning_chapter_service.build_course_data_index",
                   new=AsyncMock(return_value=fake_index)):
            route = await LearningChapterService().course_route(
                None, 1, CourseRouteRequest(course_id=1, minutes_per_session=20)
            )
        self.assertEqual(route.status, "resolved")
        self.assertEqual([chapter.chapter_name for chapter in route.chapters],
                         ["第1章 绪论", "第6章 图"])
        self.assertEqual(route.progress.total, 4)
        self.assertEqual(route.next_step.section_uid, "u-1.1")
        self.assertEqual(route.chapters[0].route.next_step.section_uid, "u-1.1")

    async def test_course_route_can_limit_to_selected_chapters(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        counts = {
            "textbook_chunks": 1, "textbook_total": 1, "bank_questions": 1, "bank_total": 1,
            "practice_questions": 1, "practice_total": 1,
        }
        evidence = _evidence()
        fake_index = SimpleNamespace(
            counts_for=lambda section, capability: counts,
            evidence_for=lambda section, capability, runs: (evidence, 0.0),
        )
        with patch("app.services.learning_chapter_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_chapter_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)), \
             patch("app.services.learning_chapter_service._load_runs",
                   new=AsyncMock(return_value={})), \
             patch("app.services.learning_chapter_service.build_course_data_index",
                   new=AsyncMock(return_value=fake_index)):
            route = await LearningChapterService().course_route(
                None, 1, CourseRouteRequest(course_id=1, chapter_uids=["u-6", "u-1"]),
            )
        self.assertEqual([chapter.chapter_name for chapter in route.chapters],
                         ["第6章 图", "第1章 绪论"])
        self.assertEqual(route.progress.total, 4)
        self.assertEqual(route.next_step.chapter_name, "第6章 图")

    async def test_course_route_rejects_unknown_chapter(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        with patch("app.services.learning_chapter_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_chapter_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)):
            with self.assertRaises(HTTPException) as caught:
                await LearningChapterService().course_route(
                    None, 1, CourseRouteRequest(course_id=1, chapter_uids=["missing"]),
                )
        self.assertEqual(caught.exception.status_code, 409)

    async def test_course_route_rejects_empty_graph_chapters(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        graph = {"nodes": [{"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"}],
                 "edges": []}
        with patch("app.services.learning_chapter_service.load_scope",
                   new=AsyncMock(return_value=(course, graph, {}))), \
             patch("app.services.learning_chapter_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)):
            route = await LearningChapterService().course_route(
                None, 1, CourseRouteRequest(course_id=1)
            )
        self.assertEqual(route.status, "rejected")
        self.assertIsNone(route.next_step)
        self.assertEqual(route.chapters, [])


if __name__ == "__main__":
    unittest.main()

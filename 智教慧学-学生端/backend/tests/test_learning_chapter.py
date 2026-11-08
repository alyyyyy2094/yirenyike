"""章节级只读汇总：章节解析、小节枚举与汇总编排。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.schemas.learning_chapter import ChapterEvidence, ChapterSummaryRequest
from app.services.learning_chapter_service import (
    LearningChapterService,
    resolve_chapter,
    sections_for_chapter,
)
from app.services.learning_target_service import build_index


def _graph():
    nodes = [{"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
             {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"}]
    edges = [{"source": "root", "target": "ch6", "relationship_name": "包含"}]
    for index, (code, title) in enumerate((
        ("6.1", "图的定义与基本术语"), ("6.2", "图的存储结构"), ("6.3", "图的遍历"),
        ("6.4", "最小生成树"), ("6.5", "最短路径"), ("6.6", "拓扑排序与关键路径"),
    ), start=1):
        node_id = f"s{index}"
        nodes.append({"id": node_id, "name": f"{code} {title}", "type": "Chapter", "uid": f"u-{code}"})
        edges.append({"source": "ch6", "target": node_id, "relationship_name": "包含"})
    return {"nodes": nodes, "edges": edges}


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


class ChapterSummaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_summary_builds_six_sections(self):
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


if __name__ == "__main__":
    unittest.main()

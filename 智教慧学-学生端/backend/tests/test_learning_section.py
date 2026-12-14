"""小节级证据诊断：前置能力提取、状态口径与只读编排。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.schemas.learning_chapter import ChapterEvidence, ChapterSectionProgress
from app.schemas.learning_section import DiagnoseSectionRequest, SectionRecentError, SectionSource
from app.services.learning_capabilities import capability_for_section
from app.services.learning_section_service import (
    LearningSectionService,
    _error_payload,
    build_tutoring,
    prerequisite_specs,
    prerequisites_with_mastery,
)
from app.services.learning_target_service import build_index


def _graph():
    nodes = [
        {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
        {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
        {"id": "s61", "name": "6.1 图的定义与基本术语", "type": "Chapter", "uid": "u-6.1"},
        {"id": "s62", "name": "6.2 图的存储结构", "type": "Chapter", "uid": "u-6.2"},
        {"id": "s21", "name": "2.1 线性表的定义与基本运算", "type": "Chapter", "uid": "u-2.1"},
        {"id": "degree", "name": "图的度", "type": "DataStructure", "uid": "u-degree"},
        {"id": "linear", "name": "线性表", "type": "DataStructure", "uid": "u-linear"},
    ]
    edges = [
        {"source": "root", "target": "ch6", "relationship_name": "包含"},
        {"source": "root", "target": "s21", "relationship_name": "包含"},
        {"source": "ch6", "target": "s61", "relationship_name": "包含"},
        {"source": "ch6", "target": "s62", "relationship_name": "包含"},
        {"source": "s61", "target": "degree", "relationship_name": "包含"},
        {"source": "s21", "target": "linear", "relationship_name": "包含"},
        {"source": "linear", "target": "degree", "relationship_name": "依赖",
         "layer": "fact", "review_status": "reviewed", "confidence": "high",
         "evidence_text": "理解图的度需要先掌握线性表的基本概念",
         "description": "理解图的度需要先掌握线性表的基本概念"},
    ]
    return {"nodes": nodes, "edges": edges}


def _evidence(**overrides):
    values = dict(mastery_degree=0, answered=0, correct=0, wrong_count=0, open_stuck=0,
                  active_mistakes=0, review_total=0, review_due=0, plan_pending=0,
                  runs_completed=0, runs_active=0)
    values.update(overrides)
    return ChapterEvidence(**values)


class SectionPrerequisiteTests(unittest.TestCase):
    def setUp(self):
        self.graph = _graph()
        self.index = build_index(self.graph)
        self.section = self.index.sections["6.1 图的定义与基本术语"]

    def test_extracts_dependency_edges_into_section(self):
        specs = prerequisite_specs(self.graph, self.index, self.section)
        self.assertEqual([spec["node_name"] for spec in specs], ["线性表"])
        self.assertEqual(specs[0]["node_uid"], "u-linear")
        self.assertIn("线性表", specs[0]["relation"])

    def test_mastery_status_is_separate_from_mastery_score(self):
        specs = prerequisite_specs(self.graph, self.index, self.section)
        rows = prerequisites_with_mastery(specs, {"线性表": (4.2, 5)})
        self.assertEqual(rows[0].status, "mastered")
        rows = prerequisites_with_mastery(specs, {"线性表": (0, 0)})
        self.assertEqual(rows[0].status, "unseen")
        rows = prerequisites_with_mastery(specs, {"线性表": (1.5, 2)})
        self.assertEqual(rows[0].status, "weak")


    def test_premise_relation_is_included(self):
        graph = _graph()
        graph["nodes"].append({"id": "array", "name": "数组", "type": "DataStructure", "uid": "u-array"})
        graph["edges"].append({
            "source": "array", "target": "degree", "relationship_name": "前提",
            "layer": "fact", "review_status": "reviewed", "confidence": "high",
            "evidence_text": "数组是理解图存储的前提",
        })
        specs = prerequisite_specs(graph, build_index(graph), self.section)
        self.assertIn("数组", [spec["node_name"] for spec in specs])

    def test_untrusted_edges_are_excluded(self):
        graph = _graph()
        graph["edges"][-1].pop("evidence_text")
        graph["edges"].append({
            "source": "degree", "target": "s61", "relationship_name": "依赖",
            "layer": "pedagogy", "review_status": "reviewed",
            "evidence_text": "教学提示不应进入硬先修",
        })
        specs = prerequisite_specs(graph, build_index(graph), self.section)
        self.assertEqual(specs, [])

    def test_uid_first_mastery_wins_over_name(self):
        specs = prerequisite_specs(self.graph, self.index, self.section)
        rows = prerequisites_with_mastery(specs, {
            "uid:u-linear": {"degree": 1.2, "answered": 2, "status": "weak"},
            "name:线性表": {"degree": 4.9, "answered": 9, "status": "mastered"},
        })
        self.assertEqual(rows[0].status, "weak")

    def test_ambiguous_mastery_is_explicit(self):
        specs = prerequisite_specs(self.graph, self.index, self.section)
        rows = prerequisites_with_mastery(specs, {
            "name:线性表": {"status": "ambiguous", "candidates": [{"node_uid": "a"}, {"node_uid": "b"}]},
        })
        self.assertEqual(rows[0].status, "ambiguous")
        self.assertEqual(rows[0].mastery_degree, 0)


class SectionTutoringTests(unittest.TestCase):
    def setUp(self):
        self.capability = capability_for_section("6.1 图的定义与基本术语")
        self.source = SectionSource(kind="textbook_chunk", id="63", title="6.1 教材", excerpt="教材片段")

    def test_no_evidence_recommends_start(self):
        tutoring = build_tutoring(
            capability=self.capability, evidence=_evidence(),
            progress=ChapterSectionProgress(), recent_errors=[], prerequisites=[],
            textbooks=[self.source], latest=None,
        )
        self.assertEqual(tutoring.next_action, "start_task")
        self.assertEqual(tutoring.sources[0].kind, "textbook_chunk")

    def test_personal_material_is_kept_as_controlled_source(self):
        personal = SectionSource(
            kind="personal_material", id="p1", title="我的资料 · 课堂笔记.md",
            excerpt="图的度等于边数的两倍。",
        )
        tutoring = build_tutoring(
            capability=self.capability, evidence=_evidence(),
            progress=ChapterSectionProgress(), recent_errors=[], prerequisites=[],
            textbooks=[self.source], latest=None, personal=[personal],
        )
        self.assertEqual([source.kind for source in tutoring.sources],
                         ["textbook_chunk", "personal_material"])

    def test_ambiguous_prerequisite_is_flagged_not_weak(self):
        from app.schemas.learning_section import SectionPrerequisite

        tutoring = build_tutoring(
            capability=self.capability, evidence=_evidence(),
            progress=ChapterSectionProgress(), recent_errors=[],
            prerequisites=[SectionPrerequisite(node_name="队列", status="ambiguous")],
            textbooks=[self.source], latest=None,
        )
        self.assertIn("前置身份待核对", tutoring.summary)
        self.assertNotIn("前置能力还需补", tutoring.summary)

    def test_error_recommends_rule_review_and_keeps_source(self):
        error = SectionRecentError(
            attempt_id="a1", activity_id="act1", mode="independent_check",
            question_description="图的度", student_answer="B", correct_answer="A",
            explanation="度数等于边数的两倍", method="无向图度数和=2E",
        )
        tutoring = build_tutoring(
            capability=self.capability, evidence=_evidence(answered=1, wrong_count=1),
            progress=ChapterSectionProgress(status="in_progress"), recent_errors=[error],
            prerequisites=[], textbooks=[self.source], latest=None,
        )
        self.assertEqual(tutoring.next_action, "review_rule")
        self.assertEqual(tutoring.rule_explanation, "度数等于边数的两倍")


class SectionDiagnosisServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_unknown_section_is_rejected_without_writes(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        with patch("app.services.learning_section_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_section_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)):
            result = await LearningSectionService().diagnose(
                None, 1, DiagnoseSectionRequest(course_id=1, section_uid="missing")
            )
        self.assertEqual(result.status, "rejected")

    async def test_diagnose_builds_readonly_payload(self):
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
        counts = {
            "textbook_chunks": 2, "textbook_total": 2, "bank_questions": 2, "bank_total": 2,
            "practice_questions": 1, "practice_total": 1,
        }
        source = SectionSource(kind="textbook_chunk", id="63", title="6.1 教材", excerpt="教材片段")
        personal = SectionSource(kind="personal_material", id="p1", title="我的资料 · 笔记.md", excerpt="图的度等于边数的两倍。")
        with patch("app.services.learning_section_service.load_scope",
                   new=AsyncMock(return_value=(course, _graph(), {}))), \
             patch("app.services.learning_section_service.LearningRunService._course",
                   new=AsyncMock(return_value=course)), \
             patch("app.services.learning_section_service.LearningTargetService._counts",
                   new=AsyncMock(return_value=counts)), \
             patch("app.services.learning_section_service._load_runs",
                   new=AsyncMock(return_value={})), \
             patch("app.services.learning_section_service._evidence",
                   new=AsyncMock(return_value=(_evidence(), 2.0))), \
             patch("app.services.learning_section_service._attempt_rows",
                   new=AsyncMock(return_value=[])), \
             patch("app.services.learning_section_service._stuck_points",
                   new=AsyncMock(return_value=[])), \
             patch("app.services.learning_section_service._mistake_patterns",
                   new=AsyncMock(return_value=[])), \
             patch("app.services.learning_section_service._mastery_for",
                   new=AsyncMock(return_value={})), \
             patch("app.services.learning_section_service._textbook_sources",
                   new=AsyncMock(return_value=[source])), \
             patch("app.services.learning_section_service._personal_sources",
                   new=AsyncMock(return_value=[personal])):
            result = await LearningSectionService().diagnose(
                None, 1, DiagnoseSectionRequest(course_id=1, section_uid="u-6.1")
            )
        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.section_name, "6.1 图的定义与基本术语")
        self.assertTrue(result.readiness.can_verify)
        self.assertEqual(result.tutoring.next_action, "start_task")
        self.assertEqual([row.node_name for row in result.prerequisites], ["线性表"])
        self.assertEqual([row.kind for row in result.tutoring.sources],
                         ["textbook_chunk", "personal_material"])


class SectionErrorPayloadTests(unittest.TestCase):
    def test_error_payload_keeps_answer_and_rule_source(self):
        attempt = SimpleNamespace(id="a1", answer="B", assisted=False, submitted_at=None)
        activity = SimpleNamespace(id="act1", mode="independent_check")
        resource = SimpleNamespace(id="r1", content={
            "question_description": "无向图度数和", "question_options": ["A. E", "B. 2E"],
            "question_answer": "B", "question_explanation": "度数和=2E", "hint": "每条边贡献 2 度",
            "source": {"kind": "rule"},
        })
        payload = _error_payload(attempt, activity, resource)
        self.assertEqual(payload.student_answer, "B")
        self.assertEqual(payload.correct_answer, "B")
        self.assertEqual(payload.source["kind"], "rule")


if __name__ == "__main__":
    unittest.main()

"""学生主动核验：未见短题、提示不计独立通过、版本变化与调整草案。"""
from __future__ import annotations

import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.ability_mastery import StudentAbilityMastery
from app.models.learning_process_event import LearningProcessEvent
from app.models.learning_route_verification import LearningRouteVerification
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep
from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus,
    EvidenceFlags,
    SectionEvidence,
    SectionRecommendation,
    SectionStatus,
    StudyCategoryCounts,
)
from app.schemas.learning_route_verification import (
    RouteVerificationHintRequest,
    RouteVerificationIssueRequest,
    RouteVerificationSubmitRequest,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_course_status_service import (
    CourseContext,
    build_course_status,
)
from app.services.learning_route_verification import LearningRouteVerificationService
from app.services.learning_target_service import build_index
from app.services.teaching_runtime.p4 import course_checkpoints

COURSE = SimpleNamespace(course_id=10, course_name="数据结构", kg_id=20)
CAPTURED = datetime(2026, 12, 3, 8, 0, 0)


def _graph():
    return {
        "nodes": [
            {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
            {"id": "ch3", "name": "第3章 栈和队列", "type": "Chapter", "uid": "u-3"},
            {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
            {"id": "ch8", "name": "第8章 排序", "type": "Chapter", "uid": "u-8"},
            {"id": "s33", "name": "3.3 循环队列", "type": "Chapter", "uid": "u-3.3"},
            {"id": "s63", "name": "6.3 图的遍历", "type": "Chapter", "uid": "u-6.3"},
            {"id": "s83", "name": "8.3 快速排序", "type": "Chapter", "uid": "u-8.3"},
        ],
        "edges": [
            {"source": "root", "target": "ch3", "relationship_name": "包含"},
            {"source": "root", "target": "ch6", "relationship_name": "包含"},
            {"source": "root", "target": "ch8", "relationship_name": "包含"},
            {"source": "ch3", "target": "s33", "relationship_name": "包含"},
            {"source": "ch6", "target": "s63", "relationship_name": "包含"},
            {"source": "ch8", "target": "s83", "relationship_name": "包含"},
        ],
    }


def _context():
    sections = []
    for uid, name, chapter_uid, chapter_name, capability in (
        ("u-3.3", "3.3 循环队列", "u-3", "第3章 栈和队列", "section.3.3"),
        ("u-6.3", "6.3 图的遍历", "u-6", "第6章 图", "section.6.3"),
        ("u-8.3", "8.3 快速排序", "u-8", "第8章 排序", "section.8.3"),
    ):
        sections.append(SectionStatus(
            section_uid=uid, section_name=name, chapter_uid=chapter_uid, chapter_name=chapter_name,
            capability_id=capability,
            readiness=TargetReadiness(
                can_study=True, can_practice=True, can_verify=True,
                textbook_chunks=1, bank_questions=1, practice_questions=1,
            ),
            status="unevaluated",
            flags=EvidenceFlags(missing_records=True),
            evidence=SectionEvidence(),
            progress=ChapterSectionProgress(),
            recommendation=SectionRecommendation(
                action="start", stage="new", reason_code="not_started",
                reason_text="尚无记录。", priority=0, estimated_minutes=20, can_verify=True,
            ),
        ))
    chapters = [
        ChapterStatus(
            chapter_uid="u-3", chapter_name="第3章 栈和队列",
            progress=ChapterProgress(total=1, not_started=1),
            counts=StudyCategoryCounts(total=1, unevaluated=1),
            sections=[sections[0]], recommended_section_uid="u-3.3",
        ),
        ChapterStatus(
            chapter_uid="u-6", chapter_name="第6章 图",
            progress=ChapterProgress(total=1, not_started=1),
            counts=StudyCategoryCounts(total=1, unevaluated=1),
            sections=[sections[1]], recommended_section_uid="u-6.3",
        ),
        ChapterStatus(
            chapter_uid="u-8", chapter_name="第8章 排序",
            progress=ChapterProgress(total=1, not_started=1),
            counts=StudyCategoryCounts(total=1, unevaluated=1),
            sections=[sections[2]], recommended_section_uid="u-8.3",
        ),
    ]
    status = build_course_status(COURSE, chapters, CAPTURED, 30)
    return CourseContext(
        course=COURSE, index=build_index(_graph()), status=status,
        section_map={
            "u-3.3": (chapters[0], sections[0]),
            "u-6.3": (chapters[1], sections[1]),
            "u-8.3": (chapters[2], sections[2]),
        },
        chapter_map={"u-3": chapters[0], "u-6": chapters[1], "u-8": chapters[2]},
    )


class RouteVerificationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.db = self.sessions()
        self.addAsyncCleanup(self.db.close)
        self.db.add_all([
            Student(stu_id=101, stu_name="核验甲"),
            Student(stu_id=102, stu_name="核验乙"),
            KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                    status="completed", is_public=True),
            Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
        ])
        await self.db.flush()
        self.plan = LearningStudyPlan(
            stu_id=101, course_id=10, kg_id=20, status="active", plan_version=1,
            goal_text="先补队列再学 BFS", weekly_minutes=120,
            summary="fixture", rationale="fixture", evidence_version="v1",
            evidence_captured_at=CAPTURED,
        )
        self.db.add(self.plan)
        await self.db.flush()
        self.db.add_all([
            LearningStudyPlanStep(
                plan_id=self.plan.id, position=1, chapter_uid="u-3",
                chapter_name="第3章 栈和队列", section_uid="u-3.3",
                section_name="3.3 循环队列", capability_id="section.3.3",
                action="review", stage="weak", reason_code="weak",
                reason_text="循环队列边界仍需核验。", estimated_minutes=20,
            ),
            LearningStudyPlanStep(
                plan_id=self.plan.id, position=2, chapter_uid="u-6",
                chapter_name="第6章 图", section_uid="u-6.3",
                section_name="6.3 图的遍历", capability_id="section.6.3",
                action="review", stage="weak", reason_code="weak",
                reason_text="BFS 访问顺序仍需核验。", estimated_minutes=20,
            ),
            LearningStudyPlanStep(
                plan_id=self.plan.id, position=3, chapter_uid="u-8",
                chapter_name="第8章 排序", section_uid="u-8.3",
                section_name="8.3 快速排序", capability_id="section.8.3",
                action="review", stage="weak", reason_code="weak",
                reason_text="快排划分仍需核验。", estimated_minutes=20,
            ),
        ])
        await self.db.commit()
        self.steps = (await self.db.execute(select(LearningStudyPlanStep).where(
            LearningStudyPlanStep.plan_id == self.plan.id,
        ).order_by(LearningStudyPlanStep.position))).scalars().all()
        self.context = _context()
        self.patches = [
            patch("app.services.learning_course_status_service._load_context",
                  new=AsyncMock(return_value=self.context)),
            patch("app.services.learning_run_service.LearningRunService._course",
                  new=AsyncMock(return_value=COURSE)),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    async def issue(self, step_id=None, request_id="rv-1"):
        return await LearningRouteVerificationService().issue(
            self.db, 101, self.plan.id,
            RouteVerificationIssueRequest(request_id=request_id, step_id=step_id or self.steps[1].id),
        )

    async def correct_answer(self, verification_id: str) -> str:
        row = await self.db.get(LearningRouteVerification, verification_id)
        question = course_checkpoints.RuleQuestion.model_validate(row.question)
        return question.key.split(",")[0] if not question.choices else question.key

    async def test_issue_returns_unseen_question_and_hides_answer(self):
        question = await self.issue()
        self.assertEqual(question.plan_id, self.plan.id)
        self.assertTrue(question.prompt)
        self.assertNotIn("answer", question.model_dump())
        row = await self.db.get(LearningRouteVerification, question.verification_id)
        self.assertEqual(row.status, "open")
        self.assertEqual(row.question_shape, course_checkpoints.RuleQuestion.model_validate(
            row.question).shape)

    async def test_non_pilot_section_can_issue_question(self):
        question = await self.issue(step_id=self.steps[2].id, request_id="rv-quick")
        self.assertEqual(question.section_uid, "u-8.3")
        self.assertTrue(question.prompt)
        self.assertNotEqual(question.completion_standard, "")

    def test_every_registered_course_topic_has_rule_question(self):
        topics = course_checkpoints.course_registry()[0]
        keys = [
            key for key in topics
            if key.startswith(("section:", "method:"))
            or key in ("bfs", "quick_partition")
        ]
        for key in keys:
            with self.subTest(topic=key):
                self.assertIsNotNone(
                    course_checkpoints.select_question(key, "", "probe", set()), key,
                )

    async def test_hint_marks_assisted_even_when_answer_is_correct(self):
        question = await self.issue()
        hint = await LearningRouteVerificationService().hint(
            self.db, 101, self.plan.id, question.verification_id,
            RouteVerificationHintRequest(request_id="hint-1"),
        )
        self.assertTrue(hint.hint)
        result = await LearningRouteVerificationService().submit(
            self.db, 101, self.plan.id, question.verification_id,
            RouteVerificationSubmitRequest(
                request_id="submit-hint", answer=await self.correct_answer(question.verification_id),
            ),
        )
        self.assertEqual(result.status, "assisted")
        self.assertFalse(result.independent)
        self.assertFalse(result.meets_original_standard)

    async def test_two_independent_forms_generate_draft_and_one_pass_does_not(self):
        first = await self.issue(request_id="rv-form-1")
        first_result = await LearningRouteVerificationService().submit(
            self.db, 101, self.plan.id, first.verification_id,
            RouteVerificationSubmitRequest(
                request_id="submit-form-1", answer=await self.correct_answer(first.verification_id),
            ),
        )
        self.assertEqual(first_result.status, "passed")
        self.assertFalse(first_result.meets_original_standard)
        self.assertIsNone(first_result.adjustment)
        second = await self.issue(request_id="rv-form-2")
        self.assertNotEqual(first.verification_id, second.verification_id)
        second_result = await LearningRouteVerificationService().submit(
            self.db, 101, self.plan.id, second.verification_id,
            RouteVerificationSubmitRequest(
                request_id="submit-form-2", answer=await self.correct_answer(second.verification_id),
            ),
        )
        self.assertEqual(second_result.status, "passed")
        self.assertTrue(second_result.meets_original_standard)
        self.assertIsNotNone(second_result.adjustment)
        draft_steps = second_result.adjustment.steps
        self.assertEqual({item.section_uid for item in draft_steps}, {"u-3.3", "u-8.3"})

    async def test_method_step_transfer_ability_write(self):
        from app.services.learning_route_verification import LearningRouteVerificationService
        question = await self.issue(request_id="rv-method-transfer")
        answer = await self.correct_answer(question.verification_id)
        plan_read = SimpleNamespace(steps=[SimpleNamespace(id=self.steps[1].id, method="bfs")])
        with patch.object(LearningRouteVerificationService, "_plan_step_read",
                          new=AsyncMock(return_value=plan_read)):
            result = await LearningRouteVerificationService().submit(
                self.db, 101, self.plan.id, question.verification_id,
                RouteVerificationSubmitRequest(request_id="submit-method-transfer", answer=answer),
            )
        self.assertEqual(result.status, "passed")
        rows = (await self.db.execute(select(StudentAbilityMastery).where(
            StudentAbilityMastery.stu_id == 101,
            StudentAbilityMastery.dimension == "transfer",
        ))).scalars().all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].independent_count, 1)
        self.assertEqual(rows[0].status, "just_learned")

    async def test_duplicate_submit_returns_same_result_without_second_write(self):
        question = await self.issue(request_id="rv-repeat")
        answer = await self.correct_answer(question.verification_id)
        first = await LearningRouteVerificationService().submit(
            self.db, 101, self.plan.id, question.verification_id,
            RouteVerificationSubmitRequest(request_id="submit-repeat", answer=answer),
        )
        second = await LearningRouteVerificationService().submit(
            self.db, 101, self.plan.id, question.verification_id,
            RouteVerificationSubmitRequest(request_id="submit-repeat", answer=answer),
        )
        self.assertEqual(first.status, second.status)
        self.assertEqual(first.evidence_ref, second.evidence_ref)

    async def test_route_version_change_marks_stale(self):
        question = await self.issue(request_id="rv-stale")
        self.plan.plan_version = 2
        await self.db.commit()
        with self.assertRaises(HTTPException) as raised:
            await LearningRouteVerificationService().submit(
                self.db, 101, self.plan.id, question.verification_id,
                RouteVerificationSubmitRequest(request_id="submit-stale", answer="A"),
            )
        self.assertEqual(raised.exception.status_code, 409)
        row = await self.db.get(LearningRouteVerification, question.verification_id)
        self.assertEqual(row.status, "stale")

    async def test_cross_account_and_exit_keep_original_route(self):
        question = await self.issue(request_id="rv-scope")
        with self.assertRaises(HTTPException) as raised:
            await LearningRouteVerificationService().submit(
                self.db, 102, self.plan.id, question.verification_id,
                RouteVerificationSubmitRequest(request_id="submit-other", answer="A"),
            )
        self.assertEqual(raised.exception.status_code, 404)
        exited = await LearningRouteVerificationService().submit(
            self.db, 101, self.plan.id, question.verification_id,
            RouteVerificationSubmitRequest(request_id="submit-exit", exited=True),
        )
        self.assertEqual(exited.status, "exited")
        self.assertIsNone(exited.adjustment)


if __name__ == "__main__":
    unittest.main()

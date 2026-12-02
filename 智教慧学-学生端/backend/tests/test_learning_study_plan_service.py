"""学习路线持久化：草案、确认版本、当前路线与账号隔离。

测试用同步 SQLite 适配异步会话接口，不引入额外数据库依赖；学习证据上下文用
纯函数构造，避免连接 PostgreSQL。
"""
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models.study_plan import LearningStudyPlan
import app.models  # noqa: F401  注册全部表
from app.schemas.learning_chapter import ChapterProgress, ChapterSectionProgress
from app.schemas.learning_course_status import (
    ChapterStatus, CourseStatus, CourseStatusLearner, EvidenceFlags,
    NavigationRequest, SectionEvidence, SectionRecommendation, SectionStatus,
    StudyCategoryCounts, StudyPlanDraftRequest,
)
from app.schemas.learning_target import TargetReadiness
from app.services.learning_course_status_service import (
    CourseContext, LearningCourseStatusService, LearningStudyPlanService,
    build_course_status, split_week_steps,
)
from app.services.learning_target_service import build_index
from fastapi import HTTPException


COURSE = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=6)
CAPTURED = datetime(2026, 11, 16, 8, 0, 0)


def _graph():
    return {
        "nodes": [
            {"id": "root", "name": "数据结构", "type": "Chapter", "uid": "u-root"},
            {"id": "ch6", "name": "第6章 图", "type": "Chapter", "uid": "u-6"},
            {"id": "s63", "name": "6.3 图的遍历", "type": "Chapter", "uid": "u-6.3"},
        ],
        "edges": [
            {"source": "root", "target": "ch6", "relationship_name": "包含"},
            {"source": "ch6", "target": "s63", "relationship_name": "包含"},
        ],
    }


def _context(status_text="unevaluated", primary_key="u-6.3", progress=None):
    progress = progress or ChapterSectionProgress()
    section = SectionStatus(
        section_uid=primary_key, section_name="6.3 图的遍历",
        chapter_uid="u-6", chapter_name="第6章 图", capability_id="section.6.3",
        readiness=TargetReadiness(
            can_study=True, can_practice=True, can_verify=True,
            textbook_chunks=1, bank_questions=1, practice_questions=1,
        ),
        status=status_text,
        flags=EvidenceFlags(
            missing_records=status_text == "unevaluated",
            in_progress=progress.status == "in_progress",
        ),
        evidence=SectionEvidence(),
        progress=progress,
        recommendation=SectionRecommendation(
            action="continue" if progress.status == "in_progress" else "start",
            stage="continue" if progress.status == "in_progress" else "new",
            reason_code="continue_active" if progress.status == "in_progress" else "not_started",
            reason_text="已有进行中的任务。" if progress.status == "in_progress" else "尚无记录。",
            priority=0, estimated_minutes=20, can_verify=True,
        ),
    )
    chapter = ChapterStatus(
        chapter_uid="u-6", chapter_name="第6章 图",
        progress=ChapterProgress(total=1, not_started=1),
        counts=StudyCategoryCounts(total=1, unevaluated=1),
        sections=[section], recommended_section_uid=primary_key,
    )
    status = build_course_status(COURSE, [chapter], CAPTURED, 30)
    return CourseContext(
        course=COURSE, index=build_index(_graph()), status=status,
        section_map={primary_key: (chapter, section)}, chapter_map={"u-6": chapter},
    )


class SessionAdapter:
    """把同步 SQLAlchemy Session 包成服务需要的异步接口。"""

    def __init__(self, session: Session):
        self.session = session

    async def execute(self, statement):
        return self.session.execute(statement)

    async def scalar(self, statement):
        return self.session.execute(statement).scalar()

    async def scalars(self, statement):
        return self.session.execute(statement).scalars()

    def add(self, instance):
        self.session.add(instance)

    async def flush(self):
        self.session.flush()

    async def commit(self):
        self.session.commit()

    async def refresh(self, instance):
        self.session.refresh(instance)


class StudyPlanServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.db = SessionAdapter(self.session)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    async def _draft(self, student=1, weekly=120):
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            return await LearningStudyPlanService().draft(
                self.db, student, StudyPlanDraftRequest(course_id=1, weekly_minutes=weekly),
            )

    async def _current(self, student=1):
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())), \
             patch("app.services.learning_run_service.LearningRunService._course",
                   new=AsyncMock(return_value=COURSE)):
            return await LearningStudyPlanService().current(self.db, student, 1)

    async def test_draft_persists_steps_and_supersedes_previous_draft(self):
        first = await self._draft()
        self.assertGreater(first.plan_id, 0)
        self.assertEqual(first.status, "draft")
        self.assertEqual(len(first.steps), 1)
        self.assertGreater(first.steps[0].id, 0)
        self.assertEqual(first.steps[0].section_uid, "u-6.3")
        self.assertIn("本周建议先推进 1 步", first.summary)
        second = await self._draft()
        self.assertNotEqual(second.plan_id, first.plan_id)
        rows = self.session.query(LearningStudyPlan).order_by(LearningStudyPlan.id).all()
        self.assertEqual([row.status for row in rows], ["superseded", "draft"])
        current = await self._current()
        self.assertIsNone(current.current)
        self.assertEqual(current.draft.plan_id, second.plan_id)

    async def test_confirm_activates_and_versions_plan(self):
        draft = await self._draft()
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            active = await LearningStudyPlanService().confirm(self.db, 1, draft.plan_id)
        self.assertEqual(active.status, "active")
        self.assertEqual(active.plan_version, 1)
        current = await self._current()
        self.assertEqual(current.current.plan_id, draft.plan_id)
        self.assertIsNone(current.draft)
        # 同版本重复确认幂等
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            again = await LearningStudyPlanService().confirm(self.db, 1, draft.plan_id)
        self.assertEqual(again.plan_version, 1)
        # 新草案确认后旧 active 转 superseded，版本递增
        newer = await self._draft()
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            second = await LearningStudyPlanService().confirm(self.db, 1, newer.plan_id)
        self.assertEqual(second.status, "active")
        self.assertEqual(second.plan_version, 2)
        statuses = {row.id: row.status for row in self.session.query(LearningStudyPlan).all()}
        self.assertEqual(statuses[draft.plan_id], "superseded")
        self.assertEqual(statuses[newer.plan_id], "active")

    async def test_other_student_cannot_read_or_confirm(self):
        draft = await self._draft(student=1)
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            with self.assertRaises(HTTPException) as read_error:
                await LearningStudyPlanService().read(self.db, 2, draft.plan_id)
            with self.assertRaises(HTTPException) as confirm_error:
                await LearningStudyPlanService().confirm(self.db, 2, draft.plan_id)
        self.assertEqual(read_error.exception.status_code, 404)
        self.assertEqual(confirm_error.exception.status_code, 404)

    async def test_archive_draft_keeps_active(self):
        draft = await self._draft()
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            archived = await LearningStudyPlanService().archive(self.db, 1, draft.plan_id)
        self.assertEqual(archived.status, "archived")
        current = await self._current()
        self.assertIsNone(current.current)
        self.assertIsNone(current.draft)

    async def test_draft_request_id_is_idempotent(self):
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            first = await LearningStudyPlanService().draft(
                self.db, 1,
                StudyPlanDraftRequest(course_id=1, request_id="retry-1"),
            )
            second = await LearningStudyPlanService().draft(
                self.db, 1,
                StudyPlanDraftRequest(course_id=1, request_id="retry-1"),
            )
        self.assertEqual(first.plan_id, second.plan_id)
        self.assertEqual(self.session.query(LearningStudyPlan).count(), 1)

    async def test_history_diff_and_end_active_plan(self):
        draft = await self._draft()
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            await LearningStudyPlanService().confirm(self.db, 1, draft.plan_id)
        newer = await self._draft()
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            await LearningStudyPlanService().confirm(self.db, 1, newer.plan_id)
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())), \
             patch("app.services.learning_run_service.LearningRunService._course",
                   new=AsyncMock(return_value=COURSE)):
            history = await LearningStudyPlanService().history(self.db, 1, 1)
        self.assertEqual(history.status, "resolved")
        self.assertEqual([item.plan_version for item in history.items], [2, 1])
        self.assertEqual(history.items[0].status, "active")
        self.assertEqual(history.items[1].status, "superseded")
        self.assertEqual(history.items[0].diff.summary, "与上一版本步骤一致")
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            ended = await LearningStudyPlanService().end(self.db, 1, newer.plan_id)
        self.assertEqual(ended.status, "ended")
        self.assertIsNotNone(ended.ended_at)
        current = await self._current()
        self.assertIsNone(current.current)
        self.assertIsNone(current.draft)
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())), \
             patch("app.services.learning_run_service.LearningRunService._course",
                   new=AsyncMock(return_value=COURSE)):
            after = await LearningStudyPlanService().history(self.db, 1, 1)
        self.assertEqual(after.items[0].status, "ended")


class NavigationServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_section_navigation_returns_target_and_sections(self):
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            result = await LearningCourseStatusService().navigation(
                None, 1, NavigationRequest(course_id=1, section_uid="u-6.3"),
            )
        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.section.section_uid, "u-6.3")
        self.assertEqual(result.target.section_uid, "u-6.3")
        self.assertEqual(result.target.capability_id, "section.6.3")
        self.assertIn("6.3 图的遍历", result.target.goal_text)
        self.assertEqual(len(result.chapter_sections), 1)
        self.assertIsNone(result.existing_run)

    async def test_chapter_navigation_needs_selection_without_auto_start(self):
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            result = await LearningCourseStatusService().navigation(
                None, 1, NavigationRequest(course_id=1, chapter_uid="u-6"),
            )
        self.assertEqual(result.status, "needs_selection")
        self.assertIsNone(result.target)
        self.assertEqual(result.chapter_uid, "u-6")
        self.assertEqual(len(result.chapter_sections), 1)
        self.assertIn("选择小节", result.message)

    async def test_in_progress_section_returns_existing_run(self):
        progress = ChapterSectionProgress(
            status="in_progress", verification_status="not_started",
            run_id="run-63", run_status="active",
        )
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context("in_progress", progress=progress))):
            result = await LearningCourseStatusService().navigation(
                None, 1, NavigationRequest(course_id=1, section_uid="u-6.3"),
            )
        self.assertEqual(result.existing_run.id, "run-63")
        self.assertEqual(result.target.action, "continue")

    async def test_invalid_section_or_capability_is_rejected(self):
        with patch("app.services.learning_course_status_service._load_context",
                   new=AsyncMock(return_value=_context())):
            with self.assertRaises(HTTPException) as missing:
                await LearningCourseStatusService().navigation(
                    None, 1, NavigationRequest(course_id=1, section_uid="u-missing"),
                )
            with self.assertRaises(HTTPException) as mismatch:
                await LearningCourseStatusService().navigation(
                    None, 1, NavigationRequest(
                        course_id=1, section_uid="u-6.3", capability_id="section.other",
                    ),
                )
        self.assertEqual(missing.exception.status_code, 409)
        self.assertEqual(mismatch.exception.status_code, 409)


class SplitWeekStepsTest(unittest.TestCase):
    """本周建议最多 5 步，且不超过每周分钟预算。"""

    def test_caps_steps_and_respects_budget(self):
        steps = [SimpleNamespace(estimated_minutes=20, position=i) for i in range(1, 9)]
        this_week, later = split_week_steps(steps, weekly_minutes=120)
        self.assertEqual(len(this_week), 5)
        self.assertEqual(len(later), 3)
        self.assertEqual(sum(step.estimated_minutes for step in this_week), 100)

    def test_budget_stops_before_cap(self):
        steps = [SimpleNamespace(estimated_minutes=40, position=i) for i in range(1, 5)]
        this_week, later = split_week_steps(steps, weekly_minutes=100)
        self.assertEqual([step.position for step in this_week], [1, 2])
        self.assertEqual([step.position for step in later], [3, 4])


if __name__ == "__main__":
    unittest.main()

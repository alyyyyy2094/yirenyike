"""策略尝试、记忆生命周期和偏好默认档。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, Student
from app.models.consolidation import ReviewGradeLog
from app.schemas.learning_insight_out import (StrategyAttemptList, StrategyAttribution,
                                               StrategyLongTermAttribution)
from app.models.learning_run import LearningAttempt, LearningRun, LearningStrategyAttempt
from app.services.consolidation_service import PreferenceService
from app.services.learning_run_service import now
from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
from app.services.learning_strategy_attempts import LearningStrategyAttemptService
from app.services.teaching_runtime.p4.state import TeachingStrategyAttempt


class PersonalizationLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="个性化甲"),
                Course(course_id=10, course_name="数据结构", kg_id=None, is_public=True),
            ])
            await db.commit()

    async def test_strategy_attempts_record_and_report(self):
        async with self.sessions() as db:
            service = LearningStrategyAttemptService()
            teaching = SimpleNamespace(section_uid="node-6.3", run_id="run-1")
            await service.record(db, 101, 10, teaching, TeachingStrategyAttempt(
                strategy="contrast", scaffold_level=1, hint_rung=1,
                outcome="independent_correct", evidence_ref="q1",
            ))
            await service.record(db, 101, 10, teaching, TeachingStrategyAttempt(
                strategy="contrast", scaffold_level=2, hint_rung=2,
                outcome="independent_incorrect", evidence_ref="q2",
            ))
            await db.commit()
            rows = await service.list(db, 101, 10)
            StrategyAttemptList.model_validate({"course_id": 10, "items": rows, "total": len(rows)})
            self.assertEqual(len(rows), 2)
            persisted = (await db.execute(select(LearningStrategyAttempt))).scalars().all()
            self.assertEqual({row.run_id for row in persisted}, {"run-1"})
            report = await service.report(db, 101, 10)
            StrategyAttribution.model_validate(report)
            self.assertEqual(report["sample_size"], 2)
            bucket = report["by_strategy"][0]
            self.assertEqual(bucket["strategy"], "contrast")
            self.assertEqual(bucket["independent_correct"], 1)
            self.assertEqual(bucket["incorrect"], 1)

    async def test_memory_node_lifecycle(self):
        async with self.sessions() as db:
            service = LearningMemoryLifecycleService()
            created = await service.create(
                db, 101, 10, node_type="fact", claim="BFS 入队时标记",
                confidence="medium",
            )
            self.assertEqual(created["status"], "active")
            replacement = await service.supersede(
                db, 101, created["id"], claim="BFS 入队时标记，出队只扩展", confidence="high",
            )
            self.assertEqual(replacement["supersedes_id"], created["id"])
            active = await service.list_nodes(db, 101, 10, status="active")
            self.assertEqual([item["id"] for item in active], [replacement["id"]])
            deleted = await service.delete(db, 101, replacement["id"])
            self.assertEqual(deleted["status"], "deleted")
            with self.assertRaises(LookupError):
                await service.delete(db, 102, replacement["id"])

    async def test_long_term_attribution_links_followups(self):
        from datetime import timedelta
        base = now() - timedelta(days=2)
        async with self.sessions() as db:
            db.add(LearningRun(
                id="run-1", stu_id=101, course_id=10, goal="BFS", scope="6.3",
                minutes=20, version=1, goal_version=1, status="active", phase="practice",
                kg_id=20, node_name="BFS", node_uid="node-1",
            ))
            db.add(LearningStrategyAttempt(
                stu_id=101, course_id=10, strategy="contrast",
                scaffold_level=1, hint_rung=1, outcome="independent_incorrect",
                evidence_ref="q0", created_at=base,
            ))
            db.add(LearningAttempt(
                id="attempt-1", stu_id=101, run_id="run-1", activity_id="act-1",
                resource_id="res-1", resource_version="v1", answer="A", correct=True,
                assisted=False, status="submitted", submitted_at=base + timedelta(days=1),
            ))
            db.add(ReviewGradeLog(
                stu_id=101, review_item_id=1, target_type="node", grade="good",
                course_id=10, created_at=base + timedelta(days=1),
            ))
            # 另一门课的流水和缺少课程字段的旧流水都不应进入本课程保持口径。
            db.add(ReviewGradeLog(
                stu_id=101, review_item_id=2, target_type="node", grade="forget",
                course_id=11, created_at=base + timedelta(days=1),
            ))
            db.add(ReviewGradeLog(
                stu_id=101, review_item_id=3, target_type="node", grade="forget",
                created_at=base + timedelta(days=1),
            ))
            await db.commit()
            service = LearningStrategyAttemptService()
            report = await service.long_term_report(db, 101, 10, window_days=7)
            StrategyLongTermAttribution.model_validate(report)
            self.assertEqual(report["sample_size"], 1)
            bucket = report["by_strategy"][0]
            self.assertEqual(bucket["followup_attempts"], 1)
            self.assertEqual(bucket["independent_followup_correct"], 1)
            self.assertEqual(bucket["followup_accuracy"], 1.0)
            self.assertEqual(bucket["retention_reviews"], 1)
            self.assertEqual(bucket["retention_rate"], 1.0)
            self.assertIn("不能解释为策略因果", report["note"])
            self.assertIn("旧复习日志无课程字段", report["note"])

    async def test_preference_defaults_include_teaching_fields(self):
        async with self.sessions() as db:
            pref = await PreferenceService().get(101, db)
            self.assertEqual(pref.answer_policy, "full")
            self.assertFalse(pref.examples_first)
            self.assertEqual(pref.pace, "normal")


if __name__ == "__main__":
    unittest.main()

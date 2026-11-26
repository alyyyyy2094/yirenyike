"""策略尝试、记忆生命周期和偏好默认档。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, Student
from app.services.consolidation_service import PreferenceService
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
            teaching = SimpleNamespace(section_uid="node-6.3")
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
            self.assertEqual(len(rows), 2)
            report = await service.report(db, 101, 10)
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

    async def test_preference_defaults_include_teaching_fields(self):
        async with self.sessions() as db:
            pref = await PreferenceService().get(101, db)
            self.assertEqual(pref.answer_policy, "full")
            self.assertFalse(pref.examples_first)
            self.assertEqual(pref.pace, "normal")


if __name__ == "__main__":
    unittest.main()

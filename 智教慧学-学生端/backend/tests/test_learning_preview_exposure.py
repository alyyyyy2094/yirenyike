# -*- coding: utf-8 -*-
"""A503：预览曝光只记录结构签名，并进入独立验证排除集合。"""
from __future__ import annotations

import unittest

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, KgGraph, Student
from app.models.learning_run import LearningPreviewExposure
from app.services.learning_general_resources import exposed_rule_variants
from app.services.learning_preview_exposure import (
    preview_signature,
    preview_variant_signatures,
    record_preview_exposure,
)


class PreviewExposureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="预览甲"),
                Student(stu_id=102, stu_name="预览乙"),
                KgGraph(id=20, graph_name="fixture", original_filename="fixture.txt",
                        status="completed", is_public=True),
                Course(course_id=10, course_name="数据结构", kg_id=20, is_public=True),
            ])
            await db.commit()

    async def test_preview_signature_is_recorded_once_and_excluded(self):
        async with self.sessions() as db:
            first = await record_preview_exposure(
                db, student=101, course_id=10, source_kind="discussion_preview",
                source_id="req-1", section_uid="node-6.3",
                variant_signature="rule:shape-1",
            )
            second = await record_preview_exposure(
                db, student=101, course_id=10, source_kind="discussion_preview",
                source_id="req-1", section_uid="node-6.3",
                variant_signature="rule:shape-1",
            )
            await db.commit()
            self.assertEqual(first.id, second.id)
            count = await db.scalar(select(func.count()).select_from(LearningPreviewExposure))
            self.assertEqual(count, 1)
        async with self.sessions() as db:
            self.assertEqual(await preview_variant_signatures(db, 101, 10), {"rule:shape-1"})
            self.assertEqual(await preview_variant_signatures(db, 102, 10), set())
            self.assertIn("rule:shape-1", await exposed_rule_variants(db, 101, 10))

    async def test_preview_signature_is_stable_and_does_not_store_text(self):
        one = preview_signature("同一条题面")
        two = preview_signature("同一条题面")
        self.assertEqual(one, two)
        self.assertTrue(one.startswith("preview:"))
        self.assertNotIn("同一条题面", one)

    async def test_archived_discussion_variant_is_read_from_exposure_ledger(self):
        async with self.sessions() as db:
            await record_preview_exposure(
                db, student=101, course_id=10, source_kind="discussion_preview",
                source_id="req-archived", variant_signature="preview:structure-1",
            )
            await db.commit()
        async with self.sessions() as db:
            self.assertIn("preview:structure-1", await exposed_rule_variants(db, 101, 10))
            self.assertEqual(await exposed_rule_variants(db, 102, 10), set())


if __name__ == "__main__":
    unittest.main()

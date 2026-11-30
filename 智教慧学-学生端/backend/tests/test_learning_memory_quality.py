"""学习记忆质量治理：结构审计、交叉核对、保留候选和安全清理。"""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, Student
from app.models.learning_run import LearningMemoryNode
from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
from app.services.learning_memory_quality import (
    LearningMemoryQualityService,
    audit_issues,
    cleanup_candidates,
    cross_checks,
    select_samples,
)


def _node(**overrides) -> SimpleNamespace:
    values = dict(
        id="mem-1", node_type="fact", claim="已在检查点独立通过", confidence="medium",
        status="active", anchor_level="checkpoint", section_uid="u-8.3",
        method="quick_partition", detail_key="quick_partition.full_trace",
        node_uid=None, evidence_refs=["attempt:1"], source_ref="attempt:1",
        created_at=datetime(2026, 11, 30, 10, 0),
        updated_at=datetime(2026, 11, 30, 10, 0), valid_to=None,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class LearningMemoryQualityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="质量甲"),
                Course(course_id=10, course_name="数据结构", kg_id=None, is_public=True),
            ])
            await db.commit()
        self.lifecycle = LearningMemoryLifecycleService()
        self.quality = LearningMemoryQualityService()

    def test_audit_issues_flags_structure_problems(self):
        rows = [
            _node(id="bad-key", detail_key="bad.key", claim="", evidence_refs=[]),
            _node(id="missing-section", section_uid=None),
            _node(id="missing-detail", detail_key=None, method="quick_partition"),
            _node(id="unknown-section", section_uid="u-other"),
        ]
        issues = audit_issues(rows, valid_sections={"u-8.3"})
        kinds = {item["kind"] for item in issues}
        self.assertIn("unregistered_detail_key", kinds)
        self.assertIn("missing_section_uid", kinds)
        self.assertIn("missing_detail_key", kinds)
        self.assertIn("unknown_section_uid", kinds)
        self.assertIn("empty_claim", kinds)
        # 同一坐标的两条 active fact 必须被单独识别。
        duplicate = audit_issues([
            _node(id="dup-1"), _node(id="dup-2"),
        ])
        self.assertIn("duplicate_active_fact", {item["kind"] for item in duplicate})

    def test_cleanup_candidates_keep_newest_and_purge_deleted(self):
        now = datetime(2026, 12, 1, 12, 0)
        rows = [
            _node(id="e-old", node_type="evidence", updated_at=now - timedelta(days=400)),
            _node(id="e-1", node_type="evidence", updated_at=now - timedelta(days=3)),
            _node(id="e-2", node_type="evidence", updated_at=now - timedelta(days=2)),
            _node(id="e-3", node_type="evidence", updated_at=now - timedelta(days=1)),
            _node(id="fact-old", updated_at=now - timedelta(days=400)),
            _node(id="deleted-old", node_type="evidence", status="deleted",
                  valid_to=now - timedelta(days=120)),
        ]
        result = cleanup_candidates(
            rows, now=now, evidence_retention_days=365,
            max_evidence_per_anchor=2, deleted_retention_days=90,
        )
        self.assertEqual(result["old_evidence"], 1)
        self.assertEqual(result["excess_evidence"], 1)
        self.assertEqual(result["deleted_purge"], 1)
        soft_ids = {item["id"] for item in result["soft_delete"]}
        self.assertEqual(soft_ids, {"e-old", "e-1"})  # 最新两条 e-3/e-2 保留；e-1 与 e-old 超量/过期
        self.assertNotIn("fact-old", soft_ids)
        self.assertEqual([item["id"] for item in result["purge"]], ["deleted-old"])

    def test_cross_checks_detect_weakness_review_and_strategy_conflicts(self):
        nodes = [
            _node(id="fact-1"),
            _node(id="evidence-2", node_type="evidence", claim="仍有偏差"),
        ]
        checks = cross_checks(
            nodes,
            weaknesses=[{"section_uid": "u-8.3", "status": "active"}],
            review_due={"u-8.3": 2},
            strategy_attempts=[{
                "section_uid": "u-8.3", "strategy": "contrast",
                "outcome": "independent_incorrect",
            }],
        )
        kinds = {item["kind"] for item in checks}
        self.assertIn("weakness_conflict", kinds)
        self.assertIn("review_due_with_fact", kinds)
        self.assertIn("strategy_conflict", kinds)

    def test_select_samples_is_deterministic(self):
        rows = [_node(id=f"mem-{index}") for index in range(5)]
        first = select_samples(rows, limit=3, seed=7)
        second = select_samples(rows, limit=3, seed=7)
        self.assertEqual([item["id"] for item in first], [item["id"] for item in second])
        self.assertEqual(len(first), 3)

    async def test_build_degrades_without_marking_sections_unknown(self):
        async with self.sessions() as db:
            await self.lifecycle.create(
                db, 101, 10, node_type="evidence", claim="课程图暂不可用时的记忆",
                source_ref="attempt:degraded", section_uid="u-8.3",
                method="quick_partition", detail_key="quick_partition.full_trace",
            )
            with patch(
                "app.services.learning_course_status_service.LearningCourseStatusService.status",
                AsyncMock(side_effect=RuntimeError("graph unavailable")),
            ):
                report = await self.quality.build(db, 101, 10)
        self.assertEqual(report["summary"]["total"], 1)
        self.assertNotIn("unknown_section_uid", {item["kind"] for item in report["issues"]})

    async def test_candidates_and_apply_only_touch_evidence(self):
        async with self.sessions() as db:
            old = await self.lifecycle.create(
                db, 101, 10, node_type="evidence", claim="旧证据",
                source_ref="attempt:old", section_uid="u-8.3",
                method="quick_partition", detail_key="quick_partition.full_trace",
            )
            fact = await self.lifecycle.create(
                db, 101, 10, node_type="fact", claim="已独立通过",
                source_ref="attempt:fact", section_uid="u-8.3",
                method="quick_partition", detail_key="quick_partition.full_trace",
            )
            deleted = await self.lifecycle.create(
                db, 101, 10, node_type="evidence", claim="已删除旧证据",
                source_ref="attempt:deleted", section_uid="u-8.3",
                method="quick_partition", detail_key="quick_partition.pivot_index",
            )
            await self.lifecycle.delete(db, 101, deleted["id"])
            old_time = datetime(2024, 1, 1)
            await db.execute(update(LearningMemoryNode).where(
                LearningMemoryNode.id == old["id"],
            ).values(updated_at=old_time))
            await db.execute(update(LearningMemoryNode).where(
                LearningMemoryNode.id == deleted["id"],
            ).values(valid_to=old_time))
            await db.commit()

            candidates = await self.quality.candidates(
                db, 101, 10, evidence_retention_days=30,
                max_evidence_per_anchor=20, deleted_retention_days=30,
            )
            soft_ids = [item["id"] for item in candidates["soft_delete"]]
            purge_ids = [item["id"] for item in candidates["purge"]]
            self.assertIn(old["id"], soft_ids)
            self.assertNotIn(fact["id"], soft_ids)
            self.assertIn(deleted["id"], purge_ids)

            applied = await self.quality.apply_cleanup(
                db, student=101, course_id=10,
                soft_delete_ids=soft_ids, purge_ids=purge_ids,
            )
            self.assertEqual(applied["soft_deleted"], 1)
            self.assertEqual(applied["purged"], 1)
            old_row = await db.get(LearningMemoryNode, old["id"])
            fact_row = await db.get(LearningMemoryNode, fact["id"])
            self.assertEqual(old_row.status, "deleted")
            self.assertEqual(fact_row.status, "active")
            self.assertIsNone(await db.get(LearningMemoryNode, deleted["id"]))


if __name__ == "__main__":
    unittest.main()

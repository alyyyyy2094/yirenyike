"""学习记忆清理：计划、审批令牌、候选变化和监控计数。"""
from __future__ import annotations

import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models import Course, Student
from app.models.learning_run import LearningMemoryNode
from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService
from app.services.learning_memory_maintenance import (
    ApprovalInvalid,
    LearningMemoryMaintenanceService,
    PlanChanged,
    public_plan,
    sign_plan,
)


class LearningMemoryMaintenanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="清理甲"),
                Student(stu_id=102, stu_name="清理乙"),
                Course(course_id=10, course_name="数据结构", kg_id=None, is_public=True),
            ])
            await db.commit()
        self.lifecycle = LearningMemoryLifecycleService()
        self.service = LearningMemoryMaintenanceService()

    async def _seed(self, db, student=101):
        old = await self.lifecycle.create(
            db, student, 10, node_type="evidence", claim="旧证据",
            source_ref="attempt:old", section_uid="u-8.3",
            method="quick_partition", detail_key="quick_partition.full_trace",
        )
        fact = await self.lifecycle.create(
            db, student, 10, node_type="fact", claim="事实不清理",
            source_ref="attempt:fact", section_uid="u-8.3",
            method="quick_partition", detail_key="quick_partition.full_trace",
        )
        deleted = await self.lifecycle.create(
            db, student, 10, node_type="evidence", claim="已删除证据",
            source_ref="attempt:deleted", section_uid="u-8.3",
            method="quick_partition", detail_key="quick_partition.pivot_index",
        )
        await self.lifecycle.delete(db, student, deleted["id"])
        old_time = datetime(2024, 1, 1)
        await db.execute(update(LearningMemoryNode).where(
            LearningMemoryNode.id == old["id"]).values(updated_at=old_time))
        await db.execute(update(LearningMemoryNode).where(
            LearningMemoryNode.id == deleted["id"]).values(valid_to=old_time))
        await db.commit()
        return old, fact, deleted

    async def test_plan_is_read_only_and_only_evidence(self):
        async with self.sessions() as db:
            old, fact, deleted = await self._seed(db)
            plan = await self.service.build_plan(db, student_id=101, course_id=10)
            public = public_plan(plan)
            self.assertEqual(public["summary"]["soft_delete"], 1)
            self.assertEqual(public["summary"]["purge"], 1)
            self.assertEqual(public["summary"]["total"], 2)
            ids = {item["node_id"] for item in public["items"]}
            self.assertEqual(ids, {old["id"], deleted["id"]})
            self.assertNotIn(fact["id"], ids)
            self.assertTrue(public["approval"]["required"])
            self.assertEqual(public["boundary"].count("fact/abstract"), 1)
            # 计划只读：候选仍在库里，状态未变。
            self.assertEqual((await db.get(LearningMemoryNode, old["id"])).status, "active")

    async def test_approval_and_apply_are_bound_to_plan(self):
        async with self.sessions() as db:
            old, fact, deleted = await self._seed(db)
            plan = public_plan(await self.service.build_plan(db, student_id=101, course_id=10))
            token = sign_plan(plan)
            with self.assertRaises(ApprovalInvalid):
                await self.service.apply_plan(db, plan, "bad-token")
            tampered = {**plan, "scope": {"student_id": 102, "course_id": 10}}
            with self.assertRaises(ApprovalInvalid):
                await self.service.apply_plan(db, tampered, token)
            result = await self.service.apply_plan(db, plan, token)
            self.assertEqual(result["applied"]["soft_deleted"], 1)
            self.assertEqual(result["applied"]["purged"], 1)
            self.assertEqual((await db.get(LearningMemoryNode, old["id"])).status, "deleted")
            self.assertIsNone(await db.get(LearningMemoryNode, deleted["id"]))
            self.assertEqual((await db.get(LearningMemoryNode, fact["id"])).status, "active")

    async def test_changed_candidates_are_rejected(self):
        async with self.sessions() as db:
            await self._seed(db)
            plan = public_plan(await self.service.build_plan(db, student_id=101, course_id=10))
            token = sign_plan(plan)
            # 审批后又出现一条新的过期 evidence，计划指纹必须变化。
            extra = await self.lifecycle.create(
                db, 101, 10, node_type="evidence", claim="新增旧证据",
                source_ref="attempt:new-old", section_uid="u-8.3",
                method="quick_partition", detail_key="quick_partition.equal_stop",
            )
            await db.execute(update(LearningMemoryNode).where(
                LearningMemoryNode.id == extra["id"]).values(updated_at=datetime(2024, 1, 2)))
            await db.commit()
            with self.assertRaises(PlanChanged) as caught:
                await self.service.apply_plan(db, plan, token)
            self.assertNotEqual(caught.exception.current_plan["plan_id"], plan["plan_id"])

    async def test_status_and_expired_plan(self):
        async with self.sessions() as db:
            await self._seed(db)
            plan = public_plan(await self.service.build_plan(db, student_id=101, course_id=10))
            status = self.service.status()
            self.assertGreaterEqual(status["state"]["plans"], 1)
            self.assertFalse(status["automatic_apply"])
            expired = {**plan, "expires_at": "2020-01-01T00:00:00"}
            with patch("app.services.learning_memory_maintenance._now",
                       return_value=datetime(2020, 1, 2)):
                with self.assertRaises(ApprovalInvalid):
                    await self.service.apply_plan(db, expired, sign_plan(expired))


class LearningMemoryMaintenanceApiTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_db] = lambda: AsyncMock()
        self.client = TestClient(app)
        self.headers = {"X-Service-Token": settings.SERVICE_TOKEN}

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_internal_endpoints_require_service_token(self):
        self.assertEqual(
            self.client.post("/api/internal/learning-memory/maintenance/plan", json={}).status_code,
            401,
        )
        self.assertEqual(
            self.client.get("/api/internal/learning-memory/maintenance/status").status_code,
            401,
        )

    def test_plan_and_status_are_forwarded(self):
        plan = {
            "version": "learning-memory-cleanup.v1", "plan_id": "plan-1",
            "created_at": "2026-12-01T03:30:00", "expires_at": "2026-12-01T04:00:00",
            "policy": {}, "scope": {}, "summary": {"total": 0},
            "items": [], "approval": {"required": True}, "boundary": "只清 evidence",
        }
        with patch(
            "app.services.learning_memory_maintenance.LearningMemoryMaintenanceService.build_plan",
            AsyncMock(return_value={**plan, "_candidates_by_group": {}}),
        ):
            response = self.client.post(
                "/api/internal/learning-memory/maintenance/plan", json={}, headers=self.headers,
            )
            status = self.client.get(
                "/api/internal/learning-memory/maintenance/status", headers=self.headers,
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["plan_id"], "plan-1")
        self.assertNotIn("_candidates_by_group", response.json())
        self.assertEqual(status.status_code, 200)
        self.assertFalse(status.json()["automatic_apply"])
        self.assertEqual(status.json()["pending"]["plan_id"], "plan-1")


if __name__ == "__main__":
    unittest.main()

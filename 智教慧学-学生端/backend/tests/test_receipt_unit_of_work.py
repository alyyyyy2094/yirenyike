"""AM-03 试点：回执原子入口由 UnitOfWork 持有唯一提交权。"""
from __future__ import annotations

import inspect
import unittest
from unittest.mock import patch

from app.core.unit_of_work import DeferredSession
from app.services.consolidation_service import ReviewService
from app.services.daily_service import DailyService
from app.services.learning_receipt_service import LearningReceiptService
from app.services.operation_service import OperationService


class _FakeSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.flushes = 0
        self.added = []

    async def scalar(self, *args, **kwargs):
        return 1

    async def get(self, *args, **kwargs):
        return None

    def add(self, row):
        self.added.append(row)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def flush(self):
        self.flushes += 1


class ReceiptUnitOfWorkTests(unittest.IsolatedAsyncioTestCase):
    async def test_atomic_executes_with_deferred_session_and_commits_once(self):
        db = _FakeSession()
        seen = {}

        async def execute(session):
            seen["deferred"] = isinstance(session, DeferredSession)
            await session.commit()  # 旧服务 commit 只 flush，最终由 UnitOfWork 提交
            return {"do_id": 1}, {"mastery": "success"}

        outcome = await LearningReceiptService().atomic(
            db, 101, "request-1", "practice", {"answer": "B"}, execute,
        )
        self.assertTrue(seen["deferred"])
        self.assertEqual(db.flushes, 1)
        self.assertEqual(db.commits, 1)
        self.assertEqual(db.rollbacks, 0)
        self.assertEqual(outcome["receipt"]["status"], "synced")
        self.assertEqual(len(db.added), 1)

    async def test_atomic_exception_rolls_back_without_commit(self):
        db = _FakeSession()

        async def execute(session):
            raise RuntimeError("模拟判分或账本失败")

        with self.assertRaises(RuntimeError):
            await LearningReceiptService().atomic(
                db, 101, "request-2", "practice", {"answer": "B"}, execute,
            )
        self.assertEqual(db.commits, 0)
        self.assertEqual(db.rollbacks, 1)
        self.assertEqual(db.added, [])

    async def test_pilot_services_expose_non_committing_mode(self):
        for method in (
            ReviewService.grade_with_effects,
            DailyService.invalidate_today,
            OperationService.submit,
        ):
            self.assertIn("commit", inspect.signature(method).parameters, method.__qualname__)

    async def test_pilot_coordinators_do_not_call_session_commit(self):
        import app.services.learning_receipt_service as receipt_module
        import app.services.learning_run.recovery as recovery_module

        for module in (receipt_module, recovery_module):
            source = inspect.getsource(module)
            self.assertNotIn("await db.commit()", source, module.__name__)
            self.assertNotIn("DeferredCommitSession", source, module.__name__)


if __name__ == "__main__":
    unittest.main()

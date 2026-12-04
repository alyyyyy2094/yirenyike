"""静默失败补日志：恢复事务与复习入队异常必须留下 traceback。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.services.consolidation_service import ReviewService
from app.services.learning_run_service import LearningRunService


class RecoveryLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_recover_failure_logs_attempt_and_run(self):
        db = SimpleNamespace(rollback=AsyncMock())
        service = LearningRunService()
        with patch.object(service, "_lock_student", AsyncMock(side_effect=RuntimeError("锁失败"))), \
             self.assertLogs("app.services.learning_run_service", level="ERROR") as logs:
            await service.recover(db, 7, 99)
        self.assertTrue(any("attempt=99" in line for line in logs.output), logs.output)
        db.rollback.assert_awaited_once()

    async def test_review_enqueue_logs_both_failures_and_rolls_back(self):
        db = SimpleNamespace(add=Mock(), commit=AsyncMock(side_effect=RuntimeError("写失败")),
                             rollback=AsyncMock())
        service = ReviewService()
        with patch.object(service, "_get_by_target", AsyncMock(side_effect=RuntimeError("查失败"))), \
             self.assertLogs("app.services.consolidation_service", level="ERROR") as logs:
            await service.enqueue(7, db, question_id=1)
        text = "\n".join(logs.output)
        self.assertIn("复习入队失败", text)
        self.assertIn("复习入队最终失败", text)
        self.assertIn("stu_id=7", text)
        self.assertEqual(db.rollback.await_count, 2)

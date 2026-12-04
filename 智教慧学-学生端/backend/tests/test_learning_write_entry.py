"""P8 规范化写入口：策略登记、facade 委托和 REST/P5 共用。"""
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.services.learning_write_entry import LearningWriteEntry
from app.services.teaching_runtime.policy import policy_for


class _FakeSession:
    async def commit(self):
        return None

    async def rollback(self):
        return None

    async def flush(self):
        return None


class WriteEntryTests(unittest.IsolatedAsyncioTestCase):
    async def test_canonical_write_policies_are_formal(self):
        for action in (
            "goal:confirm", "run:create", "run:control", "run:enter",
            "run:acknowledge", "run:submit", "run:help", "run:replace",
            "run:retry_practice", "run:warmup_check", "practice:submit",
        ):
            policy = policy_for(action)
            self.assertIsNotNone(policy, action)
            self.assertTrue(policy.formal_write, action)
            self.assertFalse(policy.read_only, action)

    async def test_facade_delegates_to_original_services(self):
        runs = AsyncMock()
        entry = LearningWriteEntry(_FakeSession(), runs=runs)
        await entry.control_run(101, "run-1", object())
        runs.control.assert_awaited_once()

    async def test_practice_with_request_id_uses_receipt(self):
        receipts = AsyncMock()
        receipts.submit_practice.return_value = {"result": {"do_id": 1}, "receipt": {"status": "synced"}}
        entry = LearningWriteEntry(_FakeSession(), receipts=receipts)
        result = await entry.submit_practice(101, object(), "req-1")
        self.assertEqual(result["receipt"]["status"], "synced")
        receipts.submit_practice.assert_awaited_once()

    async def test_practice_without_request_id_uses_practice_service(self):
        entry = LearningWriteEntry(_FakeSession())
        with patch("app.services.learning_write_entry.PracticeService") as service:
            service.return_value.submit_exercise = AsyncMock(return_value={"ok": True})
            result = await entry.submit_practice(101, object(), None)
        self.assertEqual(result, {"ok": True})

    async def test_rest_and_formal_call_facade(self):
        root = Path(__file__).resolve().parents[1]
        for relative in (
            "app/api/learning_runs.py",
            "app/api/practice.py",
            "app/services/teaching_runtime/p5/formal.py",
        ):
            source = (root / relative).read_text(encoding="utf-8")
            self.assertIn("LearningWriteEntry", source, relative)
            self.assertIn("self.writes." if relative.endswith("formal.py") else "LearningWriteEntry(db)",
                          source, relative)


if __name__ == "__main__":
    unittest.main()

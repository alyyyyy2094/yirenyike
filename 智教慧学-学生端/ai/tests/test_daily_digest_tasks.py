"""每日触达定时任务回归：任务注册、调度参数、BACKEND_URL 缺失跳过、HTTP 失败告警不抛栈。"""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.tasks.daily_profile import trigger_backend_refresh
from app.tasks.learning_memory_maintenance import plan_learning_memory_cleanup
from app.tasks.registry import registry


def _discover():
    registry.discover()
    return {t.task_type: t for t in registry.all_tasks()}


class DailyDigestTaskTests(unittest.TestCase):
    def test_tasks_registered_with_cron(self):
        tasks = _discover()
        self.assertEqual(tasks["daily_profile"].schedule, {"trigger": "cron", "hour": 4, "minute": 0})
        self.assertEqual(tasks["daily_question"].schedule, {"trigger": "cron", "hour": 4, "minute": 30})
        self.assertEqual(tasks["learning_memory_maintenance"].schedule,
                         {"trigger": "cron", "hour": 3, "minute": 30})

    def test_missing_backend_url_skips(self):
        with patch("app.tasks.daily_profile.settings") as mock_settings:
            mock_settings.BACKEND_URL = ""
            asyncio.run(trigger_backend_refresh("test_skip"))  # 不抛异常即通过

    def test_http_failure_swallowed(self):
        with patch("app.tasks.daily_profile.settings") as mock_settings, \
             patch("app.tasks.daily_profile.httpx.AsyncClient") as mock_client:
            mock_settings.BACKEND_URL = "http://localhost:8006"
            mock_settings.SERVICE_TOKEN = "test-only"
            mock_client.return_value.__aenter__ = AsyncMock(
                side_effect=httpx.ConnectError("connection refused"))
            mock_client.return_value.__aexit__ = AsyncMock(return_value=False)
            asyncio.run(trigger_backend_refresh("test_fail"))  # 失败告警不抛栈

    def test_learning_memory_maintenance_disabled_skips_http(self):
        with patch("app.tasks.learning_memory_maintenance.settings") as mock_settings, \
             patch("app.tasks.learning_memory_maintenance.httpx.AsyncClient") as mock_client:
            mock_settings.LEARNING_MEMORY_MAINTENANCE_ENABLED = False
            asyncio.run(plan_learning_memory_cleanup())
            mock_client.assert_not_called()

    def test_learning_memory_maintenance_plans_only(self):
        response = AsyncMock()
        response.raise_for_status = lambda: None
        response.json = lambda: {
            "plan_id": "plan-1", "expires_at": "2026-12-01T04:00:00",
            "summary": {"total": 2, "soft_delete": 1, "purge": 1},
        }
        with patch("app.tasks.learning_memory_maintenance.settings") as mock_settings, \
             patch("app.tasks.learning_memory_maintenance.httpx.AsyncClient") as mock_client:
            mock_settings.LEARNING_MEMORY_MAINTENANCE_ENABLED = True
            mock_settings.BACKEND_URL = "http://localhost:8006"
            mock_settings.SERVICE_TOKEN = "test-only"
            mock_client.return_value.__aenter__.return_value.post = AsyncMock(return_value=response)
            mock_client.return_value.__aexit__ = AsyncMock(return_value=False)
            asyncio.run(plan_learning_memory_cleanup())
            mock_client.return_value.__aenter__.return_value.post.assert_awaited_once()
            args, kwargs = mock_client.return_value.__aenter__.return_value.post.await_args
            self.assertTrue(args[0].endswith("/api/internal/learning-memory/maintenance/plan"))
            self.assertEqual(kwargs["headers"], {"X-Service-Token": "test-only"})
            self.assertEqual(kwargs["json"], {})

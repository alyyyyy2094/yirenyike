"""每日触达定时任务回归：任务注册、调度参数、BACKEND_URL 缺失跳过、HTTP 失败告警不抛栈。"""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.tasks.daily_profile import trigger_backend_refresh
from app.tasks.registry import registry


def _discover():
    registry.discover()
    return {t.task_type: t for t in registry.all_tasks()}


class DailyDigestTaskTests(unittest.TestCase):
    def test_tasks_registered_with_cron(self):
        tasks = _discover()
        self.assertEqual(tasks["daily_profile"].schedule, {"trigger": "cron", "hour": 4, "minute": 0})
        self.assertEqual(tasks["daily_question"].schedule, {"trigger": "cron", "hour": 4, "minute": 30})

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

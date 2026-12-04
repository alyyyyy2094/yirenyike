# -*- coding: utf-8 -*-
"""目标环境就绪检查：服务令牌、数据库、迁移版本与教学运行时表。"""
from __future__ import annotations

import unittest
from unittest.mock import patch

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app, probe_ai_ready


class ReadyEndpointTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.session = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(text("create table alembic_version (version_num varchar(32) primary key)"))
            await conn.execute(text("insert into alembic_version (version_num) values ('051')"))

        async def db_override():
            async with self.session() as db:
                yield db

        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[probe_ai_ready] = lambda: {"status": "ok"}
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        )

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        await self.engine.dispose()

    async def test_ready_reports_database_runtime_tables_and_ai(self):
        response = await self.client.get("/ready")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["database"], "ok")
        self.assertEqual(body["ai"], "ok")
        self.assertEqual(body["alembic_version"], "051")
        self.assertEqual(body["runtime_tables"], "ok")

    async def test_ready_returns_503_when_runtime_table_is_missing(self):
        async with self.engine.begin() as conn:
            await conn.execute(text("drop table learning_turn_effects"))
        response = await self.client.get("/ready")
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()["detail"]["status"], "not_ready")
        self.assertEqual(response.json()["detail"]["database"], "error")

    async def test_ready_returns_503_when_ai_token_is_rejected(self):
        app.dependency_overrides[probe_ai_ready] = lambda: {
            "status": "token_rejected",
            "message": "AI 服务拒绝当前服务令牌（HTTP 401）",
        }
        response = await self.client.get("/ready")
        self.assertEqual(response.status_code, 503, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["status"], "not_ready")
        self.assertEqual(detail["ai"], "token_rejected")
        self.assertIn("令牌", detail["message"])

    async def test_probe_ai_ready_detects_local_token_mismatch(self):
        with patch.object(settings, "AI_SERVICE_TOKEN", "a" * 32), \
             patch.object(settings, "SERVICE_TOKEN", "b" * 32):
            result = await probe_ai_ready()
        self.assertEqual(result["status"], "token_mismatch")
        self.assertIn("不一致", result["message"])

    async def test_probe_ai_ready_reports_rejected_remote_token(self):
        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, *args, **kwargs):
                return httpx.Response(
                    401, request=httpx.Request("GET", "http://ai.test/ready"),
                )

        with patch("app.main.httpx.AsyncClient", return_value=FakeClient()):
            result = await probe_ai_ready()
        self.assertEqual(result["status"], "token_rejected")
        self.assertIn("401", result["message"])


if __name__ == "__main__":
    unittest.main()

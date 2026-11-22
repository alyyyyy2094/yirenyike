# -*- coding: utf-8 -*-
"""目标环境就绪检查：数据库、迁移版本与教学运行时表。"""
from __future__ import annotations

import unittest

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base, get_db
from app.main import app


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
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        )

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()
        await self.engine.dispose()

    async def test_ready_reports_database_and_runtime_tables(self):
        response = await self.client.get("/ready")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "ready")
        self.assertEqual(body["alembic_version"], "051")
        self.assertEqual(body["runtime_tables"], "ok")

    async def test_ready_returns_503_when_runtime_table_is_missing(self):
        async with self.engine.begin() as conn:
            await conn.execute(text("drop table learning_turn_effects"))
        response = await self.client.get("/ready")
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()["detail"]["status"], "not_ready")


if __name__ == "__main__":
    unittest.main()

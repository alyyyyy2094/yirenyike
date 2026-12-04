"""pgvector 池与共享 Redis 回归（AM-06 第二批）"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.db import pgvector
from app.db import redis as redis_db


class _FakePool:
    def __init__(self):
        self.conn = SimpleNamespace(fetch=AsyncMock(return_value=[]))
        self.acquire = AsyncMock(return_value=self.conn)
        self.release = AsyncMock()
        self.close = AsyncMock()


@pytest.mark.asyncio
async def test_connection_reuses_pool_and_releases():
    pool = _FakePool()
    pgvector.set_pool(pool)
    try:
        async with pgvector.connection("unused") as conn:
            assert conn is pool.conn
    finally:
        pgvector.set_pool(None)

    pool.acquire.assert_awaited_once()
    pool.release.assert_awaited_once_with(pool.conn)


@pytest.mark.asyncio
async def test_connection_falls_back_to_single_and_closes():
    conn = SimpleNamespace(close=AsyncMock())
    pgvector.set_pool(None)
    with patch("app.db.pgvector.asyncpg.connect", AsyncMock(return_value=conn)) as connect, \
         patch("app.config.get_pgvector_dsn", return_value="test-dsn"):
        async with pgvector.connection() as got:
            assert got is conn
    connect.assert_awaited_once_with("test-dsn")
    conn.close.assert_awaited_once()


def test_pool_stats_reports_sizes():
    pool = _FakePool()
    pool.get_size = lambda: 3
    pool.get_idle_size = lambda: 1
    pool.get_min_size = lambda: 1
    pool.get_max_size = lambda: 5
    pgvector.set_pool(pool)
    try:
        assert pgvector.pool_stats() == {
            "initialized": True, "size": 3, "idle": 1,
            "min_size": 1, "max_size": 5,
        }
    finally:
        pgvector.set_pool(None)
    assert pgvector.pool_stats() == {"initialized": False}


@pytest.mark.asyncio
async def test_init_and_close_pool():
    pool = _FakePool()
    pgvector.set_pool(None)
    with patch("app.db.pgvector.asyncpg.create_pool", AsyncMock(return_value=pool)) as create, \
         patch("app.config.get_pgvector_dsn", return_value="dsn"):
        await pgvector.init_pool()

    create.assert_awaited_once_with("dsn", min_size=1, max_size=5)
    assert pgvector.get_pool() is pool

    await pgvector.close_pool()
    pool.close.assert_awaited_once()
    assert pgvector.get_pool() is None


@pytest.mark.asyncio
async def test_redis_singleton_and_close():
    redis_db.set_redis(None)
    fake = SimpleNamespace(aclose=AsyncMock())
    try:
        with patch("app.db.redis.aioredis.from_url", return_value=fake) as from_url:
            assert redis_db.get_redis() is fake
            assert redis_db.get_redis() is fake
        from_url.assert_called_once()
        await redis_db.close_redis()
        fake.aclose.assert_awaited_once()
    finally:
        redis_db.set_redis(None)

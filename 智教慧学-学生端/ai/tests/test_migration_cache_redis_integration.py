"""真实 Redis 迁移缓存回归（AM-02）

默认跳过；设置 ``KG_REDIS_TEST_URL`` 后运行：

    KG_REDIS_TEST_URL="redis://127.0.0.1:6379/0" \
        python -m pytest tests/test_migration_cache_redis_integration.py -q

只使用随机 ``kg:migration:am02_*`` key，结束时删除；不触碰业务缓存。
"""
from __future__ import annotations

import os
import uuid

import pytest
import redis.asyncio as aioredis

from app.kg_pipeline.migration import (
    MIGRATION_TTL,
    cache_migration,
    load_migration,
    migration_cache_key,
)

REDIS_TEST_URL = os.environ.get("KG_REDIS_TEST_URL", "")

pytestmark = pytest.mark.skipif(
    not REDIS_TEST_URL,
    reason="设置 KG_REDIS_TEST_URL 后运行真实 Redis 集成测试",
)


@pytest.mark.asyncio
async def test_migration_plan_cache_roundtrip_in_real_redis():
    client = aioredis.from_url(REDIS_TEST_URL)
    task_id = f"am02_{uuid.uuid4().hex}"
    key = migration_cache_key(task_id)
    try:
        await cache_migration(
            client, task_id,
            {"mappings": [], "unmatched": []},
            "kg_old", "kg_new",
        )
        loaded = await load_migration(client, task_id)
        assert loaded is not None
        assert loaded["old_graph_name"] == "kg_old"
        assert loaded["new_graph_name"] == "kg_new"
        ttl = await client.ttl(key)
        assert 0 < ttl <= MIGRATION_TTL
    finally:
        await client.delete(key)
        await client.aclose()

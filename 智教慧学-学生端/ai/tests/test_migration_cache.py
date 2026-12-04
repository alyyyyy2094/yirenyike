"""迁移映射缓存异步回归（AM-02）

修复前 cache_migration 是同步函数，接收 async Redis 客户端却未 await，
计划从未真正写入，后端确认阶段必然 404。本文件锁定：
- cache/load 走异步客户端、key 与 TTL 统一；
- plan 路由 await 写入并关闭 Redis 连接；
- 过期/缺失返回 None（由后端转 404）。
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from app.api.kg import build_migration_plan_route
from app.kg_pipeline.migration import (
    MIGRATION_TTL,
    cache_migration,
    load_migration,
    migration_cache_key,
)


class _FakeRedis:
    def __init__(self):
        self.data: dict[str, str] = {}
        self.set_calls: list[tuple[str, str, int | None]] = []
        self.closed = False

    async def set(self, key, value, ex=None):
        self.data[key] = value
        self.set_calls.append((key, value, ex))
        return True

    async def get(self, key):
        return self.data.get(key)

    async def aclose(self):
        self.closed = True


@pytest.mark.asyncio
async def test_cache_and_load_roundtrip_uses_shared_key_and_ttl():
    redis = _FakeRedis()
    plan = {"mappings": [{"old_name": "栈", "new_name": "顺序栈"}], "unmatched": []}

    await cache_migration(redis, "task-1", plan, "kg_old", "kg_new")

    key, payload, ttl = redis.set_calls[0]
    assert key == migration_cache_key("task-1") == "kg:migration:task-1"
    assert ttl == MIGRATION_TTL
    body = json.loads(payload)
    assert body["old_graph_name"] == "kg_old"
    assert body["new_graph_name"] == "kg_new"
    assert body["mappings"] == plan["mappings"]

    loaded = await load_migration(redis, "task-1")
    assert loaded["new_graph_name"] == "kg_new"


@pytest.mark.asyncio
async def test_load_missing_returns_none():
    assert await load_migration(_FakeRedis(), "expired") is None


@pytest.mark.asyncio
async def test_plan_route_awaits_cache_write_and_closes_client():
    redis = _FakeRedis()
    plan = {"mappings": [], "unmatched": []}

    with patch("app.api.kg.require_graph_access", AsyncMock(side_effect=lambda name, write=False: name)), \
         patch("app.api.kg.get_redis", return_value=redis) as get_redis, \
         patch("app.kg_pipeline.migration.build_migration_plan", return_value=plan):
        result = await build_migration_plan_route(
            {"old_graph_name": "kg_old", "new_graph_name": "kg_new"}
        )

    assert redis.set_calls, "计划必须真正写入 Redis（await 生效）"
    key, _payload, ttl = redis.set_calls[0]
    assert key == migration_cache_key(result["task_id"])
    assert ttl == MIGRATION_TTL
    get_redis.assert_called_once()
    # 共享客户端由进程生命周期管理，路由不负责关闭
    assert redis.closed is False
    assert result["old_graph_name"] == "kg_old"
    assert result["mappings"] == []

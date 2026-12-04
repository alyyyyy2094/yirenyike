"""AI Redis 客户端单例（AM-06 第二批）

redis-py 的客户端自带连接池；此前每个请求 `from_url` 一次会重复建池。
本模块提供进程级懒加载客户端，路由/任务只借用，不负责关闭。
"""
from __future__ import annotations

import logging

import redis.asyncio as aioredis

from app.config import settings

logger = logging.getLogger(__name__)

_client = None


def get_redis():
    """返回进程级 Redis 客户端（首次调用时创建）。"""
    global _client
    if _client is None:
        _client = aioredis.from_url(settings.REDIS_URL)
        logger.info("Redis 共享客户端已创建")
    return _client


def set_redis(client) -> None:
    """测试注入替身。"""
    global _client
    _client = client


async def close_redis() -> None:
    """关闭共享客户端；由进程生命周期入口调用。"""
    global _client
    client, _client = _client, None
    if client is not None:
        await client.aclose()

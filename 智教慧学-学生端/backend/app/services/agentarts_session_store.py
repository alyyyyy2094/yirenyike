"""AgentArts 高代码运行时的会话存储；优先 Redis，失败时退回进程内。"""
from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)

_KEY_PREFIX = "agentarts:session:"
_memory: dict[str, dict[str, Any]] = {}
_client: aioredis.Redis | None = None


def _redis() -> aioredis.Redis:
    global _client
    if _client is None:
        _client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _client


async def get_session(session_id: str) -> dict[str, Any] | None:
    """读取会话；Redis 不可用时读取进程内兜底。"""
    try:
        raw = await _redis().get(f"{_KEY_PREFIX}{session_id}")
        if raw:
            value = json.loads(raw)
            return value if isinstance(value, dict) else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("AgentArts 会话 Redis 读取失败，使用内存兜底：%s", type(exc).__name__)
    return _memory.get(session_id)


async def put_session(session_id: str, value: dict[str, Any]) -> None:
    """写入会话；Redis 不可用时写入进程内兜底。"""
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    _memory[session_id] = value
    try:
        await _redis().set(
            f"{_KEY_PREFIX}{session_id}", payload,
            ex=settings.AGENTARTS_SESSION_TTL_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("AgentArts 会话 Redis 写入失败，使用内存兜底：%s", type(exc).__name__)


async def close_store() -> None:
    """关闭进程级 Redis 连接；应用退出时调用。"""
    global _client
    client, _client = _client, None
    if client is not None:
        await client.aclose()

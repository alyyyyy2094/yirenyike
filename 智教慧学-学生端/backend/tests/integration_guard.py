# -*- coding: utf-8 -*-
"""真实服务集成测试的连接保护。

所有集成用例都必须经过这里：只允许显式配置的隔离数据库/Redis，库名必须带
`_ci`、`_integration` 或 `_test`，默认只允许本机地址。防止误把业务库当成测试库。
"""
from __future__ import annotations

import os

from sqlalchemy.engine import make_url

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
SAFE_DB_MARKERS = ("_ci", "_integration", "_test")


def guarded_database_url(raw: str) -> str:
    """校验隔离库 URL；返回可直接交给 create_async_engine 的 asyncpg URL。"""
    url = make_url(raw)
    if url.drivername == "postgresql":
        raw = raw.replace("postgresql://", "postgresql+asyncpg://", 1)
        url = make_url(raw)
    if url.drivername != "postgresql+asyncpg":
        raise RuntimeError("集成测试数据库 URL 必须是 postgresql+asyncpg://")
    name = url.database or ""
    if not any(marker in name for marker in SAFE_DB_MARKERS):
        raise RuntimeError(
            "集成测试库名必须包含 _ci/_integration/_test；拒绝连接业务库 "
            f"{name or '<空>'}"
        )
    if url.host not in LOCAL_HOSTS and os.environ.get("INTEGRATION_ALLOW_REMOTE") != "1":
        raise RuntimeError("集成测试默认只允许本机数据库；远程库需 INTEGRATION_ALLOW_REMOTE=1")
    return raw


def guarded_redis_url(raw: str) -> str:
    """校验隔离 Redis URL；默认只允许本机地址。"""
    url = make_url(raw)
    if url.host not in LOCAL_HOSTS and os.environ.get("INTEGRATION_ALLOW_REMOTE") != "1":
        raise RuntimeError("集成测试默认只允许本机 Redis；远程 Redis 需 INTEGRATION_ALLOW_REMOTE=1")
    return raw

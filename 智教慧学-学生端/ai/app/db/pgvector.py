"""pgvector 连接池与回退（AM-06 第二批）

RAG 检索、切片入库、语义节点查找共用进程级 asyncpg 池；池未初始化
（测试/单脚本/启动失败）时回退单连接，调用方不需要区分两种路径。
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import asyncpg

logger = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None


async def init_pool(dsn: str | None = None) -> None:
    """初始化进程级 pgvector 池；失败安静回退单连接。"""
    global _pool
    if _pool is not None:
        return
    from app.config import get_pgvector_dsn

    try:
        _pool = await asyncpg.create_pool(dsn or get_pgvector_dsn(), min_size=1, max_size=5)
        logger.info("pgvector 连接池已初始化（min=1, max=5）")
    except Exception:
        _pool = None
        logger.exception("pgvector 连接池初始化失败，回退单连接")


async def close_pool() -> None:
    global _pool
    pool, _pool = _pool, None
    if pool is not None:
        await pool.close()


def get_pool() -> asyncpg.Pool | None:
    return _pool


def set_pool(pool) -> None:
    """测试注入替身；生产由 init_pool 创建。"""
    global _pool
    _pool = pool


def pool_stats() -> dict[str, int | bool]:
    """只读池状态（供健康检查/指标接入；未初始化时 initialized=False）。"""
    pool = _pool
    if pool is None:
        return {"initialized": False}
    return {
        "initialized": True,
        "size": pool.get_size(),
        "idle": pool.get_idle_size(),
        "min_size": pool.get_min_size(),
        "max_size": pool.get_max_size(),
    }


@asynccontextmanager
async def connection(dsn: str | None = None):
    """优先复用进程池；未初始化时新建单连接并在退出时关闭。"""
    pool = _pool
    if pool is not None:
        conn = await pool.acquire()
        try:
            yield conn
        finally:
            await pool.release(conn)
    else:
        from app.config import get_pgvector_dsn

        conn = await asyncpg.connect(dsn or get_pgvector_dsn())
        try:
            yield conn
        finally:
            await conn.close()

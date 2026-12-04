"""AI 侧图谱账号边界 — 不依赖 backend 网关的二次校验。

AI 服务即使被内网直接访问，也只能读取公共图或本人私有图；写/删只允许
本人私有图。缺少受信任学生上下文时只允许读公共图，写操作直接拒绝。
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import HTTPException

from app.account_scope import current_student
from app.kg_pipeline.graph_registry import get_connection, reset_connection

logger = logging.getLogger(__name__)


def _lookup_graph_name(graph_name: str | None, owner_id: int | None, write: bool) -> str | None:
    """返回规范化图名；无权限与不存在统一返回 None，避免泄露私有图存在性。"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if graph_name:
                if write:
                    cur.execute(
                        "SELECT graph_name FROM kg_graphs "
                        "WHERE graph_name = %s AND owner_id = %s AND is_public = false",
                        (graph_name, owner_id),
                    )
                else:
                    cur.execute(
                        "SELECT graph_name FROM kg_graphs "
                        "WHERE graph_name = %s AND (is_public = true OR owner_id = %s)",
                        (graph_name, owner_id),
                    )
                row = cur.fetchone()
                return row[0] if row else None

            if write:
                return None
            # 未指定图名时沿用注册表的“默认已完成图”，但只在该账号可见范围内选择。
            for status_filter in (True, False):
                if status_filter:
                    cur.execute(
                        "SELECT graph_name FROM kg_graphs "
                        "WHERE status = 'completed' AND (is_public = true OR owner_id = %s) "
                        "ORDER BY created_at ASC LIMIT 1",
                        (owner_id,),
                    )
                else:
                    cur.execute(
                        "SELECT graph_name FROM kg_graphs "
                        "WHERE (is_public = true OR owner_id = %s) "
                        "ORDER BY created_at ASC LIMIT 1",
                        (owner_id,),
                    )
                row = cur.fetchone()
                if row:
                    return row[0]
            return None
    except Exception:
        reset_connection()
        raise


async def require_graph_access(graph_name: str | None, *, write: bool = False) -> str:
    """校验当前学生对该图的读/写权限，并返回数据库中的规范图名。"""
    owner_id = current_student.get()
    requested = (graph_name or "").strip() or None
    if write and requested is None:
        raise HTTPException(status_code=400, detail="写操作必须指定 graph_name")
    try:
        resolved = await asyncio.to_thread(_lookup_graph_name, requested, owner_id, write)
    except Exception as exc:
        logger.exception("图谱归属校验失败 graph=%s write=%s", requested, write)
        raise HTTPException(status_code=503, detail="图谱归属校验暂时不可用") from exc
    if not resolved:
        raise HTTPException(
            status_code=404,
            detail="图谱不存在或当前账号无权访问；共享图谱只读",
        )
    return resolved

"""知识图谱账号边界。

AI 服务即使被直接访问，也只能读取公开图或本人私有图；写/删只允许图所有者。
图名必须来自 kg_graphs 注册表，不允许通过任意 Cypher 图名绕过。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import psycopg2
from fastapi import HTTPException

from app.account_scope import current_student
from app.config import settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GraphAccess:
    graph_name: str
    owner_id: int | None
    is_public: bool


def _connect():
    conn = psycopg2.connect(
        host=settings.AGE_HOST,
        port=settings.AGE_PORT,
        dbname=settings.AGE_DB,
        user=settings.AGE_USER,
        password=settings.AGE_PASSWORD,
    )
    conn.set_session(autocommit=True)
    return conn


def lookup_graph_access(graph_name: str | None) -> GraphAccess | None:
    """按图名（或当前学生可见的默认完成图）读取注册表行。"""
    uid = current_student.get()
    conn = _connect()
    try:
        with conn.cursor() as cur:
            if graph_name:
                cur.execute(
                    "SELECT graph_name, owner_id, is_public FROM kg_graphs WHERE graph_name = %s",
                    (graph_name,),
                )
            else:
                cur.execute(
                    "SELECT graph_name, owner_id, is_public FROM kg_graphs "
                    "WHERE status = 'completed' AND (is_public = true OR owner_id = %s) "
                    "ORDER BY created_at ASC LIMIT 1",
                    (uid,),
                )
            row = cur.fetchone()
            if not row:
                return None
            return GraphAccess(str(row[0]), row[1], bool(row[2]))
    finally:
        conn.close()


def _authorize(uid: int, row: GraphAccess | None, *, write: bool) -> str:
    if row is None:
        raise HTTPException(404, "图谱不存在或当前账号不可见")
    if row.owner_id == uid:
        return row.graph_name
    if not write and row.is_public:
        return row.graph_name
    raise HTTPException(403, "无权访问该图谱")


def require_graph_access(graph_name: str | None, *, write: bool = False) -> str:
    """返回已核验的图名；无账号、无图或越权分别返回 403/404/403。"""
    uid = current_student.get()
    if uid is None:
        raise HTTPException(403, "缺少当前学生上下文")
    if write and not graph_name:
        raise HTTPException(400, "写操作必须显式提供 graph_name")
    try:
        row = lookup_graph_access(graph_name)
    except Exception as exc:
        logger.error("读取 kg_graphs 权限失败: %s", exc)
        raise HTTPException(503, "图谱注册表暂不可用") from exc
    return _authorize(uid, row, write=write)


def require_graph_id_access(
    kg_graph_id: int, graph_name: str | None = None, *, write: bool = False
) -> str:
    """按 kg_graphs.id 校验图记录，并核对图名一致；用于构建/合并的关联写入。"""
    uid = current_student.get()
    if uid is None:
        raise HTTPException(403, "缺少当前学生上下文")
    conn = None
    try:
        conn = _connect()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT graph_name, owner_id, is_public FROM kg_graphs WHERE id = %s",
                (kg_graph_id,),
            )
            row = cur.fetchone()
    except Exception as exc:
        logger.error("读取 kg_graphs 权限失败: %s", exc)
        raise HTTPException(503, "图谱注册表暂不可用") from exc
    finally:
        if conn is not None:
            conn.close()
    access = GraphAccess(str(row[0]), row[1], bool(row[2])) if row else None
    if access is None:
        raise HTTPException(404, "图谱记录不存在")
    if graph_name and access.graph_name != graph_name:
        raise HTTPException(409, "图谱记录与图名不一致")
    return _authorize(uid, access, write=write)

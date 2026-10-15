"""删图孤儿图保护回归（STATUS 已知问题 5 治本，2026-10-10）：

DELETE /api/knowledge/graphs/{id} 在 ai 侧 AGE 清理失败时——
  1. 返回 502 明牌"图谱数据清理失败"，kg_graphs 记录保留可重试；
  2. 不删检索切片、不删记录（失败=未发生，零副作用）；
  3. AGE 清理成功（含 ai 幂等返回）才继续删除。
原实现不校验 ai 响应状态、失败仅告警后照常删行，图数据成为无记录孤儿。
"""
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import HTTPException

import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from app.main import app
from app.api.knowledge import delete_graph
from app.services.kg_graph_service import KgGraphService


def _graph_record(**overrides):
    base = dict(
        id=5, graph_name="kg_orphan_test", scope="material", status="completed",
        original_filename="f.md", course_id=None, node_count=3, edge_count=2,
        chunk_count=1, quality_report=None, created_at=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _fake_db_session(db):
    """async_session() 替身：调用后返回 yield 全 AsyncMock 会话的异步上下文"""

    @asynccontextmanager
    async def _ctx():
        yield db

    def _session():
        return _ctx()

    return _session


class _ClientBase:
    """httpx.AsyncClient 替身骨架，子类只需实现 post"""

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _ConnectFailClient(_ClientBase):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.calls = 0

    async def post(self, *a, **kw):
        self.calls += 1
        raise httpx.ConnectError("connection refused")


class _UpstreamErrorClient(_ClientBase):
    async def post(self, *a, **kw):
        req = httpx.Request("POST", "http://test")
        resp = httpx.Response(502, request=req, json={"detail": "AGE down"})
        raise httpx.HTTPStatusError("502", request=req, response=resp)


class _OkClient(_ClientBase):
    async def post(self, *a, **kw):
        return httpx.Response(200, request=httpx.Request("POST", "http://test"),
                              json={"status": "ok"})


class DeleteGraphGuardTests(unittest.IsolatedAsyncioTestCase):
    def _run(self, client_cls):
        """打齐全部替身，返回 (delete_mock, 停用 patch 的上下文流程)"""
        db = MagicMock()
        db.execute = AsyncMock(return_value=None)
        db.commit = AsyncMock(return_value=None)
        delete_mock = AsyncMock()
        patches = [
            patch('app.api.knowledge.require_graph', AsyncMock(return_value=_graph_record())),
            patch("app.api.knowledge.async_session", _fake_db_session(db)),
            patch.object(KgGraphService, "get_graph_by_id",
                         AsyncMock(return_value=_graph_record())),
            patch.object(KgGraphService, "delete_graph", delete_mock),
            patch("httpx.AsyncClient", client_cls),
        ]
        for p in patches:
            p.start()
        return delete_mock, patches

    async def test_age_cleanup_failure_returns_502_and_keeps_record(self):
        """ai 清理失败（连接错误）→ 502、记录与切片均保留（delete_graph 未调用）"""
        client = _ConnectFailClient()
        delete_mock, patches = self._run(lambda *a, **kw: client)
        try:
            with self.assertRaises(HTTPException) as ctx:
                await delete_graph(5, current_user={"id": 7, "user_type": "student"})
        finally:
            for p in patches:
                p.stop()

        self.assertEqual(ctx.exception.status_code, 502)
        self.assertIn("清理失败", ctx.exception.detail)
        # 重试一次后仍失败：两次尝试，记录未删
        self.assertEqual(client.calls, 2)
        delete_mock.assert_not_called()

    async def test_age_cleanup_http_502_keeps_record(self):
        """ai 返回 502（如 AGE 连接失败）→ raise_for_status 后同样保留记录"""
        delete_mock, patches = self._run(_UpstreamErrorClient)
        try:
            with self.assertRaises(HTTPException) as ctx:
                await delete_graph(5, current_user={"id": 7, "user_type": "student"})
        finally:
            for p in patches:
                p.stop()
        self.assertEqual(ctx.exception.status_code, 502)
        delete_mock.assert_not_called()

    async def test_success_deletes_record(self):
        """清理成功 → 正常删除（delete_graph 恰被调用一次）"""
        delete_mock, patches = self._run(_OkClient)
        try:
            result = await delete_graph(5, current_user={"id": 7, "user_type": "student"})
        finally:
            for p in patches:
                p.stop()
        self.assertEqual(result["status"], "ok")
        delete_mock.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()

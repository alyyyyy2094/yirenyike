"""改善项 3/5 回归：图谱 scope 分级（过滤/修改/误删保护）与质量报告（落库/接口）、上传大小预检。"""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.kg_graph import KgGraph
from app.services.kg_graph_service import KgGraphService


class ScopeServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        KgGraph.__table__.create(self.engine)
        self.session = Session(self.engine)
        self.db = SimpleNamespace(
            execute=AsyncMock(side_effect=self.session.execute),
            scalars=AsyncMock(side_effect=self.session.scalars),
            add=self.session.add,
            commit=AsyncMock(side_effect=self.session.commit),
            refresh=AsyncMock(side_effect=self.session.refresh),
        )

    async def asyncTearDown(self):
        self.session.close()
        self.engine.dispose()

    def add_graph(self, gid: int, scope: str = "material", name: str | None = None):
        self.session.add(KgGraph(id=gid, graph_name=name or f"kg_g{gid}", original_filename="f.md",
                                 scope=scope, status="completed"))

    async def test_list_graphs_scope_filter(self):
        self.add_graph(1, "base")
        self.add_graph(2, "material")
        self.session.commit()
        svc = KgGraphService()
        self.assertEqual(len(await svc.list_graphs(self.db)), 2)
        self.assertEqual([g.id for g in await svc.list_graphs(self.db, scope="base")], [1])
        self.assertEqual([g.id for g in await svc.list_graphs(self.db, scope="material")], [2])

    async def test_set_scope_and_invalid_value(self):
        self.add_graph(1, "material")
        self.session.commit()
        svc = KgGraphService()
        updated = await svc.set_scope(1, "base", self.db)
        self.assertEqual(updated.scope, "base")
        self.assertIsNone(await svc.set_scope(1, "hacker", self.db))
        self.assertIsNone(await svc.set_scope(999, "base", self.db))

    async def test_create_graph_defaults_and_normalizes_scope(self):
        svc = KgGraphService()
        g1 = await svc.create_graph("a.md", "/tmp/a", self.db)
        self.assertEqual(g1.scope, "material")
        g2 = await svc.create_graph("b.md", "/tmp/b", self.db, scope="hacker")
        self.assertEqual(g2.scope, "material")
        g3 = await svc.create_graph("c.md", "/tmp/c", self.db, scope="base")
        self.assertEqual(g3.scope, "base")

    async def test_save_quality_report(self):
        self.add_graph(1)
        self.session.commit()
        svc = KgGraphService()
        await svc.save_quality_report(1, {"chunks": 5, "failed_chunks": 1, "chapter_coverage": 0.8}, self.db)
        record = await svc.get_graph_by_id(1, self.db)
        self.assertEqual(record.quality_report["failed_chunks"], 1)


class ScopeApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMockSession()
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    def _graph(self, scope="material", quality=None):
        return SimpleNamespace(id=5, graph_name="kg_x", original_filename="f.md", course_id=None,
                               node_count=3, edge_count=2, chunk_count=1, status="completed",
                               scope=scope, quality_report=quality, created_at=__import__("datetime").datetime(2026, 10, 9))

    async def test_put_scope_contract(self):
        graph = self._graph("material")
        with patch('app.api.knowledge.require_graph', AsyncMock(return_value=graph)), patch.object(KgGraphService, "set_scope", new=AsyncMock(return_value=graph)) as set_scope:
            resp = await self.client.put("/api/knowledge/graphs/5/scope", json={"scope": "base"})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["scope"], "material")
            self.assertEqual(set_scope.call_args.args[1], "base")
            # 非法值 400，不落 service
            resp = await self.client.put("/api/knowledge/graphs/5/scope", json={"scope": "xxx"})
            self.assertEqual(resp.status_code, 400)
            # 非法值在参数校验层拦截：service 只被合法那次调用
            self.assertEqual(set_scope.call_count, 1)

    async def test_base_graph_delete_protected(self):
        with patch('app.api.knowledge.require_graph', AsyncMock(return_value=self._graph(scope='base'))), async_session_patch(self._graph(scope="base")):
            resp = await self.client.delete("/api/knowledge/graphs/5")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("基准图谱受保护", resp.json()["detail"])

    async def test_upload_size_preflight(self):
        from app.api.kg_gateway import KG_UPLOAD_MAX_BYTES
        content = b"x" * 100  # 用 patch 把上限压到 10 字节，避免构造 50MB 内存
        files = {"file": ("a.md", content, "text/markdown")}
        data = {"scope": "material"}
        with patch("app.api.kg_gateway.KG_UPLOAD_MAX_BYTES", 10):
            resp = await self.client.post("/api/kg/build", files=files, data=data)
        self.assertEqual(resp.status_code, 413)
        self.assertIn("文件过大", resp.json()["detail"])
        from app.core.config import settings
        self.assertEqual(KG_UPLOAD_MAX_BYTES, settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024)


class MagicMockSession:
    """ASGI 契约测试的 db 占位（service 被 patch，不触库）"""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


from contextlib import contextmanager


@contextmanager
def async_session_patch(graph):
    """patch async_session 上下文：get_graph_by_id 返回固定图"""
    with patch("app.api.knowledge.async_session") as fake:
        session = MagicMockSession()
        fake.return_value = session
        with patch.object(KgGraphService, "get_graph_by_id", new=AsyncMock(return_value=graph)):
            yield session


if __name__ == "__main__":
    unittest.main()

"""图快照缓存：版本失效、缓存命中、超时旧快照降级与无快照失败。"""
import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import test_mastery_batch  # noqa: F401  复用测试环境占位配置

from app.core import observability
from app.core.config import settings
from app.services import course_scope
from app.services import graph_snapshot as snapshots


def make_graph(**overrides):
    values = dict(
        id=7,
        graph_name="graph-7",
        status="completed",
        updated_at=None,
        node_count=2,
        edge_count=1,
        chunk_count=1,
        quality_report={"ok": True},
    )
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeRedis:
    def __init__(self):
        self.store = {}
        self.get = AsyncMock(side_effect=self._get)
        self.set = AsyncMock(side_effect=self._set)
        self.aclose = AsyncMock()

    async def _get(self, key):
        return self.store.get(key)

    async def _set(self, key, value, ex=None):
        self.store[key] = value.encode("utf-8") if isinstance(value, str) else value
        return True


class GraphSnapshotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        observability.reset_metrics()

    def tearDown(self):
        observability.reset_metrics()

    def test_version_changes_with_graph_metadata(self):
        first = snapshots.graph_version(make_graph())
        self.assertNotEqual(first, snapshots.graph_version(make_graph(node_count=3)))
        self.assertNotEqual(first, snapshots.graph_version(make_graph(status="failed")))

    async def test_cache_hit_and_version_invalidation(self):
        graph = make_graph()
        redis = FakeRedis()
        loader = AsyncMock(return_value={"nodes": [{"id": "n1", "name": "栈", "uid": "u1"}]})
        with patch.object(settings, "GRAPH_SNAPSHOT_CACHE_ENABLED", True), \
             patch.object(settings, "GRAPH_SNAPSHOT_TTL_SECONDS", 60), \
             patch.object(settings, "GRAPH_SNAPSHOT_STALE_SECONDS", 600), \
             patch.object(settings, "GRAPH_SNAPSHOT_TIMEOUT_SECONDS", 1.0), \
             patch("app.services.graph_snapshot.aioredis.from_url", return_value=redis):
            first = await snapshots.load_graph_snapshot(graph, loader)
            second = await snapshots.load_graph_snapshot(graph, loader)
            graph.node_count = 3
            third = await snapshots.load_graph_snapshot(graph, loader)

        self.assertEqual(first.source, "ai")
        self.assertEqual(second.source, "cache")
        self.assertEqual(third.source, "ai")
        self.assertEqual(loader.await_count, 2)
        self.assertIn("backend_graph_snapshot_total", "\n".join(observability.render_metrics()))

    async def test_timeout_uses_stale_snapshot(self):
        graph = make_graph()
        redis = FakeRedis()
        redis.store[snapshots._stale_key(graph)] = json.dumps({
            "version": "old",
            "data": {"nodes": [{"id": "n1", "name": "旧栈", "uid": "u1"}]},
        }).encode("utf-8")

        async def slow(_):
            await asyncio.sleep(0.2)

        with patch.object(settings, "GRAPH_SNAPSHOT_CACHE_ENABLED", True), \
             patch.object(settings, "GRAPH_SNAPSHOT_TIMEOUT_SECONDS", 0.01), \
             patch("app.services.graph_snapshot.aioredis.from_url", return_value=redis):
            result = await snapshots.load_graph_snapshot(graph, slow)

        self.assertEqual(result.source, "stale")
        self.assertEqual(result.data["nodes"][0]["name"], "旧栈")
        self.assertIn("timeout", "\n".join(observability.render_metrics()))

    async def test_no_stale_snapshot_raises(self):
        graph = make_graph()
        redis = FakeRedis()
        loader = AsyncMock(side_effect=RuntimeError("ai down"))
        with patch.object(settings, "GRAPH_SNAPSHOT_CACHE_ENABLED", True), \
             patch.object(settings, "GRAPH_SNAPSHOT_TIMEOUT_SECONDS", 0.5), \
             patch("app.services.graph_snapshot.aioredis.from_url", return_value=redis):
            with self.assertRaises(snapshots.GraphUnavailable):
                await snapshots.load_graph_snapshot(graph, loader)

    async def test_cache_disabled_bypasses_redis(self):
        graph = make_graph()
        loader = AsyncMock(return_value={"nodes": [], "edges": []})
        with patch.object(settings, "GRAPH_SNAPSHOT_CACHE_ENABLED", False):
            result = await snapshots.load_graph_snapshot(graph, loader)
        self.assertEqual(result.source, "ai")
        loader.assert_awaited_once_with(graph.graph_name)

    async def test_load_scope_refresh_and_stale_policy(self):
        graph = make_graph()
        course = SimpleNamespace(course_id=1, course_name="数据结构", kg_id=graph.id)
        snapshot = snapshots.GraphSnapshot(
            data={"nodes": [{"name": "栈", "uid": "u1"}], "edges": []},
            version="v1",
            source="ai",
        )

        def db_for_scope():
            course_result, graph_result = MagicMock(), MagicMock()
            course_result.scalars.return_value.first.return_value = course
            graph_result.scalar_one_or_none.return_value = graph
            return SimpleNamespace(execute=AsyncMock(side_effect=[course_result, graph_result]))

        normal = AsyncMock(return_value=snapshot)
        with patch("app.services.course_scope.load_graph_snapshot", normal):
            _, data, nodes = await course_scope.load_scope(db_for_scope(), 1)
            self.assertEqual(len(data["nodes"]), 1)
            self.assertEqual(nodes.resolve("栈", "u1")["name"], "栈")
        self.assertEqual(normal.await_args.kwargs, {"refresh": False, "allow_stale": True})

        locked = AsyncMock(return_value=snapshot)
        with patch("app.services.course_scope.load_graph_snapshot", locked):
            await course_scope.load_scope(db_for_scope(), 1, lock=True)
        self.assertEqual(locked.await_args.kwargs, {"refresh": True, "allow_stale": False})
        self.assertIs(locked.await_args.args[0], graph)
        self.assertTrue(callable(locked.await_args.args[1]))
        self.assertEqual(locked.await_args.args[1].__self__.__class__.__name__, "MasteryService")


if __name__ == "__main__":
    unittest.main()

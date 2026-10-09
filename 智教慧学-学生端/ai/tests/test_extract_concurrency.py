"""知识点抽取并发化回归：保序回填、失败计数、并发上限、进度回调、结果与串行一致。"""
from unittest.mock import MagicMock
import asyncio
import unittest

from app.kg_pipeline.models import KGNode, KnowledgeGraph3D
from app.kg_pipeline.pipeline import KGPipeline


def _kg(node_id: str) -> KnowledgeGraph3D:
    return KnowledgeGraph3D(nodes=[KGNode(id=node_id, name=f"点{node_id}", type="Concept", description="")])


def _make_pipeline(concurrency: int = 4):
    calls = {"concurrent": 0, "peak": 0}

    class FakeExtractor:
        async def extract_from_chunk(self, chunk):
            calls["concurrent"] += 1
            calls["peak"] = max(calls["peak"], calls["concurrent"])
            await asyncio.sleep(0.01)
            calls["concurrent"] -= 1
            return _kg(f"n{chunk}")

    pipe = KGPipeline(
        chunker=MagicMock(), extractor=FakeExtractor(), chapter_builder=MagicMock(),
        graph_builder=MagicMock(), cross_chapter_extractor=MagicMock(),
        storage=MagicMock(), ingestor=MagicMock(),
    )
    pipe._concurrency = concurrency
    return pipe, calls


async def _run_extract(pipe: KGPipeline, monkey_settings: dict, n_chunks: int):
    from unittest.mock import patch
    with patch("app.kg_pipeline.pipeline.settings") as settings:
        settings.KG_EXTRACT_CONCURRENCY = monkey_settings["concurrency"]
        return await pipe._extract_all_chunks(list(range(n_chunks)))


class ConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_results_ordered_and_complete(self):
        pipe, _ = _make_pipeline()
        graphs, failed = await _run_extract(pipe, {"concurrency": 4}, 8)
        self.assertEqual(failed, 0)
        # 保序：第 i 个结果必须来自第 i 个 chunk（合并去重依赖顺序）
        self.assertEqual([g.nodes[0].id for g in graphs], [f"n{i}" for i in range(8)])

    async def test_concurrency_capped(self):
        pipe, calls = _make_pipeline()
        await _run_extract(pipe, {"concurrency": 2}, 8)
        self.assertLessEqual(calls["peak"], 2)

    async def test_failed_chunk_counted_and_placeholder_kept_order(self):
        pipe, _ = _make_pipeline()

        class FlakyExtractor:
            async def extract_from_chunk(self, chunk):
                if chunk == 3:
                    raise RuntimeError("boom")
                return _kg(f"n{chunk}")

        pipe.extractor = FlakyExtractor()
        graphs, failed = await _run_extract(pipe, {"concurrency": 4}, 6)
        self.assertEqual(failed, 1)
        # 占位空图保持在原索引，顺序不错位
        self.assertEqual(len(graphs), 6)
        self.assertEqual(graphs[3].nodes, [])

    async def test_progress_reported_per_chunk(self):
        progress = []

        async def cb(stage, done, total):
            progress.append((stage, done, total))

        pipe, _ = _make_pipeline()
        pipe._progress_callback = cb
        await _run_extract(pipe, {"concurrency": 4}, 5)
        self.assertEqual(len(progress), 5)
        self.assertEqual(sorted(d for _, d, _ in progress), [1, 2, 3, 4, 5])
        self.assertTrue(all(t == 5 for _, _, t in progress))

    async def test_empty_chunks_no_crash(self):
        pipe, _ = _make_pipeline()
        graphs, failed = await _run_extract(pipe, {"concurrency": 4}, 0)
        self.assertEqual((graphs, failed), ([], 0))


if __name__ == "__main__":
    unittest.main()

"""改善项 5 ai 侧回归：内容相关性门禁、进度回调、章节覆盖率统计、质量字段。"""
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

import networkx as nx

from app.kg_pipeline.models import PipelineResult
from app.kg_pipeline.pipeline import KGPipeline


class PipelineResultQualityTests(unittest.IsolatedAsyncioTestCase):
    async def test_quality_fields_serialized(self):
        result = PipelineResult(
            chunks=5, nodes=20, edges=30, status="completed",
            failed_chunks=1, pruned_nodes=4, chapter_coverage=0.85, elapsed_seconds=12.3,
        )
        data = result.model_dump()
        self.assertEqual(data["pruned_nodes"], 4)
        self.assertEqual(data["chapter_coverage"], 0.85)
        self.assertEqual(data["elapsed_seconds"], 12.3)


class ChapterCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def test_coverage_counts_only_mounted_knowledge_points(self):
        G = nx.DiGraph()
        G.add_node("ch1", type="Chapter", name="第1章")
        G.add_node("kp1", type="Concept", name="栈")
        G.add_node("kp2", type="Concept", name="队列")
        G.add_node("kp3", type="Concept", name="孤儿")
        G.add_edge("ch1", "kp1", relationship_name="包含")
        G.add_edge("ch1", "kp2", relationship_name="包含")
        # kp3 无章节入边；kp1←kp2 的知识点间边不算挂载
        self.assertEqual(KGPipeline._chapter_coverage(G), round(2 / 3, 4))

    async def test_coverage_empty_graph(self):
        self.assertEqual(KGPipeline._chapter_coverage(nx.DiGraph()), 0.0)


class ContentGateTests(unittest.IsolatedAsyncioTestCase):
    def _pipeline(self):
        return KGPipeline(
            chunker=MagicMock(), extractor=MagicMock(), chapter_builder=MagicMock(),
            graph_builder=MagicMock(), cross_chapter_extractor=MagicMock(),
            storage=MagicMock(), ingestor=MagicMock(),
        )

    async def test_disabled_gate_passes(self):
        pipe = self._pipeline()
        with patch("app.kg_pipeline.pipeline.settings") as settings:
            settings.CONTENT_GATE_ENABLED = False
            self.assertTrue(await pipe._check_content_relevance("随便什么内容" * 100))

    async def test_short_text_passes_without_llm(self):
        pipe = self._pipeline()
        with patch("app.kg_pipeline.pipeline.settings") as settings, \
             patch("app.engines.llm.client.LLMClient") as llm_cls:
            settings.CONTENT_GATE_ENABLED = True
            settings.CONTENT_GATE_MAX_CHARS = 2000
            self.assertTrue(await pipe._check_content_relevance("短文本"))
            llm_cls.assert_not_called()

    async def test_irrelevant_content_rejected(self):
        pipe = self._pipeline()
        llm = MagicMock()
        resp = MagicMock()
        resp.content = '{"relevant": false, "reason": "像广告"}'
        llm.chat = AsyncMock(return_value=resp)
        with patch("app.kg_pipeline.pipeline.settings") as settings, \
             patch("app.engines.llm.client.LLMClient", return_value=llm), \
             patch("app.kg_pipeline.extraction._kg_extraction_profile", return_value=object()):
            settings.CONTENT_GATE_ENABLED = True
            settings.CONTENT_GATE_MAX_CHARS = 2000
            self.assertFalse(await pipe._check_content_relevance("广告内容" * 100))

    async def test_llm_failure_fails_open(self):
        pipe = self._pipeline()
        llm = MagicMock()
        llm.chat = AsyncMock(side_effect=RuntimeError("llm down"))
        with patch("app.kg_pipeline.pipeline.settings") as settings, \
             patch("app.engines.llm.client.LLMClient", return_value=llm), \
             patch("app.kg_pipeline.extraction._kg_extraction_profile", return_value=object()):
            settings.CONTENT_GATE_ENABLED = True
            settings.CONTENT_GATE_MAX_CHARS = 2000
            # 门禁失败安静放行：不能反过来卡死正常建图
            self.assertTrue(await pipe._check_content_relevance("正常教材内容" * 100))


class ProgressCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_callback_invoked_and_failure_swallowed(self):
        calls = []

        async def cb(stage, done, total):
            calls.append((stage, done, total))

        pipe = KGPipeline(
            chunker=MagicMock(), extractor=MagicMock(), chapter_builder=MagicMock(),
            graph_builder=MagicMock(), cross_chapter_extractor=MagicMock(),
            storage=MagicMock(), ingestor=MagicMock(),
            progress_callback=cb,
        )
        await pipe._report_progress("extract", 3, 10)
        self.assertEqual(calls, [("extract", 3, 10)])

        async def broken_cb(stage, done, total):
            raise RuntimeError("redis down")

        pipe._progress_callback = broken_cb
        # 回调异常不阻断构建
        await pipe._report_progress("extract", 4, 10)

    async def test_no_callback_is_noop(self):
        pipe = KGPipeline(
            chunker=MagicMock(), extractor=MagicMock(), chapter_builder=MagicMock(),
            graph_builder=MagicMock(), cross_chapter_extractor=MagicMock(),
            storage=MagicMock(), ingestor=MagicMock(),
        )
        await pipe._report_progress("extract", 1, 2)


if __name__ == "__main__":
    unittest.main()

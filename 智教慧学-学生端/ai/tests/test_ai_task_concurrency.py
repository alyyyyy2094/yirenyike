"""AI 任务并发回归（方案 A+B）：

- A：OCR（MinerU pipeline 后端）与 AGE 写入都是同步阻塞调用，必须放线程池，
  否则会独占事件循环——OCR/建图期间 ai 的全部 HTTP 接口（问答/健康检查）挂起。
- B：worker 支持独立进程入口（`python -m app.tasks.worker`），由 EMBED_WORKER 控制。

注：本文件按字典序排在 test_kg_hierarchical.py 之前导入，确保
`app.ocr.service` 是真实模块（后者会在 sys.modules 缺失时替换为 MagicMock）。
"""
import asyncio
import threading

import networkx as nx
import pytest
from unittest.mock import MagicMock

from app.config import settings
from app.ocr import service
from app.ocr.schemas import OcrParseParams, StoredUpload
from app.kg_pipeline import storage_append
from app.kg_pipeline.pipeline import KGPipeline


def _mock_pipeline(storage):
    return KGPipeline(
        chunker=MagicMock(), extractor=MagicMock(), chapter_builder=MagicMock(),
        graph_builder=MagicMock(), cross_chapter_extractor=MagicMock(),
        storage=storage, ingestor=MagicMock(),
    )


# ---------------------------------------------------------------------------
# A1：OCR pipeline 后端不再独占事件循环
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_pipeline_backend_parse_runs_off_event_loop_thread(monkeypatch, tmp_path):
    main_thread = threading.get_ident()
    seen: dict = {}

    def fake_do_parse(**kwargs):
        seen["thread"] = threading.get_ident()
        seen["backend"] = kwargs.get("backend")
        import time
        time.sleep(0.1)  # 模拟 CPU 阻塞推理

    async def fake_aio_do_parse(**kwargs):
        raise AssertionError("pipeline 后端不应走 aio_do_parse（会同步独占事件循环）")

    monkeypatch.setattr(service, "do_parse", fake_do_parse)
    monkeypatch.setattr(service, "aio_do_parse", fake_aio_do_parse)
    monkeypatch.setattr(service, "load_file_bytes", lambda uploads: (["doc"], [b"x"]))
    monkeypatch.setattr(service.settings, "OCR_BACKEND", "pipeline")

    ticks = {"n": 0}

    async def ticker():
        while True:
            ticks["n"] += 1
            await asyncio.sleep(0.01)

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0)
    upload = StoredUpload("a.png", "doc", str(tmp_path / "a.png"))
    names = await service._parse_once(str(tmp_path / "out"), [upload], OcrParseParams(), "")
    task.cancel()

    assert names == ["doc"]
    assert seen["backend"] == "pipeline"
    assert seen["thread"] != main_thread  # 不在事件循环线程上执行
    assert ticks["n"] > 1  # 阻塞期间事件循环仍在推进 → 未被独占


@pytest.mark.asyncio
async def test_vlm_backend_still_uses_async_parse(monkeypatch, tmp_path):
    called: dict = {}

    async def fake_aio_do_parse(**kwargs):
        called["backend"] = kwargs.get("backend")
        called["server_url"] = kwargs.get("server_url")

    def fake_do_parse(**kwargs):
        raise AssertionError("vlm 后端不应走同步 do_parse")

    monkeypatch.setattr(service, "do_parse", fake_do_parse)
    monkeypatch.setattr(service, "aio_do_parse", fake_aio_do_parse)
    monkeypatch.setattr(service, "load_file_bytes", lambda uploads: (["doc"], [b"x"]))
    monkeypatch.setattr(service.settings, "OCR_BACKEND", "vlm-http-client")

    upload = StoredUpload("a.png", "doc", str(tmp_path / "a.png"))
    await service._parse_once(str(tmp_path / "out"), [upload], OcrParseParams(), "http://vllm:8000")

    assert called["backend"] == "vlm-http-client"
    assert called["server_url"] == "http://vllm:8000"


# ---------------------------------------------------------------------------
# A2：AGE 读写（同步 psycopg3）放线程池
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_age_write_offloaded_to_thread():
    main_thread = threading.get_ident()
    seen: dict = {}
    storage = MagicMock()

    def init():
        seen["init"] = threading.get_ident()

    def write(graph):
        seen["write"] = threading.get_ident()
        return 7

    storage.initialize_graph = init
    storage.write_graph = write

    count = await _mock_pipeline(storage)._write_to_age(nx.DiGraph())

    assert count == 7
    assert seen["init"] != main_thread
    assert seen["write"] != main_thread


@pytest.mark.asyncio
async def test_append_plan_snapshot_offloaded_to_thread(monkeypatch):
    main_thread = threading.get_ident()
    seen: dict = {}

    def snap(storage):
        seen["snap"] = threading.get_ident()
        return {"node_info": {}, "edge_keys": set()}

    def plan(graph, snapshot):
        seen["plan"] = threading.get_ident()
        return {"new_nodes": [], "merge_nodes": [], "new_edges": 0, "merge_edges": 0}

    monkeypatch.setattr(storage_append, "snapshot_existing", snap)
    monkeypatch.setattr(storage_append, "compute_append_plan", plan)

    storage = MagicMock()
    storage._graph_name = "kg_base"
    result = await _mock_pipeline(storage)._plan_append(nx.DiGraph(), [], 0)

    assert result.status == "pending_confirm"
    assert seen["snap"] != main_thread
    assert seen["plan"] != main_thread


# ---------------------------------------------------------------------------
# B：worker 独立进程入口与开关
# ---------------------------------------------------------------------------

def test_worker_exposes_standalone_entrypoint_and_embed_flag():
    from app.tasks import worker

    assert callable(worker.main)
    assert settings.EMBED_WORKER is True  # 默认内嵌，向后兼容

"""连接复用：RAG 使用进程池，LLM 使用进程级 httpx 客户端。"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.account_scope import current_student
from app.engines.llm import client as llm_client
from app.engines.llm.client import LLMClient, close_shared_http_client, init_shared_http_client
from app.engines.llm.profiles import ModelProfile
from app.engines.rag import pipeline as rag_pipeline


class FakePool:
    def __init__(self):
        self.conn = SimpleNamespace(fetch=AsyncMock(return_value=[]))
        self.acquire = AsyncMock(return_value=self.conn)
        self.release = AsyncMock()
        self.close = AsyncMock()


@pytest.mark.asyncio
async def test_rag_vector_search_reuses_pool_and_releases_connection():
    pool = FakePool()
    rag_pipeline.set_rag_pool(pool)
    token = current_student.set(7)
    try:
        pipeline = rag_pipeline.RagPipeline(
            embedder=MagicMock(), reranker=MagicMock(), pg_dsn="unused",
        )
        with patch("app.engines.rag.pipeline.asyncpg.connect", AsyncMock(side_effect=AssertionError("不应新建连接"))):
            results = [await pipeline._vector_search([0.0], course_id=1) for _ in range(10)]
    finally:
        current_student.reset(token)
        rag_pipeline.set_rag_pool(None)

    assert results == [[]] * 10
    assert pool.acquire.await_count == 10
    assert pool.release.await_count == 10
    pool.release.assert_awaited_with(pool.conn)


@pytest.mark.asyncio
async def test_llm_chat_reuses_process_client_and_closes_it():
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
    shared = MagicMock()
    shared.post = AsyncMock(return_value=response)
    shared.aclose = AsyncMock()

    llm_client.reset_shared_http_client()
    with patch.object(llm_client.httpx, "AsyncClient", return_value=shared):
        await init_shared_http_client()
        result = await LLMClient().chat(
            [{"role": "user", "content": "x"}],
            profile=ModelProfile(base_url="http://llm.test", model_name="fixture"),
        )
        await close_shared_http_client()

    assert result.content == "ok"
    shared.post.assert_awaited_once()
    shared.aclose.assert_awaited_once()
    llm_client.reset_shared_http_client()

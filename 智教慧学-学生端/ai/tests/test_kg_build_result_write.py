"""KG 构建任务结果写入失败显式上报，不静默结束。"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.kg_pipeline.models import PipelineResult
from app.tasks.kg_build import run_kg_build


class FakePipeline:
    def __init__(self, *_args, **_kwargs):
        self._pending_chunks = []
        self._pending_graph = None

    async def run_from_file(self, *_args, **_kwargs):
        return PipelineResult(status="completed", chunks=1, nodes=1, edges=0)


@pytest.mark.asyncio
async def test_result_key_write_failure_is_raised_and_client_closed():
    redis = SimpleNamespace(set=AsyncMock(), aclose=AsyncMock())

    async def set_key(key, value, ex=None):
        if key == "kg:result:task-1":
            raise RuntimeError("redis down")
        return True

    redis.set = AsyncMock(side_effect=set_key)
    task = {
        "type": "kg_build",
        "task_id": "task-1",
        "student_id": 7,
        "file_path": "fixture.md",
        "output_key": "kg:result:task-1",
    }
    with patch("app.tasks.kg_build.KGPipeline", FakePipeline), \
         patch("app.tasks.kg_build.aioredis.from_url", return_value=redis):
        with pytest.raises(RuntimeError, match="建图结果写入 Redis 失败"):
            await run_kg_build(task)

    redis.aclose.assert_awaited_once()

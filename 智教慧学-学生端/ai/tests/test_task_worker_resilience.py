"""worker 单任务异常、坏消息与 Redis 关闭回归；不连接真实 Redis。"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.account_scope import current_student
from app.tasks.worker import start_worker


def entry(handler):
    return SimpleNamespace(handler=handler)


def job(task_id: str, uid: int = 7, task_type: str = "fixture") -> dict:
    return {
        "type": task_type,
        "task_id": task_id,
        "student_id": uid,
        "output_key": f"kg:result:{task_id}",
    }


def queue_with(items):
    return SimpleNamespace(
        brpop=AsyncMock(side_effect=items),
        set=AsyncMock(),
        aclose=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_bad_message_and_handler_failure_do_not_stop_worker():
    seen = []

    async def handler(data):
        seen.append((data["task_id"], current_student.get()))
        if data["task_id"] == "boom":
            raise ValueError("模拟任务失败")

    jobs = [
        b"not-json",
        ("q", json.dumps({"type": "fixture", "task_id": "no-owner", "output_key": "kg:result:no-owner"})),
        ("q", json.dumps(job("boom"))),
        ("q", json.dumps(job("ok", uid=8))),
        asyncio.CancelledError(),
    ]
    queue = queue_with(jobs)
    with patch("app.tasks.worker.registry.discover"), \
         patch("app.tasks.worker.registry.get", return_value=entry(handler)), \
         patch("app.tasks.worker.get_redis", return_value=queue), \
         patch("app.tasks.worker.close_redis", AsyncMock()) as close_redis:
        with pytest.raises(asyncio.CancelledError):
            await start_worker()

    assert [item[0] for item in seen] == ["boom", "ok"]
    assert seen == [("boom", 7), ("ok", 8)]
    failures = [json.loads(call.args[1]) for call in queue.set.await_args_list]
    assert any("缺少账号归属" in item["error"] for item in failures)
    assert any("ValueError" in item["error"] for item in failures)
    close_redis.assert_awaited_once()
    assert current_student.get() is None


@pytest.mark.asyncio
async def test_unknown_task_type_writes_failure_and_continues():
    async def handler(_data):
        raise AssertionError("未知类型不应执行")

    queue = queue_with([
        ("q", json.dumps(job("unknown", task_type="mystery"))),
        asyncio.CancelledError(),
    ])
    with patch("app.tasks.worker.registry.discover"), \
         patch("app.tasks.worker.registry.get", return_value=None), \
         patch("app.tasks.worker.get_redis", return_value=queue), \
         patch("app.tasks.worker.close_redis", AsyncMock()):
        with pytest.raises(asyncio.CancelledError):
            await start_worker()

    payload = json.loads(queue.set.await_args.args[1])
    assert payload["status"] == "failed"
    assert "未知任务类型" in payload["error"]


@pytest.mark.asyncio
async def test_brpop_failure_retries_then_processes_next_job():
    seen = []

    async def handler(data):
        seen.append(data["task_id"])

    queue = queue_with([
        RuntimeError("redis hiccup"),
        ("q", json.dumps(job("after-retry"))),
        asyncio.CancelledError(),
    ])
    with patch("app.tasks.worker.registry.discover"), \
         patch("app.tasks.worker.registry.get", return_value=entry(handler)), \
         patch("app.tasks.worker.get_redis", return_value=queue), \
         patch("app.tasks.worker.close_redis", AsyncMock()), \
         patch("app.tasks.worker.asyncio.sleep", AsyncMock()) as sleep:
        with pytest.raises(asyncio.CancelledError):
            await start_worker()

    assert seen == ["after-retry"]
    sleep.assert_awaited_once_with(1)

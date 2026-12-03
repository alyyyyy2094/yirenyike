"""worker 韧性：坏消息、handler 异常和 Redis 写失败都不能终止消费循环。"""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.tasks.registry import TaskEntry
from app.tasks.worker import _run_task, start_worker


def _entry(handler) -> TaskEntry:
    return TaskEntry(task_type="demo", handler=handler)


@pytest.mark.asyncio
async def test_handler_exception_writes_failed_result_without_leaking_details():
    r = AsyncMock()

    async def boom(_task):
        raise RuntimeError("secret path /tmp/private")

    with patch("app.tasks.worker.registry.get", return_value=_entry(boom)):
        await _run_task(
            r,
            {"type": "demo", "task_id": "t1", "student_id": 1, "output_key": "kg:result:t1"},
        )

    r.set.assert_awaited_once()
    payload = json.loads(r.set.call_args.args[1])
    assert payload["status"] == "failed"
    assert "private" not in payload["error"]


@pytest.mark.asyncio
async def test_failed_result_write_does_not_raise():
    r = AsyncMock()
    r.set.side_effect = RuntimeError("redis down")

    async def boom(_task):
        raise RuntimeError("handler failed")

    with patch("app.tasks.worker.registry.get", return_value=_entry(boom)):
        # 写失败只能留日志；异常冒泡会让整个 worker 循环退出。
        await _run_task(
            r,
            {"type": "demo", "task_id": "t2", "student_id": 1, "output_key": "kg:result:t2"},
        )


@pytest.mark.asyncio
async def test_successful_handler_does_not_write_failure():
    r = AsyncMock()

    async def ok(_task):
        return None

    with patch("app.tasks.worker.registry.get", return_value=_entry(ok)):
        await _run_task(
            r,
            {"type": "demo", "task_id": "t3", "student_id": 1, "output_key": "kg:result:t3"},
        )

    r.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_student_is_rejected_and_reported():
    r = AsyncMock()

    with patch("app.tasks.worker.registry.get", return_value=_entry(AsyncMock())):
        await _run_task(r, {"type": "demo", "task_id": "t4", "output_key": "kg:result:t4"})

    payload = json.loads(r.set.call_args.args[1])
    assert payload["status"] == "failed"
    assert "账号归属" in payload["error"]


@pytest.mark.asyncio
async def test_unknown_task_type_is_skipped_without_writing_result():
    r = AsyncMock()

    with patch("app.tasks.worker.registry.get", return_value=None):
        await _run_task(r, {"type": "ghost", "task_id": "t5", "student_id": 1})

    r.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_worker_continues_to_next_job_after_handler_failure():
    calls = []

    async def handler(task):
        calls.append(task["task_id"])
        if len(calls) == 1:
            raise RuntimeError("first job failed")

    jobs = [
        ("q", json.dumps({"type": "demo", "task_id": "t1", "student_id": 1,
                          "output_key": "kg:result:t1"})),
        ("q", json.dumps({"type": "demo", "task_id": "t2", "student_id": 1,
                          "output_key": "kg:result:t2"})),
        asyncio.CancelledError(),
    ]
    queue = SimpleNamespace(
        brpop=AsyncMock(side_effect=jobs),
        set=AsyncMock(),
        aclose=AsyncMock(),
    )
    with patch("app.tasks.worker.registry.discover"), \
            patch("app.tasks.worker.registry.get", return_value=_entry(handler)), \
            patch("app.tasks.worker.aioredis.from_url", return_value=queue):
        with pytest.raises(asyncio.CancelledError):
            await start_worker()

    assert calls == ["t1", "t2"]
    queue.set.assert_awaited_once()
    assert json.loads(queue.set.call_args.args[1])["status"] == "failed"
    queue.aclose.assert_awaited_once()

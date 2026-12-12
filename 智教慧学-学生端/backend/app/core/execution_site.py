"""可信进程配置决定执行归属，浏览器参数不参与。"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import perf_counter

from sqlalchemy import or_

from app.core.config import settings

CLOUD = "agentarts"
RESIDENT = "ecs"
LOCAL_AGENT = "http://127.0.0.1:8081"


def site():
    return CLOUD if settings.AGENTARTS_WORKSPACE_RUNTIME else RESIDENT


def owned(column):
    return column == CLOUD if site() == CLOUD else or_(column == RESIDENT, column.is_(None))


@dataclass
class Dispatch:
    turn_id: str | None
    calls: list[dict] = field(default_factory=list)


dispatch: ContextVar[Dispatch | None] = ContextVar("teaching_dispatch", default=None)


@contextmanager
def trace_dispatch(turn_id=None):
    record = Dispatch(turn_id)
    token = dispatch.set(record)
    try:
        yield record
    finally:
        dispatch.reset(token)


@contextmanager
def track_agent(path):
    record = dispatch.get()
    if record is None:
        yield None
        return
    stamp = perf_counter()
    call = {"operation": path, "site": site(), "status": "failed",
            "started_at": datetime.now(timezone.utc).isoformat()}
    record.calls.append(call)
    try:
        yield call
        call["status"] = "returned"
    finally:
        call["duration_ms"] = round((perf_counter() - stamp) * 1000)

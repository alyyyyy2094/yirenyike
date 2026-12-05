"""请求标识、访问日志与进程内基础指标。

只做单实例运行观测：不新增 Prometheus 客户端依赖，不记录学生原话、提示词
或模型正文。指标标签限定为请求方法、路由模板、状态码和固定耗时桶，避免把
路径参数或任意 URL 当成标签造成高基数。

请求号从入站 `X-Request-ID` 继承（只接受短 ASCII 字符集），缺失或非法时生成
32 位十六进制；它同时写回响应头，并由 `service_headers()` 继续传给 AI/Agent，
便于一次页面操作在后端、AI 和 Agent 日志中按同一标识检索。
"""
from __future__ import annotations

import logging
import re
import time
import uuid
from collections import Counter
from contextvars import ContextVar
from threading import Lock

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"
MAX_REQUEST_ID_LENGTH = 64
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")
_DURATION_BUCKETS_MS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000)
_QUIET_PATHS = frozenset({"/health", "/metrics"})

_request_id: ContextVar[str] = ContextVar("request_id", default="")
_lock = Lock()
_requests: Counter[tuple[str, str, str]] = Counter()
_duration_count: Counter[str] = Counter()
_duration_sum_ms: Counter[str] = Counter()
_duration_buckets: Counter[tuple[str, int]] = Counter()
_exceptions: Counter[str] = Counter()
_graph_snapshot_events: Counter[str] = Counter()
_graph_snapshot_duration_sum_ms: Counter[str] = Counter()
_graph_snapshot_duration_count: Counter[str] = Counter()

logger = logging.getLogger("app.access")


def configure_access_logging() -> None:
    """确保访问日志可见；uvicorn 默认不配置第三方 logger 的 INFO 输出。"""
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        logger.addHandler(handler)
    logger.propagate = False


def get_request_id() -> str:
    """当前请求的追踪标识；后台任务没有请求上下文时返回空串。"""
    return _request_id.get()


def request_id_headers() -> dict[str, str]:
    """用于 backend→AI/Agent 的请求号透传；无上下文时不发送空头。"""
    current = _request_id.get()
    return {REQUEST_ID_HEADER: current} if current else {}


def _resolve_request_id(value: str | None) -> str:
    candidate = (value or "").strip()
    if (candidate and len(candidate) <= MAX_REQUEST_ID_LENGTH
            and _REQUEST_ID_PATTERN.fullmatch(candidate)):
        return candidate
    return uuid.uuid4().hex


def _route_label(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "unmatched"


def _record_request(method: str, route: str, status: int, duration_ms: int,
                    failed: bool) -> None:
    with _lock:
        _requests[(method, route, str(status))] += 1
        _duration_count[route] += 1
        _duration_sum_ms[route] += duration_ms
        for boundary in _DURATION_BUCKETS_MS:
            if duration_ms <= boundary:
                _duration_buckets[(route, boundary)] += 1
        if failed:
            _exceptions[route] += 1


def record_graph_snapshot(event: str, duration_ms: int) -> None:
    """记录图快照命中/回源/降级事件；标签只保留固定事件名，避免高基数。"""
    allowed = {"hit", "miss", "stale", "timeout", "error", "unavailable", "bypass"}
    label = event if event in allowed else "other"
    with _lock:
        _graph_snapshot_events[label] += 1
        _graph_snapshot_duration_sum_ms[label] += max(0, int(duration_ms))
        _graph_snapshot_duration_count[label] += 1


class RequestContextMiddleware:
    """纯 ASGI 中间件：不缓冲响应体，SSE 流式响应可原样透传。"""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = _resolve_request_id(Headers(scope=scope).get(REQUEST_ID_HEADER))
        token = _request_id.set(request_id)
        started = time.perf_counter()
        status = 500
        failed = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            failed = True
            logger.exception(
                "request_failed method=%s route=%s request_id=%s",
                scope.get("method", ""), _route_label(scope), request_id,
            )
            raise
        finally:
            duration_ms = int((time.perf_counter() - started) * 1000)
            route = _route_label(scope)
            _record_request(scope.get("method", ""), route, status, duration_ms, failed)
            if str(scope.get("path", "")) not in _QUIET_PATHS:
                logger.info(
                    "request method=%s route=%s status=%s duration_ms=%d request_id=%s",
                    scope.get("method", ""), route, status, duration_ms, request_id,
                )
            _request_id.reset(token)


def _escape_label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def render_metrics() -> list[str]:
    """Prometheus 文本格式；只输出进程启动后实际出现过的标签组合。"""
    with _lock:
        lines = [
            f'backend_requests_total{{method="{_escape_label(method)}",'
            f'route="{_escape_label(route)}",status="{_escape_label(status)}"}} {count}'
            for (method, route, status), count in sorted(_requests.items())
        ]
        for route in sorted(_duration_count):
            for boundary in _DURATION_BUCKETS_MS:
                count = _duration_buckets[(route, boundary)]
                lines.append(
                    f'backend_request_duration_ms_bucket{{route="{_escape_label(route)}",'
                    f'le="{boundary}"}} {count}'
                )
            lines.append(
                f'backend_request_duration_ms_bucket{{route="{_escape_label(route)}",'
                f'le="+Inf"}} {_duration_count[route]}'
            )
            lines.append(
                f'backend_request_duration_ms_sum{{route="{_escape_label(route)}"}} '
                f'{_duration_sum_ms[route]}'
            )
            lines.append(
                f'backend_request_duration_ms_count{{route="{_escape_label(route)}"}} '
                f'{_duration_count[route]}'
            )
        lines.extend(
            f'backend_request_exceptions_total{{route="{_escape_label(route)}"}} {count}'
            for route, count in sorted(_exceptions.items())
        )
        lines.extend(
            f'backend_graph_snapshot_total{{event="{_escape_label(event)}"}} {count}'
            for event, count in sorted(_graph_snapshot_events.items())
        )
        for event in sorted(_graph_snapshot_duration_count):
            lines.append(
                f'backend_graph_snapshot_duration_ms_sum{{event="{_escape_label(event)}"}} '
                f'{_graph_snapshot_duration_sum_ms[event]}'
            )
            lines.append(
                f'backend_graph_snapshot_duration_ms_count{{event="{_escape_label(event)}"}} '
                f'{_graph_snapshot_duration_count[event]}'
            )
        return lines


async def metrics_endpoint() -> PlainTextResponse:
    return PlainTextResponse(
        "\n".join(render_metrics()) + "\n",
        media_type="text/plain; version=0.0.4",
    )


def reset_metrics() -> None:
    """测试或进程重启时清空；生产进程不应调用。"""
    with _lock:
        _requests.clear()
        _duration_count.clear()
        _duration_sum_ms.clear()
        _duration_buckets.clear()
        _exceptions.clear()
        _graph_snapshot_events.clear()
        _graph_snapshot_duration_sum_ms.clear()
        _graph_snapshot_duration_count.clear()

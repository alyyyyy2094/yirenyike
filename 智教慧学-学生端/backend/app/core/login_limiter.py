"""进程内登录失败限流。

单实例开发/小规模部署的兜底；多实例生产仍应在网关做共享限流。
只按“邮箱 + 客户端 IP”计数，不记录密码或令牌。
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status

MAX_FAILURES = 5
WINDOW_SECONDS = 60.0

_lock = threading.Lock()
_failures: dict[str, deque[float]] = defaultdict(deque)


def _prune(bucket: deque[float], now: float) -> None:
    while bucket and now - bucket[0] >= WINDOW_SECONDS:
        bucket.popleft()


def check_login_allowed(key: str) -> None:
    """在尝试登录前调用；超限返回 429。"""
    now = time.monotonic()
    with _lock:
        bucket = _failures.get(key)
        if bucket is None:
            return
        _prune(bucket, now)
        if not bucket:
            _failures.pop(key, None)
            return
        if len(bucket) >= MAX_FAILURES:
            retry_after = max(1, int(WINDOW_SECONDS - (now - bucket[0])) + 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="登录失败次数过多，请稍后再试",
                headers={"Retry-After": str(retry_after)},
            )


def record_login_failure(key: str) -> None:
    now = time.monotonic()
    with _lock:
        bucket = _failures[key]
        _prune(bucket, now)
        bucket.append(now)


def clear_login_failures(key: str) -> None:
    with _lock:
        _failures.pop(key, None)


def reset_login_limiter() -> None:
    """测试/运维重置；不用于正常请求路径。"""
    with _lock:
        _failures.clear()

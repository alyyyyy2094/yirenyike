"""登录失败限流 — 进程内按邮箱与客户端 IP 的滑动窗口。

单机部署足够；多实例生产需要换成 Redis 等共享存储。这里只做最小防线，
不记录密码、不把邮箱明文写日志，也不改变登录成功/失败的业务语义。
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque

FAILURE_LIMIT = 5
WINDOW_SECONDS = 60.0

_failures: dict[str, deque[float]] = {}
_lock = threading.Lock()


def login_rate_keys(email: str, client_ip: str | None) -> list[str]:
    keys = [f"email:{email.strip().lower()}"]
    if client_ip:
        keys.append(f"ip:{client_ip}")
    return keys


def _prune(key: str, now: float) -> deque[float]:
    bucket = _failures.get(key)
    if bucket is None:
        bucket = deque(maxlen=FAILURE_LIMIT * 2)
        _failures[key] = bucket
    cutoff = now - WINDOW_SECONDS
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    return bucket


def check_login_allowed(keys: list[str], now: float | None = None) -> int:
    """返回需等待的秒数；0 表示允许继续尝试。"""
    moment = time.monotonic() if now is None else now
    with _lock:
        for key in keys:
            bucket = _prune(key, moment)
            if len(bucket) >= FAILURE_LIMIT:
                return max(1, int(math.ceil(WINDOW_SECONDS - (moment - bucket[0]))))
    return 0


def record_login_failure(keys: list[str], now: float | None = None) -> None:
    moment = time.monotonic() if now is None else now
    with _lock:
        for key in keys:
            _prune(key, moment).append(moment)
        # 防止异常流量把字典无限撑大：只保留仍在窗口内的键。
        if len(_failures) > 10_000:
            for key in list(_failures):
                if not _prune(key, moment):
                    _failures.pop(key, None)


def clear_login_failures(keys: list[str]) -> None:
    with _lock:
        for key in keys:
            _failures.pop(key, None)


def reset_login_rate_limit() -> None:
    """仅测试使用：清空进程内窗口。"""
    with _lock:
        _failures.clear()

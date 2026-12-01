"""`/route-capability` 的进程内短 TTL 缓存。

默认关闭（TTL=0）。键排除 student_id，只包含影响路由的消息、课程、当前能力、
历史摘要和当前演算条件；缓存值只保存能力决策，不保存学生身份或原话。
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import OrderedDict
from threading import Lock

from .capability_router import RouteCapabilityInput


class RouteCache:
    def __init__(self, ttl_seconds: int = 0, max_entries: int = 256, *, clock=time.monotonic):
        self._ttl = max(0, int(ttl_seconds))
        self._max_entries = max(1, int(max_entries))
        self._clock = clock
        self._lock = Lock()
        self._entries: OrderedDict[str, tuple[float, dict]] = OrderedDict()

    @staticmethod
    def key(inputs: RouteCapabilityInput) -> str:
        payload = inputs.model_dump(exclude={"student_id"})
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()

    def get(self, inputs: RouteCapabilityInput) -> dict | None:
        if self._ttl <= 0:
            return None
        key = self.key(inputs)
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= now:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return dict(value)

    def put(self, inputs: RouteCapabilityInput, value: dict) -> None:
        if self._ttl <= 0:
            return
        key = self.key(inputs)
        with self._lock:
            self._entries[key] = (self._clock() + self._ttl, dict(value))
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

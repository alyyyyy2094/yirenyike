"""进程内按学生的分钟级滑动窗口限流；不冒充多实例全局配额。"""
from __future__ import annotations

import time
from collections import deque


class StudentRateLimiter:
    def __init__(self, per_minute: int, *, window_seconds: float = 60.0, max_students: int = 10_000):
        self.per_minute = max(0, int(per_minute))
        self.window_seconds = max(1.0, float(window_seconds))
        self.max_students = max(1, int(max_students))
        self._events: dict[str, deque[float]] = {}

    def allow(self, student_id: str) -> bool:
        if self.per_minute <= 0:
            return True
        now = time.monotonic()
        queue = self._events.get(student_id)
        if queue is None:
            if len(self._events) >= self.max_students:
                self._prune(now)
            queue = self._events.setdefault(student_id, deque())
        while queue and now - queue[0] >= self.window_seconds:
            queue.popleft()
        if len(queue) >= self.per_minute:
            return False
        queue.append(now)
        return True

    def _prune(self, now: float) -> None:
        stale = [key for key, queue in self._events.items()
                 if not queue or now - queue[-1] >= self.window_seconds]
        for key in stale:
            self._events.pop(key, None)
        if len(self._events) >= self.max_students:
            # 仍满时丢弃最早建立的学生窗口，保证内存有界；只影响极端长尾。
            for key in list(self._events)[: max(1, self.max_students // 10)]:
                self._events.pop(key, None)

    def clear(self) -> None:
        self._events.clear()

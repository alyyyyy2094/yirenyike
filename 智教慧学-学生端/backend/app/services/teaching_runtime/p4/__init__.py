"""教学运行时按版本构建：P5 正式命令 → P4 协调者 → P3 只读骨架。

P8 起支持按会话稳定分桶的灰度；调用方传入 `conversation_id` 时按分桶结果
选择版本，后台恢复则传入受理时记录的 `runtime_version`。
"""
from __future__ import annotations

from app.services.teaching_runtime.p3.runtime import TeachingRuntime
from app.services.teaching_runtime.rollout import (
    VERSION_P3,
    VERSION_P4,
    VERSION_P5,
    assigned_version,
    target_version,
)


def build_teaching_runtime(
    db,
    *,
    conversation_id: str | None = None,
    runtime_version: str | None = None,
    **kwargs,
) -> TeachingRuntime:
    version = runtime_version
    if version is None:
        version = assigned_version(conversation_id) if conversation_id else target_version()
    if version == VERSION_P5:
        from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime

        return P5TeachingRuntime(db, **kwargs)
    if version == VERSION_P4:
        from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime

        return P4TeachingRuntime(db, **kwargs)
    return TeachingRuntime(db, **kwargs)


__all__ = [
    "VERSION_P3",
    "VERSION_P4",
    "VERSION_P5",
    "build_teaching_runtime",
]

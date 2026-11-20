"""教学运行时按开关构建：P5 正式命令 → P4 协调者 → P3 只读骨架。"""
from __future__ import annotations

from app.core.config import settings
from app.services.teaching_runtime.p3.runtime import TeachingRuntime


def build_teaching_runtime(db, **kwargs) -> TeachingRuntime:
    if settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED:
        from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime

        return P5TeachingRuntime(db, **kwargs)
    if settings.TEACHING_RUNTIME_TEACHING_ENABLED:
        from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime

        return P4TeachingRuntime(db, **kwargs)
    return TeachingRuntime(db)

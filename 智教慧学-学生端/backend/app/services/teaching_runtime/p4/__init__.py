"""P4 教学运行时导出与按开关构建。"""
from __future__ import annotations

from app.core.config import settings
from app.services.teaching_runtime.p3.runtime import TeachingRuntime


def build_teaching_runtime(db, **kwargs) -> TeachingRuntime:
    if settings.TEACHING_RUNTIME_TEACHING_ENABLED:
        from app.services.teaching_runtime.p4.runtime import P4TeachingRuntime

        return P4TeachingRuntime(db, **kwargs)
    return TeachingRuntime(db)

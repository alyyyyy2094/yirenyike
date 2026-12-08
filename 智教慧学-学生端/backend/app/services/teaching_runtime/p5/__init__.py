"""P5 正式命令适配：只把已验证参数转给原有学习命令。"""
from __future__ import annotations

from app.services.teaching_runtime.p5.formal import (
    FormalCommand,
    FormalCommandAdapter,
    FormalCommandError,
)
from app.services.teaching_runtime.p5.runtime import P5TeachingRuntime

__all__ = [
    "FormalCommand",
    "FormalCommandAdapter",
    "FormalCommandError",
    "P5TeachingRuntime",
]

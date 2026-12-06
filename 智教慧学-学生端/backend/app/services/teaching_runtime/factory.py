"""教学运行时构造入口。

AM-08 退场后 P4/P5 执行栈已删除，唯一权威运行时是 P3 `TeachingRuntime`。
无论调用方是否仍传 `runtime_version`，一律构造 P3；历史 P4/P5 回合的读取
增强在 `p3/teaching.py` 中按 `learning_turns.input["_runtime_version"]` 处理，
因此读取旧回合不会因为退场而丢字段。
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.teaching_runtime.p3.runtime import TeachingRuntime


def build_teaching_runtime(
    db: AsyncSession,
    *,
    conversation_id: str | None = None,
    runtime_version: str | None = None,
    **kwargs,
) -> TeachingRuntime:
    # conversation_id / runtime_version 保留用于调用方兼容与日志追踪，不参与类型切换。
    return TeachingRuntime(db, **kwargs)


__all__ = ["build_teaching_runtime"]

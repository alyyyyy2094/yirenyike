"""P8：教学运行时按会话稳定分桶的灰度、排空与回退辅助。

设计边界：
- 分桶只由 `salt:conversation_id` 的哈希决定，同一学生/课程始终落在同一版本；
- `percent=100` 保持既有行为，`percent=0` 全部回退 P3 只读骨架；
- 实际运行版本写入 `learning_turns.input["_runtime_version"]`，后台恢复按回合版本路由；
- 本模块不改业务账本，不写掌握度、作答或复习。
"""
from __future__ import annotations

import hashlib
from typing import Any

from app.core.config import settings

VERSION_P3 = "p3"
VERSION_P4 = "p4"
VERSION_P5 = "p5"
SUPPORTED_VERSIONS = (VERSION_P3, VERSION_P4, VERSION_P5)


def target_version() -> str:
    """返回当前配置下最高可用的运行时版本。"""
    if settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED:
        return VERSION_P5
    if settings.TEACHING_RUNTIME_TEACHING_ENABLED:
        return VERSION_P4
    return VERSION_P3


def conversation_bucket(conversation_id: str) -> int:
    """把会话稳定映射到 0～99；不使用 Python 进程随机哈希。"""
    material = f"{settings.TEACHING_RUNTIME_CANARY_SALT}:{conversation_id}".encode("utf-8")
    value = int(hashlib.sha256(material).hexdigest()[:8], 16)
    return value % 100


def assigned_version(conversation_id: str) -> str:
    """按配置把会话分配到目标版本或 P3 对照版本。"""
    target = target_version()
    if target == VERSION_P3:
        return VERSION_P3
    percent = int(settings.TEACHING_RUNTIME_CANARY_PERCENT)
    if percent >= 100:
        return target
    if percent <= 0:
        return VERSION_P3
    return target if conversation_bucket(conversation_id) < percent else VERSION_P3


def assigned_version_for_command(conversation_id: str, command_kind: str | None = None) -> str:
    """正式命令必须落到 P5；P3/P4 不执行 formal，不能作为它的灰度对照。"""
    if command_kind == "formal" and settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED:
        return VERSION_P5
    return assigned_version(conversation_id)


def runtime_version_for_turn(turn: Any) -> str:
    """读取受理时记录的运行版本；历史回合没有记录时按 P3 兼容处理。"""
    payload = getattr(turn, "input", None) or {}
    version = payload.get("_runtime_version") if isinstance(payload, dict) else None
    return version if version in SUPPORTED_VERSIONS else VERSION_P3


def rollout_status(conversation_id: str | None = None) -> dict[str, Any]:
    """返回只读灰度状态，供运维查询和页面诊断；不包含账号密钥。"""
    status: dict[str, Any] = {
        "target_version": target_version(),
        "control_version": VERSION_P3,
        "canary_percent": int(settings.TEACHING_RUNTIME_CANARY_PERCENT),
        "salt": settings.TEACHING_RUNTIME_CANARY_SALT,
        "drain_enabled": bool(settings.TEACHING_RUNTIME_DRAIN_ENABLED),
        # 正式命令不参与 P3 对照；开启 P5 时始终走 P5。
        "formal_command_version": VERSION_P5 if settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED else None,
    }
    if conversation_id:
        status.update({
            "conversation_id": conversation_id,
            "bucket": conversation_bucket(conversation_id),
            "assigned_version": assigned_version(conversation_id),
        })
    return status

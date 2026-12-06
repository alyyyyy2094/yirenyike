"""P8：教学运行时版本常量与历史回合兼容。

AM-08 退场后 P4/P5 执行栈已删除，唯一权威运行时固定为 P3。本模块只保留：

- 版本常量（`runtime_version_for_turn` 仍需识别历史 `p4`/`p5` 记录以读取旧回合）；
- `runtime_version_for_turn` 读取受理时记录的版本，缺省/未知回退 P3；
- 灰度状态只读口径，`target_version` 恒为 P3、不再有可切换的实验版本。

设计边界：
- 分桶/灰度不再决定执行版本；历史字段 `canary_percent`/`salt` 只为兼容旧接口形状；
- 本模块不改业务账本，不写掌握度、作答或复习。
"""
from __future__ import annotations

import hashlib
from typing import Any

from app.core.config import settings

VERSION_P3 = "p3"
VERSION_P4 = "p4"
VERSION_P5 = "p5"
# 仍保留 p4/p5 以识别历史回合；执行只走 P3。
SUPPORTED_VERSIONS = (VERSION_P3, VERSION_P4, VERSION_P5)


def target_version() -> str:
    """唯一权威运行时固定为 P3。"""
    return VERSION_P3


def conversation_bucket(conversation_id: str) -> int:
    """把会话稳定映射到 0～99；只用于只读诊断，不再影响执行版本。"""
    material = f"{settings.TEACHING_RUNTIME_CANARY_SALT}:{conversation_id}".encode("utf-8")
    value = int(hashlib.sha256(material).hexdigest()[:8], 16)
    return value % 100


def assigned_version(conversation_id: str | None = None) -> str:
    """灰度已退场，任何会话都分配到 P3。"""
    return VERSION_P3


def assigned_version_for_command(conversation_id: str | None, command_kind: str | None = None) -> str:
    """正式命令（formal）已随 P5 退场，命令一律回到 P3 路由。"""
    return VERSION_P3


def runtime_version_for_turn(turn: Any) -> str:
    """读取受理时记录的运行版本；历史回合没有记录时按 P3 兼容处理。"""
    payload = getattr(turn, "input", None) or {}
    version = payload.get("_runtime_version") if isinstance(payload, dict) else None
    return version if version in SUPPORTED_VERSIONS else VERSION_P3


def rollout_status(conversation_id: str | None = None) -> dict[str, Any]:
    """只读灰度状态，供运维查询和页面诊断；不包含账号密钥。"""
    status: dict[str, Any] = {
        "target_version": VERSION_P3,
        "control_version": VERSION_P3,
        "canary_percent": int(settings.TEACHING_RUNTIME_CANARY_PERCENT),
        "salt": settings.TEACHING_RUNTIME_CANARY_SALT,
        "drain_enabled": bool(settings.TEACHING_RUNTIME_DRAIN_ENABLED),
        # P5 已退场：正式命令版本恒为 None。
        "formal_command_version": None,
    }
    if conversation_id:
        status.update({
            "conversation_id": conversation_id,
            "bucket": conversation_bucket(conversation_id),
            "assigned_version": VERSION_P3,
        })
    return status

"""AM-08：教学运行时权威版本与 P4/P5 退场条件。

默认入口只有一个权威版本：P3。P4/P5 是实验版本，只有显式配置开关打开时才
参与新命令路由；历史回合仍按受理时记录的 `_runtime_version` 读取。正式命令
的唯一写入口是 P5 `FormalCommandAdapter`，它最终调用 `LearningWriteEntry`，
P3/P4 不直接写正式账本。

本模块只做只读状态描述和常量，不改变判分、掌握度、复习账本或写权限。
"""
from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.services.teaching_runtime.rollout import (
    SUPPORTED_VERSIONS,
    VERSION_P3,
    VERSION_P4,
    VERSION_P5,
    target_version,
)

AUTHORITATIVE_VERSION = VERSION_P3
AUTHORITY_OWNER = "项目维护者"
P4_REVIEW_BY = "2026-12-31"
P5_REVIEW_BY = "2026-12-31"
FORMAL_WRITE_ENTRY = "p5.formal.FormalCommandAdapter -> LearningWriteEntry"


def _version_policy(version: str) -> dict[str, Any]:
    if version == VERSION_P3:
        return {
            "version": VERSION_P3,
            "status": "authoritative",
            "enabled": True,
            "owner": AUTHORITY_OWNER,
            "review_by": None,
            "retirement_condition": "不适用：P3 是默认权威运行时，历史回合缺版本时也回退到 P3。",
        }
    if version == VERSION_P4:
        return {
            "version": VERSION_P4,
            "status": "experimental" if settings.TEACHING_RUNTIME_TEACHING_ENABLED else "disabled",
            "enabled": bool(settings.TEACHING_RUNTIME_TEACHING_ENABLED),
            "owner": AUTHORITY_OWNER,
            "review_by": P4_REVIEW_BY,
            "retirement_condition": (
                "到 2026-12-31 未完成教学效果与稳定性验收，或连续两次回归失败，"
                "则默认关闭，仅保留历史回合读取/回放。"
            ),
        }
    if version == VERSION_P5:
        return {
            "version": VERSION_P5,
            "status": "experimental" if settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED else "disabled",
            "enabled": bool(settings.TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED),
            "owner": AUTHORITY_OWNER,
            "review_by": P5_REVIEW_BY,
            "retirement_condition": (
                "到 2026-12-31 未完成正式命令全链验收，或正式写入口出现第二实现，"
                "则关闭 formal 节点并退回 P3；历史效果记录只读保留。"
            ),
        }
    raise ValueError(f"未知教学运行时版本：{version}")


def version_policies() -> list[dict[str, Any]]:
    """返回所有支持版本的只读状态，顺序固定为 P3、P4、P5。"""
    return [_version_policy(version) for version in SUPPORTED_VERSIONS]


def authority_status() -> dict[str, Any]:
    """默认入口、权威版本、P4/P5 负责人和退场条件的只读快照。"""
    return {
        "authoritative_version": AUTHORITATIVE_VERSION,
        "authority_owner": AUTHORITY_OWNER,
        "default_target_version": target_version(),
        "formal_write_entry": FORMAL_WRITE_ENTRY,
        "versions": version_policies(),
    }


__all__ = [
    "AUTHORITATIVE_VERSION",
    "AUTHORITY_OWNER",
    "FORMAL_WRITE_ENTRY",
    "P4_REVIEW_BY",
    "P5_REVIEW_BY",
    "authority_status",
    "version_policies",
]

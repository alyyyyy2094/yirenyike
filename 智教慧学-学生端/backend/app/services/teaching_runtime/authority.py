"""AM-08：教学运行时权威版本与 P4/P5 退场状态。

默认入口只有一个权威版本：P3。P4/P5 已于 2026-12-06 退场，执行代码已删除；
历史回合仍按受理时记录的 `_runtime_version` 读取（P4 快照字段在 P3 读取路径
补齐）。正式写入口不再是 P5 适配器，直接 REST 与历史正式命令都收敛到
`LearningWriteEntry`。

本模块只做只读状态描述和常量，不改变判分、掌握度、复习账本或写权限。
"""
from __future__ import annotations

from typing import Any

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
P4_P5_RETIRED_AT = "2026-12-06"
RETIREMENT_DECISION_REF = "docs/engineering/AM-08-P4P5退场决策-2026-12-06.md"
FORMAL_WRITE_ENTRY = "LearningWriteEntry（直接 REST 与历史正式命令共用）"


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
            "status": "retired",
            "enabled": False,
            "owner": AUTHORITY_OWNER,
            "review_by": P4_REVIEW_BY,
            "retired_at": P4_P5_RETIRED_AT,
            "decision_ref": RETIREMENT_DECISION_REF,
            "retirement_condition": (
                "2026-12-06 决策退场：执行栈已删除，仅保留旧回合读取/回放。"
            ),
        }
    if version == VERSION_P5:
        return {
            "version": VERSION_P5,
            "status": "retired",
            "enabled": False,
            "owner": AUTHORITY_OWNER,
            "review_by": P5_REVIEW_BY,
            "retired_at": P4_P5_RETIRED_AT,
            "decision_ref": RETIREMENT_DECISION_REF,
            "retirement_condition": (
                "2026-12-06 决策退场：formal 执行节点已删除，历史效果记录只读保留。"
            ),
        }
    raise ValueError(f"未知教学运行时版本：{version}")


def version_policies() -> list[dict[str, Any]]:
    """返回所有支持版本的只读状态，顺序固定为 P3、P4、P5。"""
    return [_version_policy(version) for version in SUPPORTED_VERSIONS]


def authority_status() -> dict[str, Any]:
    """默认入口、权威版本、P4/P5 退场状态的只读快照。"""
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
    "P4_P5_RETIRED_AT",
    "P4_REVIEW_BY",
    "P5_REVIEW_BY",
    "RETIREMENT_DECISION_REF",
    "authority_status",
    "version_policies",
]

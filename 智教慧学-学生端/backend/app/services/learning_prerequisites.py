"""小节先修关系：来自 requirement-view 的只读快照，供路线草案做先修闭包。

只使用小节编号，不挂接图谱名字；图谱名字归一化仍走既有 normalize_name 出口。
"""
from __future__ import annotations

import re

SECTION_PREREQUISITES: dict[str, tuple[str, ...]] = {
    "1.1": (),
    "1.2": ("1.1",),
    "1.3": ("1.1",),
    "1.4": ("1.2",),
    "1.5": ("1.2", "1.4"),
    "2.1": ("1.1",),
    "2.2": ("2.1",),
    "2.3": ("2.1", "2.2"),
    "2.4": ("2.3",),
    "2.5": ("2.3",),
    "2.6": ("2.1", "2.2"),
    "2.7": ("2.2", "2.3"),
    "2.8": ("2.2", "2.3"),
    "3.1": ("2.1", "2.2"),
    "3.2": ("3.1",),
    "3.3": ("2.1", "2.2"),
    "3.4": ("3.1", "3.3"),
    "3.5": ("3.1", "3.3"),
    "4.1": ("1.1",),
    "4.2": ("1.1", "1.4"),
    "4.3": ("4.1",),
    "5.1": ("1.1", "2.3"),
    "5.2": ("5.1",),
    "5.3": ("5.2",),
    "5.4": ("5.3",),
    "5.5": ("5.2", "5.3"),
    "5.6": ("5.2", "5.3"),
    "5.7": ("5.1", "2.2"),
    "6.1": ("5.1", "2.3"),
    "6.2": ("6.1", "4.2"),
    "6.3": ("6.2", "3.1", "3.3"),
    "6.4": ("6.3",),
    "6.5": ("6.3", "6.4"),
    "6.6": ("6.2", "6.3"),
    "7.1": ("1.4", "2.7"),
    "7.2": ("7.1", "2.2"),
    "7.3": ("5.2", "5.3", "7.1"),
    "7.4": ("7.1", "4.2"),
    "7.5": ("7.1", "7.2", "7.3", "7.4"),
    "8.1": ("1.4", "2.2"),
    "8.2": ("8.1", "2.2"),
    "8.3": ("8.1", "2.2"),
    "8.4": ("8.1", "2.2", "5.2"),
    "8.5": ("8.1", "2.8"),
    "8.6": ("8.1", "3.3"),
    "8.7": ("8.5", "8.6"),
    "8.8": ("8.1", "8.2", "8.3", "8.4", "8.5", "8.6", "8.7"),
}

_CODE = re.compile(r"^\s*(\d+(?:\.\d+)+)")


def section_code(*values: str | None) -> str | None:
    """从“6.3 图的遍历”等文本提取小节编号；找不到返回 None。"""
    for value in values:
        if not value:
            continue
        match = _CODE.match(str(value))
        if match:
            return match.group(1)
    return None


def prerequisites_for(code: str | None) -> tuple[str, ...]:
    if not code:
        return ()
    return SECTION_PREREQUISITES.get(code, ())


def closure(codes: list[str], *, limit: int = 12) -> list[str]:
    """按先修关系做闭包；返回顺序为“最底层先修 → 当前”，不含已给出的重复项。"""
    seen: set[str] = set()
    ordered: list[str] = []

    def visit(code: str) -> None:
        if code in seen or len(ordered) >= limit:
            return
        seen.add(code)
        for parent in prerequisites_for(code):
            visit(parent)
        ordered.append(code)

    for code in codes:
        visit(code)
    return ordered

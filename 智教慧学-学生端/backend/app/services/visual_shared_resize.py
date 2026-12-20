"""共享栈快照的无损扩缩容，全部为纯函数，不接触持久化。"""
from __future__ import annotations

from typing import Any

MAX_CAPACITY = 4096
MAX_ABS_INT = (1 << 53) - 1
MAX_TEXT_LENGTH = 128
SNAPSHOT_KEYS = ("cells", "left_top", "right_top")

ERR_CAPACITY = "invalid_capacity"
ERR_SNAPSHOT = "invalid_snapshot"
ERR_KEYS = "invalid_keys"
ERR_CELLS = "invalid_cells"
ERR_POINTER = "invalid_pointer"
ERR_HOLE = "invalid_hole"
ERR_GAP = "invalid_gap"
ERR_ELEMENT = "invalid_element"


def _fail(code: str) -> None:
    raise ValueError(code)


def _valid_element(value: Any) -> bool:
    if type(value) is str:
        return 1 <= len(value) <= MAX_TEXT_LENGTH
    if type(value) is int:
        return -MAX_ABS_INT <= value <= MAX_ABS_INT
    return False


def _validate_pointer(value: Any) -> int:
    if type(value) is not int:
        _fail(ERR_POINTER)
    return value


def _validate_snapshot(snapshot: Any) -> None:
    if type(snapshot) is not dict:
        _fail(ERR_SNAPSHOT)
    if set(snapshot.keys()) != set(SNAPSHOT_KEYS):
        _fail(ERR_KEYS)

    cells = snapshot["cells"]
    if type(cells) is not list or not 1 <= len(cells) <= MAX_CAPACITY:
        _fail(ERR_CELLS)
    capacity = len(cells)

    left_top = _validate_pointer(snapshot["left_top"])
    right_top = _validate_pointer(snapshot["right_top"])
    if not (-1 <= left_top < capacity) or not (0 <= right_top <= capacity):
        _fail(ERR_POINTER)
    if left_top >= right_top:
        _fail(ERR_POINTER)

    for index in range(0, left_top + 1):
        if cells[index] is None:
            _fail(ERR_HOLE)
        if not _valid_element(cells[index]):
            _fail(ERR_ELEMENT)

    for index in range(left_top + 1, right_top):
        if cells[index] is not None:
            _fail(ERR_GAP)

    for index in range(right_top, capacity):
        if cells[index] is None:
            _fail(ERR_HOLE)
        if not _valid_element(cells[index]):
            _fail(ERR_ELEMENT)


def _copy_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "cells": list(snapshot["cells"]),
        "left_top": snapshot["left_top"],
        "right_top": snapshot["right_top"],
    }


def resize_shared(snapshot: Any, new_capacity: Any) -> dict[str, Any]:
    """按新容量迁移共享栈快照；容量不足时保留原快照等待选择。"""
    if type(new_capacity) is not int or not 1 <= new_capacity <= MAX_CAPACITY:
        _fail(ERR_CAPACITY)
    _validate_snapshot(snapshot)

    cells = snapshot["cells"]
    capacity = len(cells)
    left_top = snapshot["left_top"]
    right_top = snapshot["right_top"]
    left_count = left_top + 1
    right_count = capacity - right_top
    required = left_count + right_count

    if required > new_capacity:
        return {
            "status": "needs_choice",
            "required": required,
            "snapshot": _copy_snapshot(snapshot),
        }

    resized = [None] * new_capacity
    for index in range(left_count):
        resized[index] = cells[index]
    new_right_top = new_capacity - right_count
    for offset in range(right_count):
        resized[new_right_top + offset] = cells[right_top + offset]

    return {
        "status": "ready",
        "required": required,
        "snapshot": {
            "cells": resized,
            "left_top": left_top,
            "right_top": new_right_top,
        },
    }

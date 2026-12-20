"""共享栈状态跨版本快照字段迁移，全部为纯函数，不接触持久化。"""
from __future__ import annotations

import re
from typing import Any

from app.services.visual_shared_resize import MAX_ABS_INT, resize_shared

SHARED_STATE_SCHEMA = "shared.stack.v1"
RUNTIME_VERSION = "2"
STATE_FIELDS = ("cells", "left", "right", "accepted", "removed")
MAX_CAPACITY = 16
_FIELD_NAME = re.compile(r"[a-zA-Z]\w{0,48}", re.ASCII)


def _incompatible() -> dict[str, Any]:
    return {"status": "incompatible", "required": None, "snapshot": None}


def _is_safe_int(value: Any) -> bool:
    return type(value) is int and -MAX_ABS_INT <= value <= MAX_ABS_INT


def _validate_mapping(spec: Any) -> tuple[int, dict[str, str]] | None:
    if type(spec) is not dict:
        return None
    capacity = spec.get("capacity")
    if type(capacity) is not int or not 1 <= capacity <= MAX_CAPACITY:
        return None
    names: dict[str, str] = {}
    for field in STATE_FIELDS:
        name = spec.get(field)
        if not isinstance(name, str) or not _FIELD_NAME.fullmatch(name):
            return None
        names[field] = name
    if len(set(names.values())) != len(names):
        return None
    return capacity, names


def _artifact_mapping(artifact: Any) -> tuple[int, dict[str, str]] | None:
    if type(artifact) is not dict:
        return None
    schema = artifact.get("state_schema")
    if type(schema) is not str or schema != SHARED_STATE_SCHEMA:
        return None
    runtime_version = artifact.get("runtime_version")
    if type(runtime_version) is not str or runtime_version != RUNTIME_VERSION:
        return None
    if "shared_stack" not in artifact:
        return None
    return _validate_mapping(artifact["shared_stack"])


def _valid_cells(value: Any, capacity: int) -> bool:
    if type(value) is not list or len(value) != capacity:
        return False
    return all(item is None or _is_safe_int(item) for item in value)


def transfer_shared(old_artifact: Any, new_artifact: Any, snapshot: Any) -> dict[str, Any]:
    """按新旧 shared_stack 映射迁移共享栈快照，不修改任何输入。"""
    old_spec = _artifact_mapping(old_artifact)
    new_spec = _artifact_mapping(new_artifact)
    if old_spec is None or new_spec is None:
        return _incompatible()
    old_capacity, old_names = old_spec
    new_capacity, new_names = new_spec

    if type(snapshot) is not dict or set(snapshot.keys()) != set(old_names.values()):
        return _incompatible()

    cells = snapshot[old_names["cells"]]
    left_top = snapshot[old_names["left"]]
    right_top = snapshot[old_names["right"]]
    accepted = snapshot[old_names["accepted"]]
    removed = snapshot[old_names["removed"]]

    if not _valid_cells(cells, old_capacity):
        return _incompatible()
    if type(accepted) is not bool:
        return _incompatible()
    if removed is not None and not _is_safe_int(removed):
        return _incompatible()
    if accepted is False and removed is not None:
        return _incompatible()

    try:
        migrated = resize_shared(
            {"cells": list(cells), "left_top": left_top, "right_top": right_top},
            new_capacity,
        )
    except ValueError:
        return _incompatible()

    if migrated["status"] == "needs_choice":
        return {"status": "needs_choice", "required": migrated["required"], "snapshot": None}
    if migrated["status"] != "ready":
        return _incompatible()

    resized = migrated["snapshot"]
    return {
        "status": "ready",
        "required": migrated["required"],
        "snapshot": {
            new_names["cells"]: list(resized["cells"]),
            new_names["left"]: resized["left_top"],
            new_names["right"]: resized["right_top"],
            new_names["accepted"]: accepted,
            new_names["removed"]: removed,
        },
    }

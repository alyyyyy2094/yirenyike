"""应用档案、功能保持、版本比较与自动回归选择。所有函数均为纯函数。"""
from __future__ import annotations

import math
from typing import Any

REQUIREMENT_LIMIT = 24
ORACLE_FIELDS = ("scope", "sha256", "case_count", "reference_count", "basis")
ORACLE_STRING_FIELDS = ("scope", "sha256", "basis")
ORACLE_INT_FIELDS = ("case_count", "reference_count")
REQUIREMENT_KEYS = ("required", "excluded", "required_actions")
ARCHIVE_REQUIRED_KEYS = (
    "goal",
    "required",
    "excluded",
    "convention",
    "required_actions",
    "state_schema",
    "oracle",
    "incomplete",
)


def _fail(message: str) -> None:
    raise ValueError(message)


def _clone_json(value: Any) -> Any:
    if value is None or type(value) is bool:
        return value
    if type(value) is str:
        return value
    if type(value) is int:
        return value
    if type(value) is float:
        if not math.isfinite(value):
            _fail("输入包含非有限数值")
        return value
    if type(value) is list:
        return [_clone_json(item) for item in value]
    if type(value) is dict:
        result = {}
        for key, item in value.items():
            if type(key) is not str:
                _fail("对象键必须是字符串")
            result[key] = _clone_json(item)
        return result
    _fail("输入不是可 JSON 序列化的数据")


def _require_dict(value: Any, label: str) -> dict[str, Any]:
    if type(value) is not dict:
        _fail(f"{label} 必须是对象")
    return value


def _require_str(value: Any, label: str) -> str:
    if type(value) is not str:
        _fail(f"{label} 必须是字符串")
    return value


def _require_bool(value: Any, label: str) -> bool:
    if type(value) is not bool:
        _fail(f"{label} 必须是布尔值")
    return value


def _require_str_list(value: Any, label: str) -> list[str]:
    if type(value) is not list:
        _fail(f"{label} 必须是字符串数组")
    result = []
    for item in value:
        if type(item) is not str:
            _fail(f"{label} 必须只包含字符串")
        result.append(item)
    return result


def _require_positive_int(value: Any, label: str) -> int:
    if type(value) is not int or value <= 0:
        _fail(f"{label} 必须是正整数")
    return value


def _require_count(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        _fail(f"{label} 必须是非负整数")
    return value


def _filter_oracle(value: Any) -> dict[str, Any]:
    oracle = _require_dict(value, "oracle")
    result: dict[str, Any] = {}
    for field in ORACLE_FIELDS:
        if field not in oracle:
            continue
        if field in ORACLE_STRING_FIELDS:
            result[field] = _require_str(oracle[field], f"oracle.{field}")
        else:
            result[field] = _require_count(oracle[field], f"oracle.{field}")
    return result


def _oracle_complete(oracle: dict[str, Any]) -> bool:
    if any(field not in oracle for field in ORACLE_FIELDS):
        return False
    for field in ORACLE_STRING_FIELDS:
        if type(oracle[field]) is not str or not oracle[field].strip():
            return False
    for field in ORACLE_INT_FIELDS:
        if type(oracle[field]) is not int or oracle[field] < 0:
            return False
    return True


def _read_field(
    source: dict[str, Any], key: str, default: Any, kind: str
) -> tuple[Any, bool]:
    if key not in source:
        return default, True
    value = source[key]
    if kind == "str":
        return _require_str(value, key), False
    return _require_str_list(value, key), False


def archive_from_detail(detail: Any) -> dict[str, Any]:
    """从单版本 detail 投影最小档案，不复制制品、快照、来源、账号或凭据。"""
    detail = _require_dict(detail, "detail")
    if "version" not in detail:
        _fail("detail 缺少 version")
    version = _require_positive_int(detail["version"], "version")
    incomplete = False

    verification = detail.get("verification")
    if verification is None:
        verification = {}
        incomplete = True
    else:
        verification = _require_dict(verification, "verification")

    intent_value = verification.get("intent")
    if intent_value is None:
        intent: dict[str, Any] = {}
        incomplete = True
    else:
        intent = _require_dict(intent_value, "intent")

    slot_value = verification.get("slot")
    if slot_value is None:
        slot: dict[str, Any] = {}
        incomplete = True
    else:
        slot = _require_dict(slot_value, "slot")

    oracle_value = verification.get("oracle")
    if oracle_value is None:
        oracle: dict[str, Any] = {}
        incomplete = True
    else:
        oracle = _filter_oracle(oracle_value)
        if not _oracle_complete(oracle):
            incomplete = True

    goal, goal_missing = _read_field(intent, "goal", "", "str")
    required, required_missing = _read_field(intent, "required", [], "list")
    excluded, excluded_missing = _read_field(intent, "excluded", [], "list")
    convention, convention_missing = _read_field(intent, "convention", "", "str")
    required_actions, actions_missing = _read_field(
        slot, "required_actions", [], "list"
    )
    state_schema, schema_missing = _read_field(slot, "state_schema", "", "str")
    if (
        goal_missing
        or required_missing
        or excluded_missing
        or convention_missing
        or actions_missing
        or schema_missing
        or not goal.strip()
        or not convention.strip()
        or not state_schema.strip()
    ):
        incomplete = True

    return {
        "version": version,
        "goal": goal,
        "required": list(required),
        "excluded": list(excluded),
        "convention": convention,
        "required_actions": list(required_actions),
        "state_schema": state_schema,
        "oracle": dict(oracle),
        "incomplete": incomplete,
    }


def _validate_requirements_projection(previous: Any) -> dict[str, Any]:
    previous = _require_dict(previous, "previous")
    for key in ("required", "excluded", "convention", "required_actions"):
        if key not in previous:
            _fail("previous 缺少必要字段")
    required = _require_str_list(previous["required"], "previous.required")
    excluded = _require_str_list(previous["excluded"], "previous.excluded")
    convention = _require_str(previous["convention"], "previous.convention")
    actions = _require_str_list(
        previous["required_actions"], "previous.required_actions"
    )
    for values in (required, excluded, actions):
        if len(values) > REQUIREMENT_LIMIT:
            _fail("需求数组超过协议容量")
    return {
        "required": required,
        "excluded": excluded,
        "convention": convention,
        "required_actions": actions,
    }


def merge_requirements(
    previous: Any, intent: Any, slot: Any
) -> dict[str, dict[str, Any]]:
    """按现有继承规则合并需求，返回独立副本且不修改输入。"""
    projection = _validate_requirements_projection(previous)
    intent_dict = _clone_json(_require_dict(intent, "intent"))
    slot_dict = _clone_json(_require_dict(slot, "slot"))

    supersedes = (
        _require_str_list(intent_dict["supersedes"], "supersedes")
        if "supersedes" in intent_dict
        else []
    )
    if len(supersedes) > REQUIREMENT_LIMIT:
        _fail("需求数组超过协议容量")
    removed = set(supersedes)
    known = {projection["convention"]}
    for key in REQUIREMENT_KEYS:
        known.update(projection[key])
    if removed - known:
        _fail("替代项不属于基版")

    targets = {
        "required": intent_dict,
        "excluded": intent_dict,
        "required_actions": slot_dict,
    }
    for key in REQUIREMENT_KEYS:
        target = targets[key]
        if key in target:
            new_items = _require_str_list(target[key], key)
            if len(new_items) > REQUIREMENT_LIMIT:
                _fail("需求数组超过协议容量")
        else:
            new_items = []
        kept = [item for item in projection[key] if item not in removed]
        merged = list(dict.fromkeys(kept + new_items))
        if len(merged) > REQUIREMENT_LIMIT:
            _fail("合并后需求超过协议容量")
        target[key] = merged

    if "convention" in intent_dict:
        _require_str(intent_dict["convention"], "convention")
    excluded_values = set(intent_dict["excluded"])
    if excluded_values & (
        set(intent_dict["required"]) | set(slot_dict["required_actions"])
    ):
        _fail("保留与排除要求冲突")

    old_convention = projection["convention"]
    if (
        old_convention
        and old_convention not in removed
        and old_convention != intent_dict.get("convention")
    ):
        _fail("未明确替代原算法约定")

    return {"intent": intent_dict, "slot": slot_dict}


def _validate_archive(archive: Any, label: str) -> dict[str, Any]:
    archive = _require_dict(archive, label)
    if "version" in archive:
        _require_positive_int(archive["version"], f"{label}.version")
    for key in ARCHIVE_REQUIRED_KEYS:
        if key not in archive:
            _fail(f"{label} 缺少必要字段")
    goal = _require_str(archive["goal"], f"{label}.goal")
    required = _require_str_list(archive["required"], f"{label}.required")
    excluded = _require_str_list(archive["excluded"], f"{label}.excluded")
    convention = _require_str(archive["convention"], f"{label}.convention")
    required_actions = _require_str_list(
        archive["required_actions"], f"{label}.required_actions"
    )
    state_schema = _require_str(archive["state_schema"], f"{label}.state_schema")
    oracle = _filter_oracle(archive["oracle"])
    incomplete = _require_bool(archive["incomplete"], f"{label}.incomplete")
    return {
        "goal": goal,
        "required": required,
        "excluded": excluded,
        "convention": convention,
        "required_actions": required_actions,
        "state_schema": state_schema,
        "oracle": oracle,
        "incomplete": incomplete,
    }


def _ordered_missing(source: list[str], other: list[str]) -> list[str]:
    other_set = set(other)
    seen: set[str] = set()
    result = []
    for item in source:
        if item in other_set or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def compare_archives(before: Any, after: Any) -> dict[str, Any]:
    """比较两个档案的有序增删与关键字段变化，缺证据标 incomplete。"""
    left = _validate_archive(before, "before")
    right = _validate_archive(after, "after")
    added = {
        key: _ordered_missing(right[key], left[key]) for key in REQUIREMENT_KEYS
    }
    removed = {
        key: _ordered_missing(left[key], right[key]) for key in REQUIREMENT_KEYS
    }
    incomplete = bool(
        left["incomplete"]
        or right["incomplete"]
        or not _oracle_complete(left["oracle"])
        or not _oracle_complete(right["oracle"])
    )
    return {
        "added": added,
        "removed": removed,
        "goal_changed": left["goal"] != right["goal"],
        "convention_changed": left["convention"] != right["convention"],
        "schema_changed": left["state_schema"] != right["state_schema"],
        "incomplete": incomplete,
    }


def _validate_history(history: Any) -> list[dict[str, Any]]:
    if type(history) is not list:
        _fail("history 必须是数组")
    parsed = []
    seen: set[str] = set()
    for entry in history:
        entry = _require_dict(entry, "历史用例")
        for key in ("id", "features", "core"):
            if key not in entry:
                _fail("历史用例缺少必要字段")
        case_id = _require_str(entry["id"], "历史用例 id")
        if not case_id.strip():
            _fail("历史用例 id 不能为空")
        if case_id in seen:
            _fail("历史测试用例 ID 重复")
        seen.add(case_id)
        features = _require_str_list(entry["features"], "历史用例 features")
        core = _require_bool(entry["core"], "历史用例 core")
        parsed.append({"id": case_id, "features": features, "core": core})
    return parsed


def _inspect_plan_archive(
    archive: Any, label: str
) -> tuple[dict[str, Any] | None, str | None]:
    if archive is None:
        return None, "missing_archive"
    if type(archive) is not dict:
        _fail(f"{label} 必须是对象")
    if archive == {}:
        return None, "missing_archive"
    if "incomplete" in archive and type(archive["incomplete"]) is not bool:
        _fail(f"{label}.incomplete 必须是布尔值")
    if archive.get("incomplete") is True:
        for key in ("goal", "convention", "state_schema"):
            if key in archive and type(archive[key]) is not str:
                _fail(f"{label}.{key} 必须是字符串")
        for key in REQUIREMENT_KEYS:
            if key in archive:
                _require_str_list(archive[key], f"{label}.{key}")
        if "oracle" in archive:
            _filter_oracle(archive["oracle"])
        if "version" in archive:
            _require_positive_int(archive["version"], f"{label}.version")
        return None, "incomplete_archive"
    validated = _validate_archive(archive, label)
    if not _oracle_complete(validated["oracle"]):
        return validated, "incomplete_archive"
    return validated, None


def plan_regression(
    before: Any,
    after: Any,
    history: Any,
    approved_removals: Any,
) -> dict[str, Any]:
    """选择 blocked/full/targeted 回归集，不执行测试。"""
    cases = _validate_history(history)
    if type(approved_removals) is not list:
        _fail("approved_removals 必须是字符串数组")
    approved = []
    for item in approved_removals:
        if type(item) is not str:
            _fail("approved_removals 必须只包含字符串")
        approved.append(item)
    approved_set = set(approved)

    left, left_block = _inspect_plan_archive(before, "before")
    right, right_block = _inspect_plan_archive(after, "after")

    if left is not None:
        known_items: set[str] = set()
        for key in REQUIREMENT_KEYS:
            known_items.update(left[key])
        if approved_set - known_items:
            _fail("存在未知授权项")

    reasons: list[str] = []
    if "missing_archive" in (left_block, right_block):
        reasons.append("missing_archive")
    if "incomplete_archive" in (left_block, right_block):
        reasons.append("incomplete_archive")
    if not cases:
        reasons.append("missing_test_evidence")

    if left is None or right is None or left_block is not None or right_block is not None:
        if reasons:
            return {
                "mode": "blocked",
                "case_ids": [],
                "unapproved": [],
                "review_ids": [],
                "reasons": reasons,
            }
        return {
            "mode": "blocked",
            "case_ids": [],
            "unapproved": [],
            "review_ids": [],
            "reasons": ["missing_archive"],
        }

    comparison = compare_archives(left, right)
    removed_items: list[str] = []
    seen_removed: set[str] = set()
    for key in REQUIREMENT_KEYS:
        for item in comparison["removed"][key]:
            if item not in seen_removed:
                seen_removed.add(item)
                removed_items.append(item)
    unapproved = [item for item in removed_items if item not in approved_set]
    if unapproved:
        reasons.append("unapproved_removals")

    if not cases:
        return {
            "mode": "blocked",
            "case_ids": [],
            "unapproved": unapproved,
            "review_ids": [],
            "reasons": reasons,
        }
    if unapproved:
        return {
            "mode": "blocked",
            "case_ids": [],
            "unapproved": unapproved,
            "review_ids": [],
            "reasons": reasons,
        }

    removed_set = set(removed_items)
    review_ids = [
        case["id"]
        for case in cases
        if removed_set & set(case["features"])
    ]
    functional_change = any(
        comparison["added"][key] or comparison["removed"][key]
        for key in REQUIREMENT_KEYS
    )
    full_reasons = []
    if comparison["goal_changed"]:
        full_reasons.append("goal_changed")
    if comparison["convention_changed"]:
        full_reasons.append("convention_changed")
    if comparison["schema_changed"]:
        full_reasons.append("schema_changed")
    if functional_change:
        full_reasons.append("functional_change")

    if full_reasons:
        return {
            "mode": "full",
            "case_ids": [case["id"] for case in cases],
            "unapproved": [],
            "review_ids": review_ids,
            "reasons": full_reasons,
        }

    core_ids = [case["id"] for case in cases if case["core"]]
    if core_ids:
        return {
            "mode": "targeted",
            "case_ids": core_ids,
            "unapproved": [],
            "review_ids": [],
            "reasons": ["core_cases_only"],
        }
    return {
        "mode": "full",
        "case_ids": [case["id"] for case in cases],
        "unapproved": [],
        "review_ids": [],
        "reasons": ["no_core_cases"],
    }

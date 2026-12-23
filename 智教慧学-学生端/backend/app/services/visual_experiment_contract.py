"""W14 C 实验模型契约的纯校验模块：零模型、零网络、零数据库。"""
from __future__ import annotations

import copy
import json
import re
from typing import Any

EXPERIMENT_CONTRACT_SCHEMA = "visual_w14_c_model_contract.v1"
_CONTRACT_KEYS = frozenset({
    "schema", "topic", "topic_id", "spec_digest", "snapshot_fields",
    "initial_snapshot", "allowed_expected_fields", "semantic_cases",
})
_SNAPSHOT_FIELD_KEYS = frozenset({"kind", "item_kind", "nullable", "meaning"})
_CONTRACT_KINDS = frozenset({"number", "string", "boolean", "array", "object", "mixed"})
_CONTRACT_NAME = re.compile(r"^[a-zA-Z][a-zA-Z0-9_]{0,48}$")
_CONTRACT_CASE_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_DIGEST = re.compile(r"^[a-f0-9]{64}$")


def _check_snapshot_size(initial: dict) -> None:
    try:
        if len(json.dumps(initial, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 4096:
            raise ValueError("实验契约初始快照过大")
    except (TypeError, ValueError):
        raise ValueError("实验契约初始快照非法") from None


def validate_experiment_contract(contract: Any) -> dict[str, Any]:
    """校验 C 实验请求中的模型契约；只允许固定字段和受限值，异常不含原文。"""
    if type(contract) is not dict or set(contract) != _CONTRACT_KEYS:
        raise ValueError("实验契约字段非法")
    if contract["schema"] != EXPERIMENT_CONTRACT_SCHEMA:
        raise ValueError("实验契约版本非法")
    if (type(contract["topic"]) is not str or not 1 <= len(contract["topic"]) <= 80
            or type(contract["topic_id"]) is not str
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", contract["topic_id"])):
        raise ValueError("实验契约主题非法")
    if type(contract["spec_digest"]) is not str or not _DIGEST.fullmatch(contract["spec_digest"]):
        raise ValueError("实验契约规格摘要非法")
    fields = contract["snapshot_fields"]
    if type(fields) is not dict or not 1 <= len(fields) <= 16:
        raise ValueError("实验契约快照字段非法")
    for name, spec in fields.items():
        if type(name) is not str or not _CONTRACT_NAME.fullmatch(name):
            raise ValueError("实验契约快照字段名非法")
        if type(spec) is not dict or not {"kind", "meaning"} <= set(spec) <= _SNAPSHOT_FIELD_KEYS:
            raise ValueError("实验契约快照字段定义非法")
        if spec["kind"] not in _CONTRACT_KINDS:
            raise ValueError("实验契约快照类型非法")
        if (type(spec["meaning"]) is not str or not 1 <= len(spec["meaning"]) <= 160):
            raise ValueError("实验契约快照说明非法")
        if "nullable" in spec and type(spec["nullable"]) is not bool:
            raise ValueError("实验契约可空标记非法")
        if "item_kind" in spec and (spec["kind"] != "array" or spec["item_kind"] not in _CONTRACT_KINDS):
            raise ValueError("实验契约数组元素类型非法")
    initial = contract["initial_snapshot"]
    if type(initial) is not dict or not set(initial) <= set(fields):
        raise ValueError("实验契约初始快照非法")
    _check_snapshot_size(initial)
    allowed = contract["allowed_expected_fields"]
    if (type(allowed) is not list or not 1 <= len(allowed) <= 16
            or any(type(item) is not str or item not in fields for item in allowed)
            or len(set(allowed)) != len(allowed)):
        raise ValueError("实验契约预期字段非法")
    cases = contract["semantic_cases"]
    if type(cases) is not list or not 1 <= len(cases) <= 8:
        raise ValueError("实验契约语义用例非法")
    names = []
    for case in cases:
        if (type(case) is not dict or set(case) != {"name", "description"}
                or type(case["name"]) is not str or not _CONTRACT_CASE_NAME.fullmatch(case["name"])
                or type(case["description"]) is not str
                or not 1 <= len(case["description"]) <= 240):
            raise ValueError("实验契约语义用例条目非法")
        names.append(case["name"])
    if len(set(names)) != len(names):
        raise ValueError("实验契约语义用例名称重复")
    return copy.deepcopy(contract)


def bind_initial_snapshot(spec: dict, raw: dict, *, trace: dict | None = None) -> dict:
    """从已校验的预检轨迹或同一教学规格补齐生成快照，不改写调用方输入。"""
    from app.services import visual_teaching_spec as teaching
    from app.services import visual_w14_contracts as contracts

    contract = validate_experiment_contract(raw)
    digest = trace["spec_digest"] if trace is not None else contracts.teaching_spec_digest(spec)
    if contract["spec_digest"] != digest:
        raise ValueError("实验契约与教学规格摘要不一致")
    state = teaching.derive_initial_state(spec, trace=trace)
    fields = contract["snapshot_fields"]
    if not fields.keys() <= state.keys():
        raise ValueError("实验快照字段未在教学规格中声明")
    # 复位和拒绝事件的专用值不能提前暴露为普通初态。
    snapshot = {key: state[key] for key in fields
                if spec["observables"][key]["timing"] not in ("restore", "on_rejection", "initial")}
    for key, value in contract["initial_snapshot"].items():
        if key not in snapshot or not teaching._same_value(snapshot[key], value):
            raise ValueError("实验契约初态与教学规格不一致")
    _check_snapshot_size(snapshot)
    contract["initial_snapshot"] = copy.deepcopy(snapshot)
    return contract

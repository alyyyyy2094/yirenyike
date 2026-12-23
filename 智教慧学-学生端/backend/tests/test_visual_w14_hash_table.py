"""W14 hash_table 语义族测试：线性探测哈希表 + tombstone 删除标记冻结接口。

零模型、零网络、零容器、零数据库、零文件写入；只读冻结规格与扩展夹具，仅通过
evaluate_teaching_spec / independent_property_checks / validate_teaching_spec 等公开入口
验证：固定容量槽表初态、key % capacity 哈希与线性探测、tombstone 继续查找与复用、
同键更新不产生重复键且不清理 tombstone、缺失与满容量拒绝保持完整状态、reset 恢复初态、
独立属性检查与篡改检测、既有语义族回归，以及 4 冻结 + 10 扩展 = 14 主题 × 7 场景 = 98
场景的零付费扩展矩阵。
"""
import copy
import json
import re

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_extension as extension

HASH_FAMILY = "hash_table"
CAPACITY = 5
SEMANTICS_KEYS = frozenset({"family", "capacity", "hash", "collision", "deleted"})

STATE_FIELDS = (
    "capacity", "states", "keys", "values", "size", "tombstone_count",
    "last_result", "last_action", "probes", "probe_count",
)
INITIAL_FIELDS = ("initial_states", "initial_keys", "initial_values")
REJECTION_FIELDS = (
    "states_on_rejection", "keys_on_rejection", "values_on_rejection",
)
ALL_OBSERVED_FIELDS = STATE_FIELDS + INITIAL_FIELDS + REJECTION_FIELDS

SLOT_CHECK_CODES = frozenset({
    "hash_slots_valid",
    "hash_size_tombstones_consistent",
    "hash_occupied_keys_unique",
    "hash_present_keys_findable",
    "hash_probes_valid",
})
STATE_MATCH_CODE = "hash_state_matches_semantics"
MONOTONIC_CODE = "hash_probe_count_monotonic"
RESET_CODE = "hash_reset_restores_initial"
HASH_CHECK_CODES = SLOT_CHECK_CODES | {STATE_MATCH_CODE, MONOTONIC_CODE, RESET_CODE}

# 与具体语义族无关的通用结构检查码：篡改后不得只剩这些通用检查失败。
GENERIC_CHECK_CODES = frozenset({
    "step_state_matches_expected",
    "step_observables_match_state",
    "step_accepted_matches_expected",
    "step_violation_matches",
    "accepted_count_matches_expected",
    "spec_trace_digest_matches",
    "initial_state_matches_expected",
    "terminal_state_matches_expected",
    "trace_step_structure_valid",
    "trace_action_declared",
    "trace_action_valid",
    "trace_violations_valid",
    "rejection_preserves_state",
    "rejection_side_effects_absent",
})


# ---------------------------------------------------------------------------
# 一、规格构造与独立参考模型
# ---------------------------------------------------------------------------

def _insert(key, value):
    return {"action": "insert", "args": {"key": key, "value": value}}


def _find(key):
    return {"action": "find", "args": {"key": key}}


def _delete(key):
    return {"action": "delete", "args": {"key": key}}


def _reset():
    return {"action": "reset", "args": {}}


def _empty_state_view(capacity=CAPACITY):
    """初态在 after_action 视角下的 10 个可观察字段。"""
    full = _empty_initial_state(capacity)
    return {name: copy.deepcopy(full[name]) for name in STATE_FIELDS}


def _empty_initial_state(capacity=CAPACITY):
    """冻结空表初态：全 empty 槽、全 null 键值、全部计数与最近结果归零。"""
    return {
        "capacity": capacity,
        "states": ["empty"] * capacity,
        "keys": [None] * capacity,
        "values": [None] * capacity,
        "size": 0,
        "tombstone_count": 0,
        "last_result": None,
        "last_action": "init",
        "probes": [],
        "probe_count": 0,
        "initial_states": ["empty"] * capacity,
        "initial_keys": [None] * capacity,
        "initial_values": [None] * capacity,
    }


def _hash_observables():
    return {
        "capacity": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "固定槽位容量",
        },
        "states": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action",
            "meaning": "每个槽的状态：empty / occupied / tombstone",
        },
        "keys": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "after_action",
            "meaning": "槽内非负整数键；空槽与删除标记为 null",
        },
        "values": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "after_action",
            "meaning": "槽内字符串值；空槽与删除标记为 null",
        },
        "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "tombstone_count": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "当前删除标记槽数量",
        },
        "last_result": {
            "kind": "string", "nullable": True, "compare": "exact",
            "timing": "after_action",
            "meaning": "最近一次成功操作的结果值：更新/插入/查找/删除的 value",
        },
        "last_action": {
            "kind": "string", "compare": "exact", "timing": "after_action",
            "meaning": "最近一次成功操作的固定动作类型：init/insert/update/find/delete",
        },
        "probes": {
            "kind": "array", "item_kind": "number", "compare": "exact",
            "timing": "after_action",
            "meaning": "最近一次成功操作访问的槽下标序列",
        },
        "probe_count": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "累计访问槽数，仅在成功操作后按本次访问长度递增",
        },
        "initial_states": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态槽状态",
        },
        "initial_keys": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态槽键",
        },
        "initial_values": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "initial", "meaning": "冻结初态槽值",
        },
        "states_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的槽状态",
        },
        "keys_on_rejection": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的槽键",
        },
        "values_on_rejection": {
            "kind": "array", "item_kind": "mixed", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的槽值",
        },
    }


def _rejection_block():
    return {
        "preserves_state": True,
        "feedback_required": True,
        "observables": list(STATE_FIELDS) + list(REJECTION_FIELDS),
    }


def hash_spec(capacity=CAPACITY):
    """按冻结接口构造 hash_table 规格（mod 哈希 + 线性探测 + tombstone，默认容量 5）。"""
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "hash_table_tombstone_demo",
        "source": {
            "origin": "clarified_default",
            "references": ["W14 hash_table 语义族合成教学规格（线性探测 + tombstone）"],
        },
        "semantics": {
            "family": HASH_FAMILY,
            "capacity": capacity,
            "hash": "mod",
            "collision": "linear_probe",
            "deleted": "tombstone",
        },
        "initial_state": _empty_initial_state(capacity),
        "actions": [
            {
                "name": "insert",
                "kind": "mutation",
                "params": [
                    {"name": "key", "kind": "number", "required": True},
                    {"name": "value", "kind": "string", "required": True},
                ],
                "preconditions": ["表未满或存在同键/删除标记可复用"],
                "completion": {
                    "timing": "after_action", "observables": list(STATE_FIELDS),
                },
                "rejection": _rejection_block(),
            },
            {
                "name": "find",
                "kind": "query",
                "params": [{"name": "key", "kind": "number", "required": True}],
                "preconditions": ["键存在于可探测路径上"],
                "completion": {
                    "timing": "after_action", "observables": list(STATE_FIELDS),
                },
                "rejection": _rejection_block(),
            },
            {
                "name": "delete",
                "kind": "mutation",
                "params": [{"name": "key", "kind": "number", "required": True}],
                "preconditions": ["键存在"],
                "completion": {
                    "timing": "after_action", "observables": list(STATE_FIELDS),
                },
                "rejection": _rejection_block(),
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {
                    "timing": "restore", "observables": list(STATE_FIELDS),
                },
            },
        ],
        "observables": _hash_observables(),
        "invariants": [
            {"id": "hash_slots_valid",
             "check": "槽状态与键值类型一致：empty/tombstone 无键值，occupied 为非负整数键与非空字符串值",
             "observables": ["states", "keys", "values"]},
            {"id": "hash_size_tombstones_consistent",
             "check": "size 等于占用槽数，tombstone_count 等于删除标记数，二者之和不超过容量",
             "observables": ["states", "size", "tombstone_count"]},
            {"id": "hash_occupied_keys_unique",
             "check": "占用槽中不存在重复键",
             "observables": ["states", "keys"]},
            {"id": "hash_present_keys_findable",
             "check": "每个占用键从 key % capacity 线性探测都能在遇到 empty 之前找到",
             "observables": ["states", "keys", "capacity"]},
            {"id": "hash_probes_valid",
             "check": "probes 为合法不重复下标序列且 probe_count 累计不少于本次长度",
             "observables": ["probes", "probe_count"]},
        ],
        "acceptance": [
            {"id": "hash_table_tombstone_c1",
             "check": "冲突探测、删除标记继续查找与复用、同键更新、缺失拒绝、满容量拒绝与复位均符合约定",
             "observables": list(STATE_FIELDS)},
        ],
        "presentation": {"layout": "slots", "show_feedback": True},
        "compatibility": {"state_schema": "hash_table_tombstone.v1"},
    }


def _simulate_hash(capacity, actions):
    """按冻结规则独立演算：不调用被测引擎，返回初始视图与每步期望状态。"""
    model = {
        "states": ["empty"] * capacity,
        "keys": [None] * capacity,
        "values": [None] * capacity,
        "size": 0,
        "tombstone_count": 0,
        "last_result": None,
        "last_action": "init",
        "probes": [],
        "probe_count": 0,
    }

    def view():
        snapshot = {"capacity": capacity}
        for name in ("states", "keys", "values"):
            snapshot[name] = list(model[name])
        for name in ("size", "tombstone_count", "last_result", "last_action"):
            snapshot[name] = model[name]
        snapshot["probes"] = list(model["probes"])
        snapshot["probe_count"] = model["probe_count"]
        return snapshot

    initial = view()
    steps = []
    for raw in actions:
        name = raw["action"]
        args = raw.get("args", {})
        accepted = True
        code = None
        if name == "reset":
            model.update({
                "states": ["empty"] * capacity,
                "keys": [None] * capacity,
                "values": [None] * capacity,
                "size": 0,
                "tombstone_count": 0,
                "last_result": None,
                "last_action": "init",
                "probes": [],
                "probe_count": 0,
            })
        elif name == "insert":
            key = args["key"]
            value = args["value"]
            visited = []
            first_tombstone = None
            index = key % capacity
            placed = False
            for _ in range(capacity):
                visited.append(index)
                slot_state = model["states"][index]
                if slot_state == "occupied":
                    if model["keys"][index] == key:
                        model["values"][index] = value
                        model["last_action"] = "update"
                        model["last_result"] = value
                        placed = True
                        break
                elif slot_state == "tombstone":
                    if first_tombstone is None:
                        first_tombstone = index
                else:
                    if first_tombstone is None:
                        target = index
                    else:
                        target = first_tombstone
                        model["tombstone_count"] -= 1
                    model["states"][target] = "occupied"
                    model["keys"][target] = key
                    model["values"][target] = value
                    model["size"] += 1
                    model["last_action"] = "insert"
                    model["last_result"] = value
                    placed = True
                    break
                index = (index + 1) % capacity
            if placed:
                model["probes"] = visited
                model["probe_count"] += len(visited)
            elif first_tombstone is not None:
                model["states"][first_tombstone] = "occupied"
                model["keys"][first_tombstone] = key
                model["values"][first_tombstone] = value
                model["size"] += 1
                model["tombstone_count"] -= 1
                model["last_action"] = "insert"
                model["last_result"] = value
                model["probes"] = visited
                model["probe_count"] += len(visited)
            else:
                accepted = False
                code = "capacity_full"
        else:
            key = args["key"]
            visited = []
            index = key % capacity
            found = False
            for _ in range(capacity):
                visited.append(index)
                slot_state = model["states"][index]
                if slot_state == "empty":
                    break
                if slot_state == "occupied" and model["keys"][index] == key:
                    found = True
                    old_value = model["values"][index]
                    if name == "find":
                        model["last_action"] = "find"
                        model["last_result"] = old_value
                    else:
                        model["states"][index] = "tombstone"
                        model["keys"][index] = None
                        model["values"][index] = None
                        model["size"] -= 1
                        model["tombstone_count"] += 1
                        model["last_action"] = "delete"
                        model["last_result"] = old_value
                    break
                index = (index + 1) % capacity
            if found:
                model["probes"] = visited
                model["probe_count"] += len(visited)
            else:
                accepted = False
                code = "key_not_found"
        steps.append({"accepted": accepted, "code": code, "state": view()})
    return initial, steps


# ---------------------------------------------------------------------------
# 通用求值与断言辅助
# ---------------------------------------------------------------------------

def _trace(spec, actions):
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    contracts.validate_semantic_trace(trace, spec)
    return trace


def _view(state, fields=STATE_FIELDS):
    return {name: copy.deepcopy(state[name]) for name in fields}


def _full_view(state):
    return _view(state, STATE_FIELDS + INITIAL_FIELDS)


def _views(trace, fields=STATE_FIELDS):
    return [_view(step["state"], fields) for step in trace["steps"]]


def _checks(spec, trace):
    checks = spec_mod.independent_property_checks(spec, trace)
    assert checks
    for item in checks:
        assert set(item) == {"code", "holds", "step"}
        assert isinstance(item["holds"], bool)
        assert item["step"] is None or type(item["step"]) is int
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,63}", item["code"])
    return checks


def _all_hold(spec, trace):
    checks = _checks(spec, trace)
    failed = [item for item in checks if item["holds"] is not True]
    assert failed == [], failed
    return checks


def _codes(spec, trace):
    return {item["code"] for item in _checks(spec, trace)}


def _failed_codes(spec, trace):
    return {item["code"] for item in _checks(spec, trace) if item["holds"] is False}


def _same_json(left, right):
    return (json.dumps(left, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            == json.dumps(right, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _all_states_of(trace):
    return [trace["initial_state"], *[step["state"] for step in trace["steps"]],
            trace["terminal_state"]]


# ---------------------------------------------------------------------------
# 二、规格与初始状态
# ---------------------------------------------------------------------------

def test_hash_table_spec_is_valid_serializable_and_immutable():
    spec = hash_spec()
    contracts.validate_teaching_spec(spec)
    spec_mod.evaluate_teaching_spec(spec, [])
    assert len(contracts.teaching_spec_digest(spec)) == 64
    assert json.loads(json.dumps(spec, ensure_ascii=False, sort_keys=True)) == spec

    semantics = spec["semantics"]
    assert set(semantics) == SEMANTICS_KEYS
    assert semantics["family"] == "hash_table"
    assert semantics["capacity"] == 5
    assert semantics["hash"] == "mod"
    assert semantics["collision"] == "linear_probe"
    assert semantics["deleted"] == "tombstone"

    for name in ALL_OBSERVED_FIELDS:
        assert name in spec["observables"], name
    timings = {name: declaration["timing"] for name, declaration in spec["observables"].items()}
    for name in ("initial_states", "initial_keys", "initial_values"):
        assert timings[name] == "initial", name
    for name in REJECTION_FIELDS:
        assert timings[name] == "on_rejection", name
    for name in STATE_FIELDS:
        assert timings[name] == "after_action", name
    for name in ("capacity", "states", "keys", "values", "size", "tombstone_count",
                 "last_result", "last_action", "probes", "probe_count"):
        assert name in spec["initial_state"], name
    assert spec["observables"]["last_result"].get("nullable") is True
    assert spec["observables"]["states"]["item_kind"] == "string"
    assert spec["observables"]["keys"]["item_kind"] == "mixed"
    assert spec["observables"]["values"]["item_kind"] == "mixed"

    action_kinds = {action["name"]: action["kind"] for action in spec["actions"]}
    assert action_kinds == {
        "insert": "mutation", "find": "query", "delete": "mutation", "reset": "reset",
    }
    for action in spec["actions"]:
        for block in ("completion", "rejection"):
            if block in action:
                assert set(action[block]["observables"]) <= set(spec["observables"])

    # 求值不得改写规格与动作序列。
    before_spec = copy.deepcopy(spec)
    actions = [
        _insert(1, "a"), _insert(6, "b"), _delete(1), _find(6), _insert(11, "c"), _reset(),
    ]
    before_actions = copy.deepcopy(actions)
    spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before_spec
    assert actions == before_actions


def test_hash_table_initial_state_is_empty_table_with_all_observable_values():
    spec = hash_spec()
    trace = _trace(spec, [])
    initial = trace["initial_state"]
    assert initial["capacity"] == 5
    assert initial["states"] == ["empty"] * 5
    assert initial["keys"] == [None] * 5
    assert initial["values"] == [None] * 5
    assert initial["size"] == 0
    assert initial["tombstone_count"] == 0
    assert initial["last_result"] is None
    assert initial["last_action"] == "init"
    assert initial["probes"] == []
    assert initial["probe_count"] == 0
    assert initial["initial_states"] == ["empty"] * 5
    assert initial["initial_keys"] == [None] * 5
    assert initial["initial_values"] == [None] * 5
    for name in ALL_OBSERVED_FIELDS:
        assert name in initial, name
    assert trace["steps"] == []
    assert trace["violations"] == []
    assert trace["terminal_state"] == initial
    assert _view(initial) == _empty_state_view()
    assert _full_view(initial) == _empty_initial_state()
    _all_hold(spec, trace)


def test_hash_table_spec_rejects_non_empty_initial_state():
    bad = hash_spec()
    bad["initial_state"]["states"][0] = "occupied"
    bad["initial_state"]["keys"][0] = 1
    bad["initial_state"]["values"][0] = "a"
    bad["initial_state"]["size"] = 1
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad, [])

    bad_initial_keys = hash_spec()
    bad_initial_keys["initial_state"]["initial_keys"] = [None, None, None, None, 0]
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_initial_keys, [])


# ---------------------------------------------------------------------------
# 三、非法参数与非法语义族
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad_args", [
    {"key": -1, "value": "a"},
    {"key": 1.5, "value": "a"},
    {"key": "1", "value": "a"},
    {"key": True, "value": "a"},
    {"key": None, "value": "a"},
    {"key": 1, "value": ""},
    {"key": 1, "value": 5},
    {"key": 1, "value": None},
    {"key": 1, "value": "x" * 65},
    {"key": 1},
    {"value": "a"},
    {"key": 1, "value": "a", "extra": 1},
])
def test_hash_table_insert_rejects_illegal_params(bad_args):
    spec = hash_spec()
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(spec, [{"action": "insert", "args": bad_args}])


@pytest.mark.parametrize("action", ["find", "delete"])
@pytest.mark.parametrize("bad_args", [{"key": -3}, {"key": 2.0}, {"key": "2"}, {"key": None}, {}])
def test_hash_table_lookup_actions_reject_illegal_key_params(action, bad_args):
    spec = hash_spec()
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(spec, [{"action": action, "args": bad_args}])


def test_hash_table_rejects_unknown_action_and_reset_args():
    spec = hash_spec()
    for action in ("resize", "peek", "Insert"):
        with pytest.raises(ValueError):
            spec_mod.evaluate_teaching_spec(spec, [{"action": action, "args": {}}])
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(spec, [{"action": "reset", "args": {"key": 1}}])
    # 合法动作序列中间出现非法参数同样拒绝。
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(spec, [_insert(1, "a"), _find(-1)])


@pytest.mark.parametrize("name,patch", [
    ("capacity_zero", {"capacity": 0}),
    ("capacity_too_large", {"capacity": 33}),
    ("capacity_string", {"capacity": "5"}),
    ("capacity_bool", {"capacity": True}),
    ("capacity_float", {"capacity": 5.0}),
    ("hash", {"hash": "double"}),
    ("collision", {"collision": "quadratic_probe"}),
    ("deleted", {"deleted": "shift"}),
])
def test_hash_table_rejects_illegal_semantics(name, patch):
    bad = hash_spec()
    bad["semantics"].update(patch)
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad, [])
    with pytest.raises(ValueError):
        spec_mod.independent_property_checks(bad, {})


def test_unknown_family_raises_value_error():
    bad_family = hash_spec()
    bad_family["semantics"]["family"] = "graph_traversal"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_family, [])

    with pytest.raises(ValueError):
        spec_mod._engine_for(hash_spec(), "unknown_family")

    # 容量边界 1..32 合法。
    for capacity in (1, 32):
        spec = hash_spec(capacity=capacity)
        trace = _trace(spec, [])
        assert trace["initial_state"]["capacity"] == capacity
        assert _full_view(trace["initial_state"]) == _empty_initial_state(capacity)


# ---------------------------------------------------------------------------
# 四、冻结验算例（容量 5）
# ---------------------------------------------------------------------------

def test_hash_table_collision_insert_and_find_frozen_example():
    spec = hash_spec()
    trace = _trace(spec, [_insert(1, "a"), _insert(6, "b"), _find(6)])
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert _views(trace) == [
        # insert(1,"a")：1 % 5 = 1 直接落位。
        {"capacity": 5, "states": ["empty", "occupied", "empty", "empty", "empty"],
         "keys": [None, 1, None, None, None], "values": [None, "a", None, None, None],
         "size": 1, "tombstone_count": 0, "last_result": "a", "last_action": "insert",
         "probes": [1], "probe_count": 1},
        # insert(6,"b")：6 % 5 = 1 冲突，访问 [1,2]，落位下标 2。
        {"capacity": 5, "states": ["empty", "occupied", "occupied", "empty", "empty"],
         "keys": [None, 1, 6, None, None], "values": [None, "a", "b", None, None],
         "size": 2, "tombstone_count": 0, "last_result": "b", "last_action": "insert",
         "probes": [1, 2], "probe_count": 3},
        # find(6)：访问 [1,2] 命中下标 2，probe_count 累计到 5。
        {"capacity": 5, "states": ["empty", "occupied", "occupied", "empty", "empty"],
         "keys": [None, 1, 6, None, None], "values": [None, "a", "b", None, None],
         "size": 2, "tombstone_count": 0, "last_result": "b", "last_action": "find",
         "probes": [1, 2], "probe_count": 5},
    ]
    assert trace["terminal_state"]["states"] == [
        "empty", "occupied", "occupied", "empty", "empty"]
    assert trace["terminal_state"]["keys"] == [None, 1, 6, None, None]
    assert trace["terminal_state"]["values"] == [None, "a", "b", None, None]
    assert trace["terminal_state"]["size"] == 2
    assert trace["terminal_state"]["tombstone_count"] == 0
    _all_hold(spec, trace)


def test_hash_table_tombstone_lookup_continues_and_reuses_slot_frozen_example():
    spec = hash_spec()
    actions = [_insert(1, "a"), _insert(6, "b"), _delete(1), _find(6), _insert(11, "c")]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert _views(trace) == [
        # insert(1,"a")。
        {"capacity": 5, "states": ["empty", "occupied", "empty", "empty", "empty"],
         "keys": [None, 1, None, None, None], "values": [None, "a", None, None, None],
         "size": 1, "tombstone_count": 0, "last_result": "a", "last_action": "insert",
         "probes": [1], "probe_count": 1},
        # insert(6,"b")。
        {"capacity": 5, "states": ["empty", "occupied", "occupied", "empty", "empty"],
         "keys": [None, 1, 6, None, None], "values": [None, "a", "b", None, None],
         "size": 2, "tombstone_count": 0, "last_result": "b", "last_action": "insert",
         "probes": [1, 2], "probe_count": 3},
        # delete(1)：槽 1 变 tombstone，键值清空。
        {"capacity": 5, "states": ["empty", "tombstone", "occupied", "empty", "empty"],
         "keys": [None, None, 6, None, None], "values": [None, None, "b", None, None],
         "size": 1, "tombstone_count": 1, "last_result": "a", "last_action": "delete",
         "probes": [1], "probe_count": 4},
        # find(6)：下标 1 为 tombstone 必须继续，下标 2 命中。
        {"capacity": 5, "states": ["empty", "tombstone", "occupied", "empty", "empty"],
         "keys": [None, None, 6, None, None], "values": [None, None, "b", None, None],
         "size": 1, "tombstone_count": 1, "last_result": "b", "last_action": "find",
         "probes": [1, 2], "probe_count": 6},
        # insert(11,"c")：11 % 5 = 1 为 tombstone → 记录 first_tomb=1 → 越过 occupied 6
        # → 下标 3 为 empty → 复用下标 1，tombstone_count 归零。
        {"capacity": 5, "states": ["empty", "occupied", "occupied", "empty", "empty"],
         "keys": [None, 11, 6, None, None], "values": [None, "c", "b", None, None],
         "size": 2, "tombstone_count": 0, "last_result": "c", "last_action": "insert",
         "probes": [1, 2, 3], "probe_count": 9},
    ]
    terminal = trace["terminal_state"]
    assert terminal["states"] == ["empty", "occupied", "occupied", "empty", "empty"]
    assert terminal["keys"] == [None, 11, 6, None, None]
    assert terminal["values"] == [None, "c", "b", None, None]
    assert terminal["size"] == 2
    assert terminal["tombstone_count"] == 0
    # 删除标记不得阻断查找，且复用后不残留 tombstone。
    assert trace["steps"][3]["state"]["last_result"] == "b"
    assert trace["steps"][3]["state"]["probes"] == [1, 2]
    _all_hold(spec, trace)


def test_hash_table_update_same_key_keeps_tombstone_frozen_example():
    spec = hash_spec()
    actions = [_insert(1, "a"), _insert(6, "b"), _delete(1), _insert(6, "B")]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert _views(trace) == [
        {"capacity": 5, "states": ["empty", "occupied", "empty", "empty", "empty"],
         "keys": [None, 1, None, None, None], "values": [None, "a", None, None, None],
         "size": 1, "tombstone_count": 0, "last_result": "a", "last_action": "insert",
         "probes": [1], "probe_count": 1},
        {"capacity": 5, "states": ["empty", "occupied", "occupied", "empty", "empty"],
         "keys": [None, 1, 6, None, None], "values": [None, "a", "b", None, None],
         "size": 2, "tombstone_count": 0, "last_result": "b", "last_action": "insert",
         "probes": [1, 2], "probe_count": 3},
        {"capacity": 5, "states": ["empty", "tombstone", "occupied", "empty", "empty"],
         "keys": [None, None, 6, None, None], "values": [None, None, "b", None, None],
         "size": 1, "tombstone_count": 1, "last_result": "a", "last_action": "delete",
         "probes": [1], "probe_count": 4},
        # insert(6,"B")：越过的 tombstone 被记录但不被复用（同键先命中），
        # size/tombstone_count 不变，也不产生重复键。
        {"capacity": 5, "states": ["empty", "tombstone", "occupied", "empty", "empty"],
         "keys": [None, None, 6, None, None], "values": [None, None, "B", None, None],
         "size": 1, "tombstone_count": 1, "last_result": "B", "last_action": "update",
         "probes": [1, 2], "probe_count": 6},
    ]
    terminal = trace["terminal_state"]
    assert terminal["states"] == ["empty", "tombstone", "occupied", "empty", "empty"]
    assert terminal["keys"] == [None, None, 6, None, None]
    assert terminal["values"] == [None, None, "B", None, None]
    assert terminal["size"] == 1
    assert terminal["tombstone_count"] == 1
    assert sorted(key for key in terminal["keys"] if key is not None) == [6]
    _all_hold(spec, trace)


def test_hash_table_missing_lookup_rejection_and_reset_frozen_example():
    spec = hash_spec()
    actions = [_insert(0, "x"), _delete(0), _find(0), _reset()]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [True, True, False, True]
    assert trace["violations"] == [{"code": "key_not_found", "step": 3}]
    assert _views(trace) == [
        {"capacity": 5, "states": ["occupied", "empty", "empty", "empty", "empty"],
         "keys": [0, None, None, None, None], "values": ["x", None, None, None, None],
         "size": 1, "tombstone_count": 0, "last_result": "x", "last_action": "insert",
         "probes": [0], "probe_count": 1},
        {"capacity": 5, "states": ["tombstone", "empty", "empty", "empty", "empty"],
         "keys": [None, None, None, None, None], "values": [None, None, None, None, None],
         "size": 0, "tombstone_count": 1, "last_result": "x", "last_action": "delete",
         "probes": [0], "probe_count": 2},
        # find(0)：下标 0 为 tombstone 继续，下标 1 为 empty → 立即拒绝，
        # 完整状态（含 probes/probe_count/last_result/last_action）不变。
        {"capacity": 5, "states": ["tombstone", "empty", "empty", "empty", "empty"],
         "keys": [None, None, None, None, None], "values": [None, None, None, None, None],
         "size": 0, "tombstone_count": 1, "last_result": "x", "last_action": "delete",
         "probes": [0], "probe_count": 2},
        _empty_state_view(),
    ]
    rejected = trace["steps"][2]
    assert rejected["state"] == trace["steps"][1]["state"]
    assert rejected["state"]["probes"] == [0]
    assert rejected["state"]["probe_count"] == 2
    assert rejected["state"]["last_result"] == "x"
    assert rejected["state"]["last_action"] == "delete"
    for name in REJECTION_FIELDS:
        assert name in rejected["observables"], name
    assert rejected["observables"]["states_on_rejection"] == rejected["state"]["states"]
    assert rejected["observables"]["keys_on_rejection"] == rejected["state"]["keys"]
    assert rejected["observables"]["values_on_rejection"] == rejected["state"]["values"]
    # reset 恢复空表初态。
    assert trace["steps"][3]["state"] == trace["initial_state"]
    assert trace["terminal_state"] == trace["initial_state"]
    assert _view(trace["terminal_state"]) == _empty_state_view()
    checks = _all_hold(spec, trace)
    rejection_rows = [item for item in checks
                      if item["code"] == "rejection_preserves_state" and item["step"] == 3]
    assert rejection_rows and all(item["holds"] is True for item in rejection_rows)
    side_effect_rows = [item for item in checks
                        if item["code"] == "rejection_side_effects_absent"]
    assert side_effect_rows and all(item["holds"] is True for item in side_effect_rows)
    reset_rows = [item for item in checks if item["code"] == RESET_CODE]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {item["step"] for item in reset_rows} >= {4}


def test_hash_table_capacity_full_rejection_preserves_full_state_frozen_example():
    spec = hash_spec()
    actions = [
        _insert(0, "a"), _insert(1, "b"), _insert(2, "c"), _insert(3, "d"),
        _insert(4, "e"), _insert(5, "f"),
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [True] * 5 + [False]
    assert trace["violations"] == [{"code": "capacity_full", "step": 6}]
    assert trace["steps"][4]["state"]["probe_count"] == 5
    rejected = trace["steps"][5]
    # 满容量且无 empty、无 tombstone → 拒绝且完整状态保持不变。
    assert rejected["state"] == trace["steps"][4]["state"]
    assert rejected["state"]["keys"] == [0, 1, 2, 3, 4]
    assert rejected["state"]["values"] == ["a", "b", "c", "d", "e"]
    assert rejected["state"]["states"] == ["occupied"] * 5
    assert rejected["state"]["size"] == 5
    assert rejected["state"]["tombstone_count"] == 0
    assert rejected["state"]["probes"] == [4]
    assert rejected["state"]["probe_count"] == 5
    assert rejected["state"]["last_result"] == "e"
    assert rejected["state"]["last_action"] == "insert"
    for name in REJECTION_FIELDS:
        assert name in rejected["observables"], name
    assert rejected["observables"]["keys_on_rejection"] == [0, 1, 2, 3, 4]
    assert rejected["observables"]["values_on_rejection"] == ["a", "b", "c", "d", "e"]
    assert rejected["observables"]["states_on_rejection"] == ["occupied"] * 5
    assert trace["terminal_state"] == trace["steps"][4]["state"]
    _all_hold(spec, trace)


SIMULATION_CASES = (
    ("collision_insert_and_find", [_insert(1, "a"), _insert(6, "b"), _find(6)]),
    ("tombstone_continue_and_reuse",
     [_insert(1, "a"), _insert(6, "b"), _delete(1), _find(6), _insert(11, "c")]),
    ("update_keeps_tombstone",
     [_insert(1, "a"), _insert(6, "b"), _delete(1), _insert(6, "B")]),
    ("missing_and_reset", [_insert(0, "x"), _delete(0), _find(0), _reset()]),
    ("capacity_full_reject",
     [_insert(0, "a"), _insert(1, "b"), _insert(2, "c"), _insert(3, "d"),
      _insert(4, "e"), _insert(5, "f")]),
    ("wraparound_probe",
     [_insert(4, "a"), _insert(9, "b"), _find(9), _delete(4), _find(4), _find(9)]),
    ("full_table_tombstone_reuse",
     [_insert(0, "a"), _insert(1, "b"), _insert(2, "c"), _insert(3, "d"),
      _insert(4, "e"), _insert(5, "f"), _delete(2), _insert(7, "g"), _find(7), _find(9)]),
    ("reset_from_mid_state",
     [_insert(2, "a"), _delete(2), _insert(7, "b"), _find(7), _reset(), _find(2)]),
)


@pytest.mark.parametrize("name,actions", SIMULATION_CASES)
def test_hash_table_matches_independent_reference_model_and_all_checks_hold(name, actions):
    spec = hash_spec()
    initial, expected_steps = _simulate_hash(CAPACITY, actions)
    trace = _trace(spec, copy.deepcopy(actions))

    assert _view(trace["initial_state"]) == initial, name
    assert _views(trace) == [step["state"] for step in expected_steps], name
    assert [step["accepted"] for step in trace["steps"]] == [
        step["accepted"] for step in expected_steps], name
    expected_violations = [
        {"code": step["code"], "step": position}
        for position, step in enumerate(expected_steps, 1) if step["code"] is not None
    ]
    assert trace["violations"] == expected_violations, name
    assert trace["terminal_state"] == trace["steps"][-1]["state"], name
    for state in _all_states_of(trace):
        assert len(state["states"]) == CAPACITY
        assert len(state["keys"]) == CAPACITY
        assert len(state["values"]) == CAPACITY
        assert state["size"] == state["states"].count("occupied")
        assert state["tombstone_count"] == state["states"].count("tombstone")
        assert 0 <= state["size"] + state["tombstone_count"] <= CAPACITY
        assert state["probe_count"] >= len(state["probes"])
        for status, key, value in zip(state["states"], state["keys"], state["values"]):
            if status == "occupied":
                assert type(key) is int and key >= 0
                assert type(value) is str and value != ""
            else:
                assert status in ("empty", "tombstone")
                assert key is None and value is None
    _all_hold(spec, trace)


def test_hash_table_wraparound_and_full_table_tombstone_reuse_details():
    spec = hash_spec()
    trace = _trace(spec, [
        _insert(4, "a"), _insert(9, "b"), _find(9), _delete(4), _find(4), _find(9),
    ])
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, True, True, False, True,
    ]
    assert trace["violations"] == [{"code": "key_not_found", "step": 5}]
    # insert(4,"a") 落位 4；insert(9,"b") 9 % 5 = 4 冲突 → 环绕到下标 0。
    assert trace["steps"][1]["state"]["keys"] == [9, None, None, None, 4]
    assert trace["steps"][1]["state"]["probes"] == [4, 0]
    assert trace["steps"][1]["state"]["probe_count"] == 3
    # delete(4) 后槽 4 为 tombstone；find(4) 必须跨过 tombstone 继续探测。
    assert trace["steps"][3]["state"]["states"] == [
        "occupied", "empty", "empty", "empty", "tombstone"]
    assert trace["steps"][3]["state"]["last_result"] == "a"
    assert trace["steps"][3]["state"]["last_action"] == "delete"
    rejected = trace["steps"][4]
    assert rejected["state"] == trace["steps"][3]["state"]
    assert rejected["state"]["probes"] == [4]
    assert rejected["state"]["probe_count"] == 6
    # tombstone 之后的同键仍可找到：访问 [4, 0]。
    assert trace["steps"][5]["state"]["probes"] == [4, 0]
    assert trace["steps"][5]["state"]["probe_count"] == 8
    assert trace["steps"][5]["state"]["last_result"] == "b"
    assert trace["steps"][5]["state"]["last_action"] == "find"
    _all_hold(spec, trace)

    full = _trace(spec, [
        _insert(0, "a"), _insert(1, "b"), _insert(2, "c"), _insert(3, "d"),
        _insert(4, "e"), _insert(5, "f"), _delete(2), _insert(7, "g"), _find(7), _find(9),
    ])
    assert [step["accepted"] for step in full["steps"]] == [
        True, True, True, True, True, False, True, True, True, False,
    ]
    assert full["violations"] == [
        {"code": "capacity_full", "step": 6},
        {"code": "key_not_found", "step": 10},
    ]
    reuse = full["steps"][7]["state"]
    # 满表 + tombstone：扫描完整 5 步后复用 first_tomb 下标 2。
    assert reuse["probes"] == [2, 3, 4, 0, 1]
    assert reuse["probe_count"] == 11
    assert reuse["keys"] == [0, 1, 7, 3, 4]
    assert reuse["values"] == ["a", "b", "g", "d", "e"]
    assert reuse["states"] == ["occupied"] * 5
    assert reuse["size"] == 5
    assert reuse["tombstone_count"] == 0
    assert reuse["last_action"] == "insert"
    assert reuse["last_result"] == "g"
    # 满表查找缺失键：扫描完整 table 后拒绝且状态不变。
    missing = full["steps"][9]
    assert missing["state"] == full["steps"][8]["state"]
    assert missing["state"]["probes"] == [2]
    assert missing["state"]["probe_count"] == 12
    assert missing["state"]["last_action"] == "find"
    assert missing["state"]["last_result"] == "g"
    _all_hold(spec, full)


def test_hash_table_probe_count_monotonic_and_zeroed_only_by_reset():
    spec = hash_spec()
    actions = [
        _insert(1, "a"), _insert(6, "b"), _find(6), _delete(1), _insert(11, "c"),
        _find(1), _reset(), _insert(1, "z"),
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [
        True, True, True, True, True, False, True, True,
    ]
    assert trace["violations"] == [{"code": "key_not_found", "step": 6}]
    assert [step["state"]["probe_count"] for step in trace["steps"]] == [
        1, 3, 5, 6, 9, 9, 0, 1,
    ]
    assert [step["state"]["probes"] for step in trace["steps"]] == [
        [1], [1, 2], [1, 2], [1], [1, 2, 3], [1, 2, 3], [], [1],
    ]
    previous = [trace["initial_state"]["probe_count"],
                *[step["state"]["probe_count"] for step in trace["steps"]]]
    for position, step in enumerate(trace["steps"]):
        if step["action"] == "reset":
            assert step["state"]["probe_count"] == 0
        else:
            assert step["state"]["probe_count"] >= previous[position]
    checks = _all_hold(spec, trace)
    monotonic_rows = [item for item in checks if item["code"] == MONOTONIC_CODE]
    assert monotonic_rows and all(item["holds"] is True for item in monotonic_rows)
    reset_rows = [item for item in checks if item["code"] == RESET_CODE]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {item["step"] for item in reset_rows} >= {7}
    assert trace["steps"][6]["state"] == trace["initial_state"]
    _all_hold(spec, trace)


# ---------------------------------------------------------------------------
# 五、独立属性检查覆盖与篡改检测
# ---------------------------------------------------------------------------

def test_hash_table_property_check_codes_are_present_and_hold_on_normal_traces():
    spec = hash_spec()
    actions = [
        _insert(1, "a"), _insert(6, "b"), _delete(1), _find(6), _insert(11, "c"), _reset(),
    ]
    trace = _trace(spec, actions)
    assert _failed_codes(spec, trace) == set()
    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert SLOT_CHECK_CODES <= codes
    assert STATE_MATCH_CODE in codes
    assert MONOTONIC_CODE in codes
    assert RESET_CODE in codes
    # 不能只依赖通用结构检查，必须真正有 hash_* 族专用检查。
    assert HASH_CHECK_CODES <= codes
    assert codes - GENERIC_CHECK_CODES >= SLOT_CHECK_CODES
    reset_rows = [item for item in checks if item["code"] == RESET_CODE]
    assert {item["step"] for item in reset_rows} >= {6}
    match_rows = [item for item in checks if item["code"] == STATE_MATCH_CODE]
    assert {item["step"] for item in match_rows} >= {1, 2, 3, 4, 5, 6, None}

    # 含拒绝的轨迹：拒绝不带来副作用，且所有检查仍成立。
    rejecting = _trace(spec, [_insert(0, "x"), _delete(0), _find(0), _reset()])
    assert _failed_codes(spec, rejecting) == set()
    reject_checks = _all_hold(spec, rejecting)
    assert SLOT_CHECK_CODES <= {item["code"] for item in reject_checks}
    assert [item for item in reject_checks
            if item["code"] == "rejection_preserves_state" and item["step"] == 3]
    assert [item for item in reject_checks if item["code"] == "rejection_side_effects_absent"]


def _tombstone_base_actions():
    return [_insert(1, "a"), _insert(6, "b"), _delete(1), _find(6), _insert(11, "c")]


def _tamper_cases():
    """每项篡改都只动 trace，期望至少一个 hash_* 专用码 holds=False。"""

    def slot_state(trace):
        return trace["steps"][4]["state"]

    def states_invalid_token(trace):
        slot_state(trace)["states"][0] = "deleted"

    def states_empty_with_occupant_data(trace):
        slot_state(trace)["states"][2] = "empty"

    def states_empty_with_key_only(trace):
        slot_state(trace)["keys"][3] = 4
        slot_state(trace)["values"][3] = "z"

    def occupied_key_null(trace):
        slot_state(trace)["keys"][2] = None

    def occupied_value_null(trace):
        slot_state(trace)["values"][2] = None

    def occupied_key_wrong_type(trace):
        slot_state(trace)["keys"][2] = "6"

    def occupied_key_negative(trace):
        slot_state(trace)["keys"][2] = -6

    def occupied_value_wrong_type(trace):
        slot_state(trace)["values"][2] = 6

    def occupied_value_empty_string(trace):
        slot_state(trace)["values"][2] = ""

    def states_length(trace):
        state = slot_state(trace)
        state["states"] = list(state["states"]) + ["empty"]

    def keys_length(trace):
        state = slot_state(trace)
        state["keys"] = list(state["keys"])[:4]

    def values_length(trace):
        state = slot_state(trace)
        state["values"] = list(state["values"])[:4]

    def size_mismatch(trace):
        trace["steps"][2]["state"]["size"] = 2

    def tombstone_count_mismatch(trace):
        trace["steps"][2]["state"]["tombstone_count"] = 2

    def size_plus_tombstones_over_capacity(trace):
        state = slot_state(trace)
        state["size"] = 5
        state["tombstone_count"] = 1

    def duplicate_occupied_key(trace):
        state = slot_state(trace)
        state["keys"][1] = 6

    def unfindable_occupied_key(trace):
        state = slot_state(trace)
        state["states"] = ["empty", "empty", "empty", "occupied", "occupied"]
        state["keys"] = [None, None, None, 3, 6]
        state["values"] = [None, None, None, "d", "b"]
        state["size"] = 2
        state["tombstone_count"] = 0

    def probes_index_out_of_range(trace):
        slot_state(trace)["probes"] = [1, 2, 9]

    def probes_duplicate_index(trace):
        slot_state(trace)["probes"] = [1, 1, 2]

    def probes_too_long(trace):
        slot_state(trace)["probes"] = [0, 1, 2, 3, 4, 0]

    def probes_not_a_list(trace):
        slot_state(trace)["probes"] = 1

    def probe_count_below_probes_length(trace):
        slot_state(trace)["probe_count"] = 2

    def probe_count_negative(trace):
        slot_state(trace)["probe_count"] = -1

    def probe_count_rollback(trace):
        trace["steps"][3]["state"]["probe_count"] = 3

    def last_action_mismatch(trace):
        trace["steps"][3]["state"]["last_action"] = "insert"

    def last_result_mismatch(trace):
        trace["steps"][3]["state"]["last_result"] = "a"

    def capacity_mismatch(trace):
        trace["steps"][3]["state"]["capacity"] = 4

    def reset_not_initial(trace):
        state = trace["steps"][5]["state"]
        state["states"][0] = "occupied"
        state["keys"][0] = 0
        state["values"][0] = "a"
        state["size"] = 1

    def reset_probe_count_not_zeroed(trace):
        state = trace["steps"][5]["state"]
        state["probe_count"] = 9
        state["probes"] = [1, 2, 3]
        state["last_action"] = "insert"
        state["last_result"] = "c"

    return (
        ("states_invalid_token", "plain", states_invalid_token, "hash_slots_valid"),
        ("states_empty_with_occupant_data", "plain",
         states_empty_with_occupant_data, "hash_slots_valid"),
        ("states_empty_with_key_only", "plain",
         states_empty_with_key_only, "hash_slots_valid"),
        ("occupied_key_null", "plain", occupied_key_null, "hash_slots_valid"),
        ("occupied_value_null", "plain", occupied_value_null, "hash_slots_valid"),
        ("occupied_key_wrong_type", "plain",
         occupied_key_wrong_type, "hash_slots_valid"),
        ("occupied_key_negative", "plain", occupied_key_negative, "hash_slots_valid"),
        ("occupied_value_wrong_type", "plain",
         occupied_value_wrong_type, "hash_slots_valid"),
        ("occupied_value_empty_string", "plain",
         occupied_value_empty_string, "hash_slots_valid"),
        ("states_length", "plain", states_length, "hash_slots_valid"),
        ("keys_length", "plain", keys_length, "hash_slots_valid"),
        ("values_length", "plain", values_length, "hash_slots_valid"),
        ("size_mismatch", "plain", size_mismatch, "hash_size_tombstones_consistent"),
        ("tombstone_count_mismatch", "plain",
         tombstone_count_mismatch, "hash_size_tombstones_consistent"),
        ("size_plus_tombstones_over_capacity", "plain",
         size_plus_tombstones_over_capacity, "hash_size_tombstones_consistent"),
        ("duplicate_occupied_key", "plain",
         duplicate_occupied_key, "hash_occupied_keys_unique"),
        ("unfindable_occupied_key", "plain",
         unfindable_occupied_key, "hash_present_keys_findable"),
        ("probes_index_out_of_range", "plain",
         probes_index_out_of_range, "hash_probes_valid"),
        ("probes_duplicate_index", "plain", probes_duplicate_index, "hash_probes_valid"),
        ("probes_too_long", "plain", probes_too_long, "hash_probes_valid"),
        ("probes_not_a_list", "plain", probes_not_a_list, "hash_probes_valid"),
        ("probe_count_below_probes_length", "plain",
         probe_count_below_probes_length, "hash_probes_valid"),
        ("probe_count_negative", "plain", probe_count_negative, "hash_probes_valid"),
        ("probe_count_rollback", "plain", probe_count_rollback, MONOTONIC_CODE),
        ("last_action_mismatch", "plain", last_action_mismatch, STATE_MATCH_CODE),
        ("last_result_mismatch", "plain", last_result_mismatch, STATE_MATCH_CODE),
        ("capacity_mismatch", "plain", capacity_mismatch, STATE_MATCH_CODE),
        ("reset_not_initial", "reset", reset_not_initial, RESET_CODE),
        ("reset_probe_count_not_zeroed", "reset",
         reset_probe_count_not_zeroed, RESET_CODE),
    )


def test_tampered_hash_state_is_flagged_beyond_step_state_check():
    spec = hash_spec()
    base = _trace(spec, _tombstone_base_actions())
    base_reset = _trace(spec, _tombstone_base_actions() + [_reset()])
    # 未篡改轨迹不得出现任何失败。
    assert _failed_codes(spec, base) == set()
    assert _failed_codes(spec, base_reset) == set()
    assert _view(base["steps"][3]["state"]) == {
        "capacity": 5, "states": ["empty", "tombstone", "occupied", "empty", "empty"],
        "keys": [None, None, 6, None, None], "values": [None, None, "b", None, None],
        "size": 1, "tombstone_count": 1, "last_result": "b", "last_action": "find",
        "probes": [1, 2], "probe_count": 6,
    }
    assert base_reset["steps"][5]["state"] == base_reset["initial_state"]

    for name, kind, mutate, expected_code in _tamper_cases():
        tampered = copy.deepcopy(base_reset if kind == "reset" else base)
        mutate(tampered)
        failed = _failed_codes(spec, tampered)
        assert failed, name
        assert "step_state_matches_expected" in failed, (name, failed)
        # 不能只依赖 step_state_matches_expected，必须出现其它独立检查失败。
        assert failed - {"step_state_matches_expected"}, (name, failed)
        assert failed - GENERIC_CHECK_CODES, (name, failed)
        family_failed = {code for code in failed if code.startswith("hash_")}
        assert family_failed, (name, failed)
        assert expected_code in failed, (name, expected_code, failed)


def test_hash_table_tampered_initial_and_terminal_state_are_flagged():
    spec = hash_spec()
    base = _trace(spec, _tombstone_base_actions())

    tampered_initial = copy.deepcopy(base)
    tampered_initial["initial_state"]["states"][0] = "occupied"
    tampered_initial["initial_state"]["keys"][0] = 1
    tampered_initial["initial_state"]["values"][0] = "a"
    failed = _failed_codes(spec, tampered_initial)
    assert "initial_state_matches_expected" in failed
    assert {code for code in failed if code.startswith("hash_")}

    tampered_terminal = copy.deepcopy(base)
    tampered_terminal["terminal_state"]["states"][1] = "empty"
    tampered_terminal["terminal_state"]["keys"][1] = None
    tampered_terminal["terminal_state"]["values"][1] = None
    tampered_terminal["terminal_state"]["size"] = 1
    failed = _failed_codes(spec, tampered_terminal)
    assert "terminal_state_matches_expected" in failed
    assert "hash_state_matches_semantics" in failed
    assert {code for code in failed if code.startswith("hash_")}


# ---------------------------------------------------------------------------
# 六、既有语义族回归
# ---------------------------------------------------------------------------

def _fixture_topics():
    """读取冻结主题夹具与扩展夹具（只读），返回 (fixture 名, topic)。"""
    payloads = []
    for path in (extension.EXTENSION_FIXTURE_PATH,
                 extension.EXTENSION_FIXTURE_PATH.with_name("representative_topics.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payloads.append((path.name, payload))
    topics = {}
    for name, payload in payloads:
        for topic in payload["topics"]:
            topics[f"{name}:{topic['id']}"] = topic
    return topics


def test_existing_families_emit_no_hash_check_codes_or_failures():
    examples = spec_mod.example_teaching_specs()
    actions_by_name = {
        "linear_deque": [
            {"action": "push_front", "args": {"value": "A"}},
            {"action": "reset", "args": {}},
        ],
        "editable_tree": [
            {"action": "delete_leaf", "args": {"label": "D"}},
            {"action": "reset", "args": {}},
        ],
        "recursion_sum": [
            {"action": "advance", "args": {}},
            {"action": "advance", "args": {}},
            {"action": "reset", "args": {}},
        ],
    }
    covered = set()
    gaps = []
    for name, spec in examples.items():
        trace = _trace(spec, actions_by_name[name])
        covered.add(spec["semantics"]["family"])
        gaps.append((name, spec, trace))
    for label, topic in _fixture_topics().items():
        spec = topic["spec"]
        if spec.get("semantics", {}).get("family") == HASH_FAMILY:
            continue
        family = spec.get("semantics", {}).get("family")
        covered.add(family)
        trace = _trace(spec, copy.deepcopy(topic["preflight_actions"]))
        gaps.append((label, spec, trace))

    assert {"linear_sequence", "tree", "recursion", "tournament_tree",
            "multi_stack", "sorting"} <= covered

    for label, spec, trace in gaps:
        checks = _all_hold(spec, trace)
        codes = {item["code"] for item in checks}
        failed = {item["code"] for item in checks if item["holds"] is False}
        assert failed == set(), label
        assert not any(code.startswith("hash_") for code in codes), (label, codes)
        assert not any(code.startswith("hash_") for code in failed), label
        for state in _all_states_of(trace):
            assert "tombstone_count" not in state, label
            assert "probe_count" not in state, label


# ---------------------------------------------------------------------------
# 七、扩展夹具与 12×7 场景矩阵
# ---------------------------------------------------------------------------

HASH_TOPIC_ID = "hash_table_tombstone"
HASH_CASE_NAMES = (
    "hash_collision_insert_and_find",
    "hash_delete_tombstone_and_reuse",
    "hash_update_keeps_tombstone",
    "hash_missing_and_reset",
    "hash_capacity_full_reject",
)


def _extension_topics():
    payload = json.loads(extension.EXTENSION_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == "visual_w14_extension_topics.v1"
    assert payload["version"] == 1
    return payload, {topic["id"]: topic for topic in payload["topics"]}


def test_extension_fixture_adds_hash_table_tombstone_topic_with_five_semantic_cases():
    payload, topics = _extension_topics()
    assert len(payload["topics"]) == 10
    assert len(topics) == 10
    assert HASH_TOPIC_ID in topics
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert HASH_TOPIC_ID in extension.EXPECTED_EXTENSION_IDS
    assert set(topics) == set(extension.EXPECTED_EXTENSION_IDS)

    topic = topics[HASH_TOPIC_ID]
    spec = topic["spec"]
    contracts.validate_teaching_spec(spec)
    assert spec["semantics"] == {
        "family": "hash_table",
        "capacity": 5,
        "hash": "mod",
        "collision": "linear_probe",
        "deleted": "tombstone",
    }
    initial = spec["initial_state"]
    assert initial["capacity"] == 5
    assert initial["states"] == ["empty"] * 5
    assert initial["keys"] == [None] * 5
    assert initial["values"] == [None] * 5
    assert initial["size"] == 0
    assert initial["tombstone_count"] == 0
    assert initial["last_result"] is None
    assert initial["last_action"] == "init"
    assert initial["probes"] == []
    assert initial["probe_count"] == 0
    assert initial["initial_states"] == ["empty"] * 5
    assert initial["initial_keys"] == [None] * 5
    assert initial["initial_values"] == [None] * 5
    for name in ALL_OBSERVED_FIELDS:
        assert name in spec["observables"], name
    for name in ("capacity", "states", "keys", "values", "size", "tombstone_count",
                 "last_result", "last_action", "probes", "probe_count"):
        assert name in spec["observables"], name
    assert {action["name"] for action in spec["actions"]} == {
        "insert", "find", "delete", "reset",
    }

    preflight = spec_mod.evaluate_teaching_spec(
        spec, copy.deepcopy(topic["preflight_actions"]))
    contracts.validate_semantic_trace(preflight, spec)
    assert all(item["holds"] is True
               for item in spec_mod.independent_property_checks(spec, preflight))

    cases = {case["name"]: case for case in topic["semantic_cases"]}
    assert len(topic["semantic_cases"]) == 5
    assert tuple(case["name"] for case in topic["semantic_cases"]) == HASH_CASE_NAMES

    by_name = {}
    for case in topic["semantic_cases"]:
        case_trace = spec_mod.evaluate_teaching_spec(
            spec, copy.deepcopy(case["actions"]))
        contracts.validate_semantic_trace(case_trace, spec)
        checks = spec_mod.independent_property_checks(spec, case_trace)
        assert all(item["holds"] is True for item in checks), case["name"]
        assert SLOT_CHECK_CODES <= {item["code"] for item in checks}, case["name"]
        terminal = case_trace["terminal_state"]
        for key, value in case["expected"].items():
            assert key in terminal, (case["name"], key)
            assert _same_json(terminal[key], value), (case["name"], key)
        assert case_trace.get("violations", []) == case.get("violations", []), case["name"]
        for name in STATE_FIELDS:
            assert name in case["expected"], (case["name"], name)
        by_name[case["name"]] = case_trace
    assert set(by_name) == set(HASH_CASE_NAMES)

    # 冲突插入与查找：probes=[1,2]，probe_count=5。
    collision = by_name["hash_collision_insert_and_find"]["terminal_state"]
    assert collision["states"] == ["empty", "occupied", "occupied", "empty", "empty"]
    assert collision["keys"] == [None, 1, 6, None, None]
    assert collision["values"] == [None, "a", "b", None, None]
    assert collision["size"] == 2
    assert collision["tombstone_count"] == 0
    assert collision["last_result"] == "b"
    assert collision["last_action"] == "find"
    assert collision["probes"] == [1, 2]
    assert collision["probe_count"] == 5
    assert by_name["hash_collision_insert_and_find"]["violations"] == []

    # tombstone 查找继续与复用：终态 size=2、tombstone_count=0、probe_count=9。
    reuse = by_name["hash_delete_tombstone_and_reuse"]["terminal_state"]
    assert reuse["states"] == ["empty", "occupied", "occupied", "empty", "empty"]
    assert reuse["keys"] == [None, 11, 6, None, None]
    assert reuse["values"] == [None, "c", "b", None, None]
    assert reuse["size"] == 2
    assert reuse["tombstone_count"] == 0
    assert reuse["last_action"] == "insert"
    assert reuse["last_result"] == "c"
    assert reuse["probes"] == [1, 2, 3]
    assert reuse["probe_count"] == 9
    reuse_steps = by_name["hash_delete_tombstone_and_reuse"]["steps"]
    assert reuse_steps[3]["state"]["last_action"] == "find"
    assert reuse_steps[3]["state"]["last_result"] == "b"
    assert reuse_steps[3]["state"]["probes"] == [1, 2]
    assert reuse_steps[3]["accepted"] is True
    assert by_name["hash_delete_tombstone_and_reuse"]["violations"] == []

    # 同键更新：保留 tombstone，不产生重复键。
    update = by_name["hash_update_keeps_tombstone"]["terminal_state"]
    assert update["states"] == ["empty", "tombstone", "occupied", "empty", "empty"]
    assert update["keys"] == [None, None, 6, None, None]
    assert update["values"] == [None, None, "B", None, None]
    assert update["size"] == 1
    assert update["tombstone_count"] == 1
    assert update["last_action"] == "update"
    assert update["last_result"] == "B"
    assert update["probes"] == [1, 2]
    assert update["probe_count"] == 6
    assert by_name["hash_update_keeps_tombstone"]["violations"] == []

    # 缺失拒绝 + reset：拒绝保持状态、reset 恢复空表。
    missing_trace = by_name["hash_missing_and_reset"]
    assert [step["accepted"] for step in missing_trace["steps"]] == [True, True, False, True]
    assert missing_trace["violations"] == [{"code": "key_not_found", "step": 3}]
    rejected = missing_trace["steps"][2]
    assert rejected["state"] == missing_trace["steps"][1]["state"]
    assert rejected["state"]["probes"] == [0]
    assert rejected["state"]["probe_count"] == 2
    assert rejected["state"]["last_result"] == "x"
    assert rejected["state"]["last_action"] == "delete"
    for name in REJECTION_FIELDS:
        assert name in rejected["observables"], name
    assert rejected["observables"]["states_on_rejection"] == ["tombstone", "empty",
                                                            "empty", "empty", "empty"]
    missing_terminal = missing_trace["terminal_state"]
    assert missing_terminal["states"] == ["empty"] * 5
    assert missing_terminal["keys"] == [None] * 5
    assert missing_terminal["values"] == [None] * 5
    assert missing_terminal["size"] == 0
    assert missing_terminal["tombstone_count"] == 0
    assert missing_terminal["last_result"] is None
    assert missing_terminal["last_action"] == "init"
    assert missing_terminal["probes"] == []
    assert missing_terminal["probe_count"] == 0

    # 满容量拒绝：状态保持，violation 为 capacity_full step 6。
    full_trace = by_name["hash_capacity_full_reject"]
    assert [step["accepted"] for step in full_trace["steps"]] == [True] * 5 + [False]
    assert full_trace["violations"] == [{"code": "capacity_full", "step": 6}]
    assert full_trace["terminal_state"] == full_trace["steps"][4]["state"]
    full_terminal = full_trace["terminal_state"]
    assert full_terminal["states"] == ["occupied"] * 5
    assert full_terminal["keys"] == [0, 1, 2, 3, 4]
    assert full_terminal["values"] == ["a", "b", "c", "d", "e"]
    assert full_terminal["size"] == 5
    assert full_terminal["tombstone_count"] == 0
    assert full_terminal["last_result"] == "e"
    assert full_terminal["last_action"] == "insert"
    assert full_terminal["probes"] == [4]
    assert full_terminal["probe_count"] == 5
    assert full_trace["steps"][4]["state"]["probe_count"] == 5


def test_extension_validation_reports_fourteen_topics_and_ninety_eight_zero_paid_scenarios():
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert HASH_TOPIC_ID in extension.EXPECTED_EXTENSION_IDS
    report = extension.run_extension_validation()
    summary = report["summary"]
    assert summary["all_ok"] is True
    assert summary["topic_count"] == 14
    assert summary["frozen_topic_count"] == 4
    assert summary["extension_topic_count"] == 10
    assert summary["scenario_count"] == 98
    assert summary["scenarios_passed"] == 98
    assert summary["real_model_calls"] == 0
    assert summary["network_calls"] == 0
    assert summary["browser_containers"] == 0
    assert summary["tokens"] == 0
    assert summary["unknown_tokens"] == 0
    assert report["paid_models_called"] is False
    assert report["schema"] == extension.SCHEMA
    assert report["topics"] and len(report["topics"]) == 14

    rows = report["topics"]
    by_id = {row["id"]: row for row in rows}
    assert len(by_id) == 14
    assert {row["source"] for row in rows} == {"frozen", "extension"}
    assert len([row for row in rows if row["source"] == "extension"]) == 10
    assert len([row for row in rows if row["source"] == "frozen"]) == 4
    for row in rows:
        assert row["ok"] is True, row["id"]
        assert row["semantic_ok"] is True, row["id"]
        assert row["controls_ok"] is True, row["id"]
        assert row["compose_protocol_ok"] is True, row["id"]
        assert row["passed"] == row["total"] == 7, row["id"]
    hash_row = by_id[HASH_TOPIC_ID]
    assert hash_row["source"] == "extension"
    assert hash_row["ok"] is True
    assert hash_row["semantic_ok"] is True
    assert hash_row["controls_ok"] is True
    assert hash_row["compose_protocol_ok"] is True
    assert hash_row["passed"] == 7
    assert hash_row["total"] == 7
    assert sorted(hash_row["scenarios"]) == sorted([
        "first_pass", *extension.FAILURE_MODES, "unknown_diagnostic", "repair_insufficient",
    ])
    assert all(item["matched"] is True for item in hash_row["scenarios"].values())

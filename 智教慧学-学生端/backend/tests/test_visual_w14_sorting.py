"""W14 sorting 语义族测试：insertion / selection 冻结接口、独立属性检查与 11×7 扩展矩阵。

零模型、零网络、零数据库、零文件写入；只通过 evaluate_teaching_spec /
independent_property_checks / validate_teaching_spec 等公开入口与只读扩展夹具验证
排序语义、稳定性差异、结束拒绝、复位、篡改检测与既有语义回归。
"""
import copy
import json
import re

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_extension as extension

SORTING_FAMILY = "sorting"
INSERTION = "insertion"
SELECTION = "selection"
ALGORITHMS = (INSERTION, SELECTION)

STATE_FIELDS = (
    "keys", "labels", "size", "algorithm", "done", "is_sorted",
    "compare_count", "swap_count", "last_action", "pass_index", "cursor", "min_index",
)
INITIAL_EXTRA_FIELDS = ("initial_keys", "initial_labels")
REJECTION_FIELDS = ("keys_on_rejection", "labels_on_rejection")
ALL_OBSERVED_FIELDS = STATE_FIELDS + INITIAL_EXTRA_FIELDS + REJECTION_FIELDS

BASE_SORTING_CODES = frozenset({
    "sorting_keys_labels_aligned",
    "sorting_records_preserved",
    "sorting_is_sorted_matches_keys",
    "sorting_done_means_sorted",
    "sorting_counts_valid",
    "sorting_state_matches_semantics",
    "sorting_counts_monotonic",
    "sorting_reset_restores_initial",
})
STABLE_ONLY_CODE = "sorting_stable_preserves_equal_order"

SIMULATION_CASES = (
    (INSERTION, [2, 2, 1], ["a", "b", "c"]),
    (SELECTION, [2, 2, 1], ["a", "b", "c"]),
    (INSERTION, [1, 2], ["a", "b"]),
    (SELECTION, [1, 2], ["a", "b"]),
    (INSERTION, [2, 1], ["a", "b"]),
    (SELECTION, [2, 1], ["a", "b"]),
    (INSERTION, [3, 1, 2, 3, 1], ["a", "b", "c", "d", "e"]),
    (SELECTION, [3, 1, 2, 3, 1], ["a", "b", "c", "d", "e"]),
    (INSERTION, [2, 2, 2], ["x", "x", "y"]),
    (SELECTION, [2, 2, 2], ["x", "x", "y"]),
)


# ---------------------------------------------------------------------------
# 规格构造与期望推演辅助
# ---------------------------------------------------------------------------

def _is_sorted(keys):
    return all(keys[index] >= keys[index - 1] for index in range(1, len(keys)))


def _initial_view(keys, labels, algorithm):
    keys = list(keys)
    labels = list(labels)
    n = len(keys)
    if algorithm == INSERTION:
        done = n <= 1
        pass_index = 1 if n > 1 else n
        cursor = pass_index
        min_index = -1
    elif algorithm == SELECTION:
        done = n <= 1
        pass_index = 0
        cursor = 1 if n > 1 else 0
        min_index = 0
    else:
        raise ValueError("unknown algorithm")
    return {
        "keys": list(keys),
        "labels": list(labels),
        "size": n,
        "algorithm": algorithm,
        "done": done,
        "is_sorted": _is_sorted(keys),
        "compare_count": 0,
        "swap_count": 0,
        "last_action": "init",
        "pass_index": pass_index,
        "cursor": cursor,
        "min_index": min_index,
    }


def _observables():
    return {
        "keys": {
            "kind": "array", "item_kind": "number", "compare": "exact",
            "timing": "after_action", "meaning": "当前序列的排序键",
        },
        "labels": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action",
            "meaning": "与 keys 对齐的记录标签，用于观察相同键的相对顺序",
        },
        "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "algorithm": {"kind": "string", "compare": "exact", "timing": "initial"},
        "done": {"kind": "boolean", "compare": "exact", "timing": "after_action"},
        "is_sorted": {
            "kind": "boolean", "compare": "exact", "timing": "after_action",
            "meaning": "当前 keys 是否非递减",
        },
        "compare_count": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "swap_count": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "last_action": {
            "kind": "string", "compare": "exact", "timing": "after_action",
            "meaning": "最近一步固定动作类型：init/compare/swap/commit",
        },
        "pass_index": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "cursor": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "min_index": {"kind": "number", "compare": "exact", "timing": "after_action"},
        "keys_on_rejection": {
            "kind": "array", "item_kind": "number", "compare": "exact",
            "timing": "on_rejection",
        },
        "labels_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection",
        },
        "initial_keys": {
            "kind": "array", "item_kind": "number", "compare": "exact",
            "timing": "initial",
        },
        "initial_labels": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial",
        },
    }


def _advance_action():
    return {
        "name": "advance",
        "kind": "advance",
        "params": [],
        "preconditions": ["尚未到达终态"],
        "completion": {"timing": "after_action", "observables": list(STATE_FIELDS)},
        "rejection": {
            "preserves_state": True,
            "feedback_required": True,
            "observables": list(STATE_FIELDS) + list(REJECTION_FIELDS),
        },
    }


def _reset_action():
    return {
        "name": "reset",
        "kind": "reset",
        "params": [],
        "preconditions": [],
        "completion": {"timing": "restore", "observables": list(STATE_FIELDS)},
    }


def sorting_spec(keys, labels, algorithm):
    initial = _initial_view(keys, labels, algorithm)
    initial["initial_keys"] = list(keys)
    initial["initial_labels"] = list(labels)
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": f"sorting_{algorithm}_demo",
        "source": {
            "origin": "clarified_default",
            "references": ["W14 sorting 语义族合成教学规格"],
        },
        "semantics": {"family": SORTING_FAMILY, "algorithm": algorithm},
        "initial_state": initial,
        "actions": [_advance_action(), _reset_action()],
        "observables": _observables(),
        "invariants": [
            {"id": "sorting_keys_labels_aligned",
             "check": "keys 与 labels 等长且 size 匹配",
             "observables": ["keys", "labels", "size"]},
            {"id": "sorting_records_preserved",
             "check": "排序只交换记录，不丢记录也不改键值或标签",
             "observables": ["keys", "labels", "initial_keys", "initial_labels"]},
            {"id": "sorting_is_sorted_matches_keys",
             "check": "is_sorted 与 keys 非递减关系一致",
             "observables": ["keys", "is_sorted"]},
            {"id": "sorting_done_means_sorted",
             "check": "done 为真时 keys 必须非递减",
             "observables": ["keys", "done"]},
            {"id": "sorting_counts_valid",
             "check": "计数非负且不超过比较次数上界",
             "observables": ["compare_count", "swap_count"]},
        ],
        "acceptance": [
            {"id": f"sorting_{algorithm}_c1",
             "check": "逐步比较、交换或提交、结束拒绝与复位符合固定排序语义",
             "observables": list(STATE_FIELDS)},
        ],
        "presentation": {"layout": "records", "show_feedback": True},
        "compatibility": {"state_schema": f"sorting_{algorithm}.v1"},
    }


def _advance_actions(count):
    return [{"action": "advance", "args": {}} for _ in range(count)]


def _simulate_sorting(keys, labels, algorithm):
    """按冻结动作规则独立演算每一步状态，不调用被测引擎。"""
    keys = list(keys)
    labels = list(labels)
    n = len(keys)
    base = _initial_view(keys, labels, algorithm)
    states = [dict(base)]
    done = base["done"]
    pass_index = base["pass_index"]
    cursor = base["cursor"]
    min_index = base["min_index"]
    compare_count = 0
    swap_count = 0
    last_action = "init"
    guard = 0
    while not done:
        guard += 1
        assert guard <= 256
        if algorithm == INSERTION:
            compare_count += 1
            if keys[cursor] < keys[cursor - 1]:
                keys[cursor - 1], keys[cursor] = keys[cursor], keys[cursor - 1]
                labels[cursor - 1], labels[cursor] = labels[cursor], labels[cursor - 1]
                swap_count += 1
                last_action = "swap"
                cursor -= 1
            else:
                last_action = "compare"
                cursor = 0
            if cursor == 0:
                pass_index += 1
                cursor = pass_index
                if pass_index >= n:
                    done = True
        else:
            compare_count += 1
            if keys[cursor] < keys[min_index]:
                min_index = cursor
            cursor += 1
            if cursor < n:
                last_action = "compare"
            else:
                if min_index != pass_index:
                    keys[pass_index], keys[min_index] = keys[min_index], keys[pass_index]
                    labels[pass_index], labels[min_index] = labels[min_index], labels[pass_index]
                    swap_count += 1
                    last_action = "swap"
                else:
                    last_action = "commit"
                pass_index += 1
                cursor = pass_index + 1
                min_index = pass_index
                if pass_index >= n - 1:
                    done = True
        states.append({
            "keys": list(keys),
            "labels": list(labels),
            "size": n,
            "algorithm": algorithm,
            "done": done,
            "is_sorted": _is_sorted(keys),
            "compare_count": compare_count,
            "swap_count": swap_count,
            "last_action": last_action,
            "pass_index": pass_index,
            "cursor": cursor,
            "min_index": min_index,
        })
    return states


# ---------------------------------------------------------------------------
# 通用求值与断言辅助
# ---------------------------------------------------------------------------

def _trace(spec, actions):
    trace = spec_mod.evaluate_teaching_spec(spec, actions)
    contracts.validate_semantic_trace(trace, spec)
    return trace


def _view(state, fields=STATE_FIELDS):
    return {name: copy.deepcopy(state[name]) for name in fields}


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


def _failed_codes(spec, trace):
    return {item["code"] for item in _checks(spec, trace) if item["holds"] is False}


def _same_json(left, right):
    return (json.dumps(left, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            == json.dumps(right, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _all_states_of(trace):
    return [trace["initial_state"], *[step["state"] for step in trace["steps"]],
            trace["terminal_state"]]


# ---------------------------------------------------------------------------
# 一、规格、初始状态与参数校验
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_sorting_spec_is_valid_serializable_and_immutable(algorithm):
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], algorithm)
    contracts.validate_teaching_spec(spec)
    spec_mod.evaluate_teaching_spec(spec, [])
    assert len(contracts.teaching_spec_digest(spec)) == 64
    assert json.loads(json.dumps(spec, ensure_ascii=False, sort_keys=True)) == spec
    assert spec["semantics"] == {"family": "sorting", "algorithm": algorithm}

    for name in ALL_OBSERVED_FIELDS:
        assert name in spec["observables"], name
    for name in STATE_FIELDS + INITIAL_EXTRA_FIELDS:
        assert name in spec["initial_state"], name

    timings = {name: declaration["timing"] for name, declaration in spec["observables"].items()}
    assert timings["algorithm"] == "initial"
    assert timings["initial_keys"] == "initial"
    assert timings["initial_labels"] == "initial"
    assert timings["keys_on_rejection"] == "on_rejection"
    assert timings["labels_on_rejection"] == "on_rejection"
    for name in ("keys", "labels", "size", "done", "is_sorted", "compare_count",
                 "swap_count", "last_action", "pass_index", "cursor", "min_index"):
        assert timings[name] == "after_action", name

    before_spec = copy.deepcopy(spec)
    actions = _advance_actions(3)
    before_actions = copy.deepcopy(actions)
    spec_mod.evaluate_teaching_spec(spec, actions)
    assert spec == before_spec
    assert actions == before_actions


@pytest.mark.parametrize("algorithm,keys,labels,expected", [
    (INSERTION, [2, 2, 1], ["a", "b", "c"],
     {"done": False, "is_sorted": False, "pass_index": 1, "cursor": 1, "min_index": -1}),
    (INSERTION, [1, 2], ["a", "b"],
     {"done": False, "is_sorted": True, "pass_index": 1, "cursor": 1, "min_index": -1}),
    (SELECTION, [2, 2, 1], ["a", "b", "c"],
     {"done": False, "is_sorted": False, "pass_index": 0, "cursor": 1, "min_index": 0}),
    (SELECTION, [1, 2], ["a", "b"],
     {"done": False, "is_sorted": True, "pass_index": 0, "cursor": 1, "min_index": 0}),
    (INSERTION, [5], ["x"],
     {"done": True, "is_sorted": True, "pass_index": 1, "cursor": 1, "min_index": -1}),
    (SELECTION, [5], ["x"],
     {"done": True, "is_sorted": True, "pass_index": 0, "cursor": 0, "min_index": 0}),
])
def test_sorting_initial_state_frozen_for_both_algorithms(algorithm, keys, labels, expected):
    spec = sorting_spec(keys, labels, algorithm)
    trace = _trace(spec, [])
    initial = trace["initial_state"]
    for name in STATE_FIELDS + INITIAL_EXTRA_FIELDS:
        assert name in initial, name
    view = _view(initial)
    assert view["keys"] == list(keys)
    assert view["labels"] == list(labels)
    assert view["size"] == len(keys)
    assert view["algorithm"] == algorithm
    assert view["compare_count"] == 0
    assert view["swap_count"] == 0
    assert view["last_action"] == "init"
    for name, value in expected.items():
        assert view[name] == value, (name, algorithm, keys)
    assert initial["initial_keys"] == list(keys)
    assert initial["initial_labels"] == list(labels)


def test_sorting_spec_rejects_invalid_initial_records():
    bad_specs = [
        sorting_spec([1, 2], ["a"], INSERTION),
        sorting_spec([], [], SELECTION),
        sorting_spec(list(range(17)), [f"l{index}" for index in range(17)], INSERTION),
        sorting_spec([1], [""], INSERTION),
        sorting_spec([1], ["x" * 65], SELECTION),
    ]
    for bad in bad_specs:
        with pytest.raises(ValueError):
            spec_mod.evaluate_teaching_spec(bad, [])


# ---------------------------------------------------------------------------
# 二、冻结验算例：insertion / selection 精确状态、稳定性与拒绝复位
# ---------------------------------------------------------------------------

def test_insertion_frozen_sequence_exact_states_and_stability():
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], INSERTION)
    trace = _trace(spec, _advance_actions(3))
    expected_initial = {
        "keys": [2, 2, 1], "labels": ["a", "b", "c"], "size": 3,
        "algorithm": "insertion", "done": False, "is_sorted": False,
        "compare_count": 0, "swap_count": 0, "last_action": "init",
        "pass_index": 1, "cursor": 1, "min_index": -1,
    }
    expected_steps = [
        {"keys": [2, 2, 1], "labels": ["a", "b", "c"], "size": 3,
         "algorithm": "insertion", "done": False, "is_sorted": False,
         "compare_count": 1, "swap_count": 0, "last_action": "compare",
         "pass_index": 2, "cursor": 2, "min_index": -1},
        {"keys": [2, 1, 2], "labels": ["a", "c", "b"], "size": 3,
         "algorithm": "insertion", "done": False, "is_sorted": False,
         "compare_count": 2, "swap_count": 1, "last_action": "swap",
         "pass_index": 2, "cursor": 1, "min_index": -1},
        {"keys": [1, 2, 2], "labels": ["c", "a", "b"], "size": 3,
         "algorithm": "insertion", "done": True, "is_sorted": True,
         "compare_count": 3, "swap_count": 2, "last_action": "swap",
         "pass_index": 3, "cursor": 3, "min_index": -1},
    ]
    assert _view(trace["initial_state"]) == expected_initial
    assert _views(trace) == expected_steps
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert trace["terminal_state"] == trace["steps"][-1]["state"]
    assert _view(trace["terminal_state"]) == expected_steps[-1]
    assert set(STATE_FIELDS) <= set(trace["steps"][-1]["observables"])
    for state in _all_states_of(trace):
        assert state["last_action"] in {"init", "compare", "swap", "commit"}

    # 稳定：相同键 2 的标签顺序 a,b 与初态保持一致。
    initial_pairs = list(zip(trace["initial_state"]["keys"], trace["initial_state"]["labels"]))
    terminal_pairs = list(zip(trace["terminal_state"]["keys"], trace["terminal_state"]["labels"]))
    assert [label for key, label in initial_pairs if key == 2] == ["a", "b"]
    assert [label for key, label in terminal_pairs if key == 2] == ["a", "b"]
    assert trace["terminal_state"]["is_sorted"] is True

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert {
        "sorting_keys_labels_aligned", "sorting_records_preserved",
        "sorting_is_sorted_matches_keys", "sorting_done_means_sorted",
        "sorting_counts_valid", "sorting_state_matches_semantics",
        "sorting_counts_monotonic", STABLE_ONLY_CODE,
    } <= codes
    stable_rows = [item for item in checks if item["code"] == STABLE_ONLY_CODE]
    assert stable_rows and all(item["holds"] is True for item in stable_rows)


def test_selection_frozen_sequence_exact_states_and_instability():
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], SELECTION)
    trace = _trace(spec, _advance_actions(3))
    expected_initial = {
        "keys": [2, 2, 1], "labels": ["a", "b", "c"], "size": 3,
        "algorithm": "selection", "done": False, "is_sorted": False,
        "compare_count": 0, "swap_count": 0, "last_action": "init",
        "pass_index": 0, "cursor": 1, "min_index": 0,
    }
    expected_steps = [
        {"keys": [2, 2, 1], "labels": ["a", "b", "c"], "size": 3,
         "algorithm": "selection", "done": False, "is_sorted": False,
         "compare_count": 1, "swap_count": 0, "last_action": "compare",
         "pass_index": 0, "cursor": 2, "min_index": 0},
        {"keys": [1, 2, 2], "labels": ["c", "b", "a"], "size": 3,
         "algorithm": "selection", "done": False, "is_sorted": True,
         "compare_count": 2, "swap_count": 1, "last_action": "swap",
         "pass_index": 1, "cursor": 2, "min_index": 1},
        {"keys": [1, 2, 2], "labels": ["c", "b", "a"], "size": 3,
         "algorithm": "selection", "done": True, "is_sorted": True,
         "compare_count": 3, "swap_count": 1, "last_action": "commit",
         "pass_index": 2, "cursor": 3, "min_index": 2},
    ]
    assert _view(trace["initial_state"]) == expected_initial
    assert _views(trace) == expected_steps
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert trace["terminal_state"] == trace["steps"][-1]["state"]
    assert _view(trace["terminal_state"]) == expected_steps[-1]
    assert set(STATE_FIELDS) <= set(trace["steps"][-1]["observables"])
    for state in _all_states_of(trace):
        assert state["last_action"] in {"init", "compare", "swap", "commit"}

    # 不稳定：相同键 2 的标签顺序由 a,b 反转成 b,a。
    initial_pairs = list(zip(trace["initial_state"]["keys"], trace["initial_state"]["labels"]))
    terminal_pairs = list(zip(trace["terminal_state"]["keys"], trace["terminal_state"]["labels"]))
    assert [label for key, label in initial_pairs if key == 2] == ["a", "b"]
    assert [label for key, label in terminal_pairs if key == 2] == ["b", "a"]
    assert trace["terminal_state"]["labels"] == ["c", "b", "a"]
    assert trace["terminal_state"]["is_sorted"] is True

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert {
        "sorting_keys_labels_aligned", "sorting_records_preserved",
        "sorting_is_sorted_matches_keys", "sorting_done_means_sorted",
        "sorting_counts_valid", "sorting_state_matches_semantics",
        "sorting_counts_monotonic",
    } <= codes
    assert _failed_codes(spec, trace) == set()


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_sorting_advance_after_done_rejects_preserves_full_state_and_reset_restores(algorithm):
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], algorithm)
    actions = _advance_actions(3) + [
        {"action": "advance", "args": {}},
        {"action": "reset", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert [step["accepted"] for step in trace["steps"]] == [True, True, True, False, True]
    assert trace["violations"] == [{"code": "already_finished", "step": 4}]

    before_rejection = trace["steps"][2]
    rejected = trace["steps"][3]
    assert rejected["state"] == before_rejection["state"]
    assert rejected["state"]["compare_count"] == before_rejection["state"]["compare_count"]
    assert rejected["state"]["swap_count"] == before_rejection["state"]["swap_count"]
    assert rejected["state"]["last_action"] == before_rejection["state"]["last_action"]
    for name in REJECTION_FIELDS:
        assert name in rejected["observables"], name
    assert rejected["observables"]["keys_on_rejection"] == before_rejection["state"]["keys"]
    assert rejected["observables"]["labels_on_rejection"] == before_rejection["state"]["labels"]

    reset_step = trace["steps"][4]
    assert reset_step["state"] == trace["initial_state"]
    assert trace["terminal_state"] == trace["initial_state"]
    assert _view(trace["terminal_state"]) == _view(trace["initial_state"])

    checks = _all_hold(spec, trace)
    assert BASE_SORTING_CODES <= {item["code"] for item in checks}
    if algorithm == INSERTION:
        assert STABLE_ONLY_CODE in {item["code"] for item in checks}
    reset_rows = [item for item in checks if item["code"] == "sorting_reset_restores_initial"]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {row["step"] for row in reset_rows} >= {5}
    rejection_rows = [item for item in checks
                      if item["code"] == "rejection_preserves_state" and item["step"] == 4]
    assert rejection_rows and all(item["holds"] is True for item in rejection_rows)
    side_effect_rows = [item for item in checks
                        if item["code"] == "rejection_side_effects_absent"]
    assert side_effect_rows and all(item["holds"] is True for item in side_effect_rows)
    monotonic_rows = [item for item in checks if item["code"] == "sorting_counts_monotonic"]
    assert monotonic_rows and all(item["holds"] is True for item in monotonic_rows)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_sorting_single_element_initial_done_and_reset(algorithm):
    spec = sorting_spec([5], ["x"], algorithm)
    expected_pass = 1 if algorithm == INSERTION else 0
    expected_cursor = 1 if algorithm == INSERTION else 0
    expected_min = -1 if algorithm == INSERTION else 0
    trace = _trace(spec, [
        {"action": "advance", "args": {}},
        {"action": "reset", "args": {}},
    ])
    assert _view(trace["initial_state"]) == {
        "keys": [5], "labels": ["x"], "size": 1, "algorithm": algorithm,
        "done": True, "is_sorted": True, "compare_count": 0, "swap_count": 0,
        "last_action": "init", "pass_index": expected_pass,
        "cursor": expected_cursor, "min_index": expected_min,
    }
    assert [step["accepted"] for step in trace["steps"]] == [False, True]
    assert trace["violations"] == [{"code": "already_finished", "step": 1}]
    assert trace["steps"][0]["state"] == trace["initial_state"]
    assert trace["steps"][0]["state"]["compare_count"] == 0
    assert trace["steps"][0]["state"]["swap_count"] == 0
    assert trace["steps"][1]["state"] == trace["initial_state"]
    assert trace["terminal_state"] == trace["initial_state"]
    _all_hold(spec, trace)


@pytest.mark.parametrize("algorithm", ALGORITHMS)
def test_sorting_reset_from_mid_run_restores_initial(algorithm):
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], algorithm)
    actions = [
        {"action": "advance", "args": {}},
        {"action": "reset", "args": {}},
        {"action": "advance", "args": {}},
        {"action": "advance", "args": {}},
        {"action": "reset", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert all(step["accepted"] for step in trace["steps"])
    assert trace["violations"] == []
    assert trace["steps"][1]["state"] == trace["initial_state"]
    assert trace["steps"][4]["state"] == trace["initial_state"]
    assert trace["terminal_state"] == trace["initial_state"]
    checks = _all_hold(spec, trace)
    reset_rows = [item for item in checks if item["code"] == "sorting_reset_restores_initial"]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {row["step"] for row in reset_rows} >= {2, 5}


# ---------------------------------------------------------------------------
# 三、独立参考模型与属性检查覆盖
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("algorithm,keys,labels", SIMULATION_CASES)
def test_sorting_matches_independent_reference_model_and_all_checks_hold(algorithm, keys, labels):
    spec = sorting_spec(keys, labels, algorithm)
    reference = _simulate_sorting(keys, labels, algorithm)
    advances = len(reference) - 1
    assert advances >= 1
    actions = _advance_actions(advances) + [
        {"action": "advance", "args": {}},
        {"action": "reset", "args": {}},
    ]
    trace = _trace(spec, actions)
    assert _view(trace["initial_state"]) == reference[0]
    expected_views = reference[1:] + [reference[-1], reference[0]]
    assert _views(trace) == expected_views
    assert [step["accepted"] for step in trace["steps"]] == [True] * advances + [False, True]
    assert trace["violations"] == [{"code": "already_finished", "step": advances + 1}]

    sorted_step = trace["steps"][advances - 1]["state"]
    assert sorted_step["done"] is True
    assert sorted_step["is_sorted"] is True
    assert sorted_step["keys"] == sorted(keys)

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert BASE_SORTING_CODES <= codes
    if algorithm == INSERTION:
        assert STABLE_ONLY_CODE in codes
    # selection 不要求稳定检查；若实现仍输出该码，也必须为真（已由 _all_hold 覆盖）。


def test_tampered_sorting_trace_is_flagged_beyond_step_state_check():
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], INSERTION)
    base_three = _trace(spec, _advance_actions(3))
    base_two = _trace(spec, _advance_actions(2))
    base_reset = _trace(spec, _advance_actions(3) + [{"action": "reset", "args": {}}])
    assert _failed_codes(spec, base_three) == set()
    assert _failed_codes(spec, base_two) == set()
    assert _failed_codes(spec, base_reset) == set()

    def mutate_keys_order(trace):
        trace["terminal_state"]["keys"] = [2, 1, 2]

    def mutate_labels_value(trace):
        trace["terminal_state"]["labels"] = ["c", "Z", "b"]

    def mutate_labels_order(trace):
        trace["terminal_state"]["labels"] = ["c", "b", "a"]

    def mutate_alignment(trace):
        trace["terminal_state"]["labels"] = ["c", "a"]

    def mutate_size(trace):
        trace["steps"][1]["state"]["size"] = 4

    def mutate_done_unsorted(trace):
        trace["terminal_state"]["done"] = True

    def mutate_compare_rollback(trace):
        trace["steps"][2]["state"]["compare_count"] = 1
        trace["steps"][2]["state"]["swap_count"] = 1

    def mutate_swap_rollback(trace):
        trace["steps"][2]["state"]["swap_count"] = 0

    def mutate_compare_negative(trace):
        trace["steps"][1]["state"]["compare_count"] = -1

    def mutate_swap_negative(trace):
        trace["steps"][1]["state"]["swap_count"] = -1

    def mutate_compare_over_limit(trace):
        trace["steps"][2]["state"]["compare_count"] = 99
        trace["steps"][2]["state"]["swap_count"] = 2

    def mutate_last_action(trace):
        trace["steps"][1]["state"]["last_action"] = "init"

    def mutate_cursor(trace):
        trace["steps"][1]["state"]["cursor"] = 0

    def mutate_initial_order(trace):
        for state in _all_states_of(trace):
            state["initial_labels"] = ["b", "a", "c"]

    def mutate_reset_state(trace):
        trace["steps"][3]["state"]["keys"] = [1, 2, 2]
        trace["steps"][3]["state"]["compare_count"] = 3

    cases = [
        ("keys_order", base_three, mutate_keys_order,
         {"sorting_is_sorted_matches_keys", "sorting_done_means_sorted"}),
        ("labels_value", base_three, mutate_labels_value,
         {"sorting_records_preserved"}),
        ("labels_order", base_three, mutate_labels_order,
         {STABLE_ONLY_CODE}),
        ("labels_alignment", base_three, mutate_alignment,
         {"sorting_keys_labels_aligned"}),
        ("size_mismatch", base_three, mutate_size,
         {"sorting_keys_labels_aligned"}),
        ("done_without_sorted", base_two, mutate_done_unsorted,
         {"sorting_done_means_sorted"}),
        ("compare_rollback", base_three, mutate_compare_rollback,
         {"sorting_counts_monotonic"}),
        ("swap_rollback", base_three, mutate_swap_rollback,
         {"sorting_counts_monotonic"}),
        ("compare_negative", base_three, mutate_compare_negative,
         {"sorting_counts_valid"}),
        ("swap_negative", base_three, mutate_swap_negative,
         {"sorting_counts_valid"}),
        ("compare_over_limit", base_three, mutate_compare_over_limit,
         {"sorting_counts_valid"}),
        ("last_action_mismatch", base_three, mutate_last_action,
         {"sorting_state_matches_semantics"}),
        ("cursor_mismatch", base_three, mutate_cursor,
         {"sorting_state_matches_semantics"}),
        ("initial_order_stability", base_three, mutate_initial_order,
         {STABLE_ONLY_CODE}),
        ("reset_not_initial", base_reset, mutate_reset_state,
         {"sorting_reset_restores_initial"}),
    ]

    for name, base_trace, mutate, expected_codes in cases:
        tampered = copy.deepcopy(base_trace)
        mutate(tampered)
        checks = _checks(spec, tampered)
        failed = {item["code"] for item in checks if item["holds"] is False}
        assert failed, name
        assert failed - {"step_state_matches_expected"}, (name, failed)
        sorting_failed = {code for code in failed if code.startswith("sorting_")}
        assert sorting_failed, (name, failed)
        assert expected_codes & failed, (name, expected_codes, failed)


def test_selection_labels_masquerading_as_insertion_terminal_triggers_stability_check():
    insertion_spec = sorting_spec([2, 2, 1], ["a", "b", "c"], INSERTION)
    selection_spec = sorting_spec([2, 2, 1], ["a", "b", "c"], SELECTION)
    insertion_trace = _trace(insertion_spec, _advance_actions(3))
    selection_trace = _trace(selection_spec, _advance_actions(3))
    assert insertion_trace["terminal_state"]["labels"] == ["c", "a", "b"]
    assert selection_trace["terminal_state"]["labels"] == ["c", "b", "a"]
    assert _failed_codes(insertion_spec, insertion_trace) == set()
    assert _failed_codes(selection_spec, selection_trace) == set()

    tampered = copy.deepcopy(insertion_trace)
    tampered["terminal_state"]["keys"] = copy.deepcopy(
        selection_trace["terminal_state"]["keys"])
    tampered["terminal_state"]["labels"] = copy.deepcopy(
        selection_trace["terminal_state"]["labels"])
    failed = _failed_codes(insertion_spec, tampered)
    assert STABLE_ONLY_CODE in failed
    assert failed - {"step_state_matches_expected"}


# ---------------------------------------------------------------------------
# 四、既有默认语义回归与非法算法/语义族
# ---------------------------------------------------------------------------

def _fixture_family_spec(family):
    paths = [
        extension.EXTENSION_FIXTURE_PATH.with_name("representative_topics.json"),
        extension.EXTENSION_FIXTURE_PATH,
    ]
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for topic in payload["topics"]:
            spec = topic["spec"]
            if spec.get("semantics", {}).get("family") == family:
                return spec, copy.deepcopy(topic["preflight_actions"])
    raise AssertionError(f"missing fixture family {family}")


def test_existing_default_families_emit_no_sorting_failure_codes():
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
    traces = []
    for name, spec in examples.items():
        traces.append((spec, _trace(spec, actions_by_name[name])))
    for family in ("tournament_tree", "multi_stack"):
        spec, actions = _fixture_family_spec(family)
        traces.append((spec, _trace(spec, actions)))

    for spec, trace in traces:
        checks = _all_hold(spec, trace)
        codes = {item["code"] for item in checks}
        failed = {item["code"] for item in checks if item["holds"] is False}
        assert failed == set()
        assert not any(code.startswith("sorting_") for code in failed)
        assert not any(code.startswith("sorting_") for code in codes)


def test_unknown_sorting_algorithm_and_unknown_family_raise_value_error():
    spec = sorting_spec([2, 2, 1], ["a", "b", "c"], INSERTION)
    bad_algorithm = copy.deepcopy(spec)
    bad_algorithm["semantics"]["algorithm"] = "bubble"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_algorithm, [])

    bad_family = copy.deepcopy(spec)
    bad_family["semantics"]["family"] = "graph_traversal"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_family, [])

    with pytest.raises(ValueError):
        spec_mod._engine_for(spec, "unknown_family")


# ---------------------------------------------------------------------------
# 五、扩展夹具与 14×7 场景矩阵
# ---------------------------------------------------------------------------

def test_extension_fixture_adds_sorting_stability_topic_with_selection_counterexample():
    payload = json.loads(extension.EXTENSION_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == "visual_w14_extension_topics.v1"
    assert payload["version"] == 1
    topics = {topic["id"]: topic for topic in payload["topics"]}
    assert len(topics) == 10
    assert "sorting_stability" in topics
    assert set(topics) == set(extension.EXPECTED_EXTENSION_IDS)
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert "sorting_stability" in extension.EXPECTED_EXTENSION_IDS

    topic = topics["sorting_stability"]
    spec = topic["spec"]
    contracts.validate_teaching_spec(spec)
    assert spec["semantics"]["family"] == "sorting"
    assert spec["semantics"]["algorithm"] == "selection"
    initial = spec["initial_state"]
    assert initial["keys"] == [2, 2, 1]
    assert initial["labels"] == ["a", "b", "c"]
    assert initial["size"] == 3
    assert initial["algorithm"] == "selection"
    assert initial["done"] is False
    assert initial["is_sorted"] is False
    assert initial["compare_count"] == 0
    assert initial["swap_count"] == 0
    assert initial["last_action"] == "init"
    assert initial["pass_index"] == 0
    assert initial["cursor"] == 1
    assert initial["min_index"] == 0
    for name in ("keys", "labels", "pass_index", "cursor", "min_index", "done",
                 "is_sorted", "compare_count", "swap_count", "last_action",
                 "size", "algorithm", "initial_keys", "initial_labels"):
        assert name in spec["observables"], name
    for name in ("keys_on_rejection", "labels_on_rejection"):
        assert name in spec["observables"], name

    preflight = spec_mod.evaluate_teaching_spec(spec, copy.deepcopy(topic["preflight_actions"]))
    contracts.validate_semantic_trace(preflight, spec)
    assert all(item["holds"] is True
               for item in spec_mod.independent_property_checks(spec, preflight))

    unstable_seen = False
    finished_reset_seen = False
    assert topic["semantic_cases"]
    for case in topic["semantic_cases"]:
        case_trace = spec_mod.evaluate_teaching_spec(spec, copy.deepcopy(case["actions"]))
        contracts.validate_semantic_trace(case_trace, spec)
        checks = spec_mod.independent_property_checks(spec, case_trace)
        assert all(item["holds"] is True for item in checks), case["name"]
        terminal = case_trace["terminal_state"]
        for key, value in case["expected"].items():
            assert key in terminal, (case["name"], key)
            assert _same_json(terminal[key], value), (case["name"], key)
        assert case_trace.get("violations", []) == case.get("violations", []), case["name"]

        if (case["expected"].get("keys") == [1, 2, 2]
                and case["expected"].get("labels") == ["c", "b", "a"]):
            unstable_seen = True
            assert case["expected"].get("done") is True
            assert case["expected"].get("is_sorted") is True
            assert case["expected"].get("algorithm") == "selection"
        if any(item.get("code") == "already_finished"
               for item in case_trace.get("violations", [])):
            finished_reset_seen = True
            assert case["expected"].get("keys") == [2, 2, 1]
            assert case["expected"].get("labels") == ["a", "b", "c"]
            assert case["expected"].get("done") is False
            assert case["expected"].get("compare_count") == 0
            assert case["expected"].get("swap_count") == 0
            assert case["expected"].get("last_action") == "init"
    assert unstable_seen
    assert finished_reset_seen


def test_extension_validation_reports_fourteen_topics_and_ninety_eight_zero_paid_scenarios():
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert "sorting_stability" in extension.EXPECTED_EXTENSION_IDS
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

    rows = report["topics"]
    assert len(rows) == 14
    by_id = {row["id"]: row for row in rows}
    assert len(by_id) == 14
    assert {row["source"] for row in rows} == {"frozen", "extension"}
    assert len([row for row in rows if row["source"] == "extension"]) == 10
    for row in rows:
        assert row["ok"] is True, row["id"]
        assert row["semantic_ok"] is True, row["id"]
        assert row["controls_ok"] is True, row["id"]
        assert row["compose_protocol_ok"] is True, row["id"]
        assert row["passed"] == row["total"] == 7, row["id"]
    sorting_row = by_id["sorting_stability"]
    assert sorting_row["ok"] is True
    assert sorting_row["semantic_ok"] is True
    assert sorting_row["passed"] == sorting_row["total"] == 7

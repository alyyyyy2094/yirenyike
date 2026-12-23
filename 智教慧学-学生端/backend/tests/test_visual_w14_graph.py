"""W14 graph 语义族测试：BFS/DFS 图遍历冻结接口、独立属性检查与 14×7 扩展矩阵。

零模型、零网络、零容器、零数据库、零文件写入；只读冻结夹具与共享契约校验函数，仅通过
evaluate_teaching_spec / independent_property_checks / validate_teaching_spec 等公开入口
验证 graph 语义：邻接表结构、BFS 队首出队与 DFS 栈顶出栈的精确逐步状态、done 拒绝保持
完整状态、reset 恢复初态、单顶点/有向/多分量图、独立属性检查与篡改检测、既有语义族回归，
以及 4 冻结 + 10 扩展 = 14 主题 × 7 场景 = 98 场景的零付费扩展矩阵。
"""
import copy
import json
import re

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_extension as extension

GRAPH_FAMILY = "graph"

FROZEN_ADJACENCY = {
    "A": ["B", "C"],
    "B": ["A", "D"],
    "C": ["A", "D", "E"],
    "D": ["B", "C", "F"],
    "E": ["C"],
    "F": ["D"],
}

STATE_FIELDS = (
    "adjacency", "traversal", "start", "directed", "frontier", "visited",
    "last_visited", "step_count", "done",
)
INITIAL_FIELDS = ("initial_adjacency", "initial_frontier", "initial_visited")
REJECTION_FIELDS = ("frontier_on_rejection", "visited_on_rejection")
ALL_OBSERVED_FIELDS = STATE_FIELDS + INITIAL_FIELDS + REJECTION_FIELDS

BASE_GRAPH_CODES = frozenset({
    "graph_adjacency_valid",
    "graph_frontier_visited_disjoint",
    "graph_visited_count_matches_step",
    "graph_done_means_no_frontier",
    "graph_visited_order_connected",
    "graph_frontier_reachable",
})
STATE_MATCH_CODE = "graph_state_matches_semantics"
MONOTONIC_CODE = "graph_step_count_monotonic"
RESET_CODE = "graph_reset_restores_initial"
GRAPH_CHECK_CODES = BASE_GRAPH_CODES | {STATE_MATCH_CODE, MONOTONIC_CODE, RESET_CODE}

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

_DELETE = object()


# ---------------------------------------------------------------------------
# 一、规格构造与期望值
# ---------------------------------------------------------------------------

def _advance():
    return {"action": "advance", "args": {}}


def _reset():
    return {"action": "reset", "args": {}}


def _state_view(frontier, visited, last_visited, step_count, done, *,
                traversal="bfs", adjacency=None, start="A", directed=False):
    return {
        "adjacency": copy.deepcopy(FROZEN_ADJACENCY if adjacency is None else adjacency),
        "traversal": traversal,
        "start": start,
        "directed": directed,
        "frontier": list(frontier),
        "visited": list(visited),
        "last_visited": last_visited,
        "step_count": step_count,
        "done": done,
    }


def _bfs_expected_views():
    """冻结无向图（start=A, ascending）的 BFS 初态 + 6 步精确状态视图。"""
    return [
        _state_view(["A"], [], None, 0, False, traversal="bfs"),
        _state_view(["B", "C"], ["A"], "A", 1, False, traversal="bfs"),
        _state_view(["C", "D"], ["A", "B"], "B", 2, False, traversal="bfs"),
        _state_view(["D", "E"], ["A", "B", "C"], "C", 3, False, traversal="bfs"),
        _state_view(["E", "F"], ["A", "B", "C", "D"], "D", 4, False, traversal="bfs"),
        _state_view(["F"], ["A", "B", "C", "D", "E"], "E", 5, False, traversal="bfs"),
        _state_view([], ["A", "B", "C", "D", "E", "F"], "F", 6, True, traversal="bfs"),
    ]


def _dfs_expected_views():
    """冻结无向图（start=A, ascending）的 DFS 初态 + 6 步精确状态视图。"""
    return [
        _state_view(["A"], [], None, 0, False, traversal="dfs"),
        _state_view(["C", "B"], ["A"], "A", 1, False, traversal="dfs"),
        _state_view(["C", "D"], ["A", "B"], "B", 2, False, traversal="dfs"),
        _state_view(["C", "F"], ["A", "B", "D"], "D", 3, False, traversal="dfs"),
        _state_view(["C"], ["A", "B", "D", "F"], "F", 4, False, traversal="dfs"),
        _state_view(["E"], ["A", "B", "D", "F", "C"], "C", 5, False, traversal="dfs"),
        _state_view([], ["A", "B", "D", "F", "C", "E"], "E", 6, True, traversal="dfs"),
    ]


def _expected_views(traversal):
    if traversal == "bfs":
        return _bfs_expected_views()
    if traversal == "dfs":
        return _dfs_expected_views()
    raise ValueError("unknown traversal")


def _graph_observables():
    return {
        "adjacency": {
            "kind": "object", "compare": "exact", "timing": "after_action",
            "meaning": "顶点到升序不重复邻居列表的映射",
        },
        "traversal": {
            "kind": "string", "compare": "exact", "timing": "after_action",
            "meaning": "图遍历算法：bfs 或 dfs",
        },
        "start": {
            "kind": "string", "compare": "exact", "timing": "after_action",
            "meaning": "遍历起点顶点",
        },
        "directed": {
            "kind": "boolean", "compare": "exact", "timing": "after_action",
            "meaning": "是否按有向邻接表遍历",
        },
        "frontier": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action",
            "meaning": "待处理顶点集合（BFS 队首出队，DFS 栈顶出栈）",
        },
        "visited": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "after_action",
            "meaning": "已处理顶点序列（即遍历顺序）",
        },
        "last_visited": {
            "kind": "string", "nullable": True, "compare": "exact",
            "timing": "after_action", "meaning": "最近一次处理的顶点",
        },
        "step_count": {
            "kind": "number", "compare": "exact", "timing": "after_action",
            "meaning": "已处理的顶点数量",
        },
        "done": {
            "kind": "boolean", "compare": "exact", "timing": "after_action",
            "meaning": "frontier 为空即遍历完成",
        },
        "initial_adjacency": {
            "kind": "object", "compare": "exact", "timing": "initial",
            "meaning": "冻结初始邻接表",
        },
        "initial_frontier": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初始 frontier",
        },
        "initial_visited": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "initial", "meaning": "冻结初始 visited",
        },
        "frontier_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的 frontier",
        },
        "visited_on_rejection": {
            "kind": "array", "item_kind": "string", "compare": "exact",
            "timing": "on_rejection", "meaning": "拒绝时保持不变的 visited",
        },
    }


def _graph_actions():
    return [
        {
            "name": "advance",
            "kind": "advance",
            "params": [],
            "preconditions": ["尚未完成遍历（done 为 false）"],
            "completion": {
                "timing": "after_action", "observables": list(STATE_FIELDS),
            },
            "rejection": {
                "preserves_state": True,
                "feedback_required": True,
                "observables": list(STATE_FIELDS) + list(REJECTION_FIELDS),
            },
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
    ]


def graph_spec(adjacency=None, traversal="bfs", start="A", directed=False,
               topic="graph_traversal_demo"):
    """按冻结接口构造 graph 语义族规格；adjacency 默认为冻结无向图。"""
    adjacency = FROZEN_ADJACENCY if adjacency is None else adjacency
    initial_state = {
        "adjacency": copy.deepcopy(adjacency),
        "traversal": traversal,
        "start": start,
        "directed": directed,
        "frontier": [start],
        "visited": [],
        "last_visited": None,
        "step_count": 0,
        "done": False,
        "initial_adjacency": copy.deepcopy(adjacency),
        "initial_frontier": [start],
        "initial_visited": [],
    }
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": topic,
        "source": {
            "origin": "clarified_default",
            "references": ["W14 graph 语义族合成教学规格（BFS/DFS 邻接表遍历）"],
        },
        "semantics": {
            "family": GRAPH_FAMILY,
            "traversal": traversal,
            "directed": directed,
            "start": start,
            "neighbor_order": "ascending",
        },
        "initial_state": initial_state,
        "actions": _graph_actions(),
        "observables": _graph_observables(),
        "invariants": [
            {"id": "graph_adjacency_valid",
             "check": "邻接表键/排序/无重复/无自环/顶点存在，无向图双向对称且与初始邻接一致",
             "observables": ["adjacency", "initial_adjacency", "directed"]},
            {"id": "graph_frontier_visited_disjoint",
             "check": "frontier 与 visited 均为合法顶点数组、各自无重复且互不相交",
             "observables": ["frontier", "visited"]},
            {"id": "graph_visited_count_matches_step",
             "check": "step_count 等于 visited 长度且 last_visited 与 visited 末尾一致",
             "observables": ["visited", "last_visited", "step_count"]},
            {"id": "graph_done_means_no_frontier",
             "check": "done 为布尔值且当且仅当 frontier 为空时为真",
             "observables": ["frontier", "done"]},
            {"id": "graph_visited_order_connected",
             "check": "visited 以 start 开头且每个后续顶点都由更早顶点沿邻接边到达",
             "observables": ["visited", "adjacency", "start"]},
            {"id": "graph_frontier_reachable",
             "check": "未访问时 frontier 恰为 start，否则每个 frontier 顶点都与某个 visited 顶点相邻",
             "observables": ["frontier", "visited", "adjacency"]},
        ],
        "acceptance": [
            {"id": "graph_traversal_c1",
             "check": "BFS/DFS 逐步遍历、完成拒绝保持状态与复位恢复初态均符合约定",
             "observables": list(STATE_FIELDS)},
        ],
        "presentation": {"layout": "graph", "show_feedback": True},
        "compatibility": {"state_schema": "graph_traversal.v1"},
    }


# ---------------------------------------------------------------------------
# 通用求值与断言辅助
# ---------------------------------------------------------------------------

def _trace(spec, actions):
    trace = spec_mod.evaluate_teaching_spec(spec, copy.deepcopy(actions))
    contracts.validate_semantic_trace(trace, spec)
    return trace


def _view(state, fields=STATE_FIELDS):
    return {name: copy.deepcopy(state[name]) for name in fields}


def _views(trace, fields=STATE_FIELDS):
    return [_view(step["state"], fields) for step in trace["steps"]]


def _all_states_of(trace):
    return [trace["initial_state"], *[step["state"] for step in trace["steps"]],
            trace["terminal_state"]]


def _same_json(left, right):
    return (
        json.dumps(left, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        == json.dumps(right, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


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


def _assert_spec_rejected(spec):
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(spec, [])
    with pytest.raises(ValueError):
        spec_mod.independent_property_checks(spec, {})


# ---------------------------------------------------------------------------
# 二、规格、初始状态与非法输入
# ---------------------------------------------------------------------------

def test_graph_spec_is_valid_serializable_and_immutable():
    spec = graph_spec()
    contracts.validate_teaching_spec(spec)
    spec_mod.evaluate_teaching_spec(spec, [])
    assert len(contracts.teaching_spec_digest(spec)) == 64
    assert json.loads(json.dumps(spec, ensure_ascii=False, sort_keys=True)) == spec

    semantics = spec["semantics"]
    assert semantics == {
        "family": "graph",
        "traversal": "bfs",
        "directed": False,
        "start": "A",
        "neighbor_order": "ascending",
    }
    assert set(semantics) == {
        "family", "traversal", "directed", "start", "neighbor_order",
    }

    observables = spec["observables"]
    assert set(observables) == set(ALL_OBSERVED_FIELDS)
    timings = {name: declaration["timing"] for name, declaration in observables.items()}
    for name in STATE_FIELDS:
        assert timings[name] == "after_action", name
    for name in INITIAL_FIELDS:
        assert timings[name] == "initial", name
    for name in REJECTION_FIELDS:
        assert timings[name] == "on_rejection", name
    assert observables["last_visited"].get("nullable") is True
    for name in ("frontier", "visited", "initial_frontier", "initial_visited",
                 "frontier_on_rejection", "visited_on_rejection"):
        assert observables[name]["kind"] == "array", name
        assert observables[name]["item_kind"] == "string", name
    assert observables["adjacency"]["kind"] == "object"
    assert observables["initial_adjacency"]["kind"] == "object"
    assert observables["directed"]["kind"] == "boolean"
    assert observables["done"]["kind"] == "boolean"
    assert observables["step_count"]["kind"] == "number"

    initial = spec["initial_state"]
    for name in STATE_FIELDS + INITIAL_FIELDS:
        assert name in initial, name
    assert initial["adjacency"] == FROZEN_ADJACENCY
    assert initial["initial_adjacency"] == FROZEN_ADJACENCY
    assert initial["initial_adjacency"] == initial["adjacency"]
    assert initial["traversal"] == "bfs"
    assert initial["start"] == "A"
    assert initial["directed"] is False
    assert initial["frontier"] == ["A"]
    assert initial["visited"] == []
    assert initial["last_visited"] is None
    assert initial["step_count"] == 0
    assert initial["done"] is False
    assert initial["initial_frontier"] == ["A"]
    assert initial["initial_visited"] == []

    actions = {action["name"]: action for action in spec["actions"]}
    assert set(actions) == {"advance", "reset"}
    assert actions["advance"]["kind"] == "advance"
    assert actions["advance"]["params"] == []
    assert actions["reset"]["kind"] == "reset"
    assert actions["reset"]["params"] == []
    for action in spec["actions"]:
        for block in ("completion", "rejection"):
            if block in action:
                assert set(action[block]["observables"]) <= set(observables)

    before_spec = copy.deepcopy(spec)
    sample_actions = [_advance(), _advance(), _reset()]
    before_actions = copy.deepcopy(sample_actions)
    spec_mod.evaluate_teaching_spec(spec, sample_actions)
    assert spec == before_spec
    assert sample_actions == before_actions


def test_graph_initial_state_matches_contract_for_both_traversals():
    for traversal in ("bfs", "dfs"):
        spec = graph_spec(traversal=traversal)
        trace = _trace(spec, [])
        initial = trace["initial_state"]
        assert trace["steps"] == []
        assert trace["violations"] == []
        assert trace["terminal_state"] == initial
        assert _view(initial) == _state_view(
            ["A"], [], None, 0, False, traversal=traversal)
        for name in STATE_FIELDS + INITIAL_FIELDS:
            assert name in initial, name
        assert initial["adjacency"] == FROZEN_ADJACENCY
        assert initial["initial_adjacency"] == FROZEN_ADJACENCY
        assert initial["initial_frontier"] == ["A"]
        assert initial["initial_visited"] == []
        assert initial["frontier_on_rejection"] == ["A"]
        assert initial["visited_on_rejection"] == []

        checks = _all_hold(spec, trace)
        codes = {item["code"] for item in checks}
        assert BASE_GRAPH_CODES <= codes
        assert STATE_MATCH_CODE in codes
        assert codes - GENERIC_CHECK_CODES >= BASE_GRAPH_CODES
        assert all(code.startswith("graph_") or code in GENERIC_CHECK_CODES
                   for code in codes)


def _apply_semantics_patch(spec, patch):
    for key, value in patch.items():
        if value is _DELETE:
            spec["semantics"].pop(key, None)
        else:
            spec["semantics"][key] = value


@pytest.mark.parametrize("name,patch", [
    ("traversal_missing", {"traversal": _DELETE}),
    ("traversal_unknown", {"traversal": "dijkstra"}),
    ("traversal_case", {"traversal": "BFS"}),
    ("traversal_none", {"traversal": None}),
    ("traversal_number", {"traversal": 1}),
    ("directed_int_true", {"directed": 1}),
    ("directed_int_false", {"directed": 0}),
    ("directed_string", {"directed": "false"}),
    ("directed_none", {"directed": None}),
    ("start_missing", {"start": _DELETE}),
    ("start_not_in_adjacency", {"start": "G"}),
    ("start_empty", {"start": ""}),
    ("start_number", {"start": 5}),
    ("start_none", {"start": None}),
    ("neighbor_order_descending", {"neighbor_order": "descending"}),
    ("neighbor_order_case", {"neighbor_order": "Ascending"}),
    ("neighbor_order_number", {"neighbor_order": 1}),
])
def test_graph_rejects_illegal_semantics(name, patch):
    spec = graph_spec()
    _apply_semantics_patch(spec, patch)
    _assert_spec_rejected(spec)


def _adjacency_without_ac_edge():
    adjacency = copy.deepcopy(FROZEN_ADJACENCY)
    adjacency["A"] = ["B"]
    adjacency["C"] = ["D", "E"]
    return adjacency


def _spec_with_adjacency(adjacency, directed=False, start="A"):
    return graph_spec(adjacency=adjacency, directed=directed, start=start)


def _spec_with_initial_mutation(mutate):
    spec = graph_spec()
    mutate(spec["initial_state"])
    return spec


@pytest.mark.parametrize("name,builder", [
    ("adjacency_not_dict", lambda: _spec_with_adjacency(["A", "B"])),
    ("adjacency_empty", lambda: _spec_with_adjacency({})),
    ("adjacency_too_many_vertices",
     lambda: _spec_with_adjacency({f"V{index}": [] for index in range(17)})),
    ("adjacency_key_too_long", lambda: _spec_with_adjacency({"K" * 65: []})),
    ("adjacency_key_non_string", lambda: _spec_with_adjacency({"A": [], 5: []})),
    ("adjacency_neighbors_not_list", lambda: _spec_with_adjacency({"A": "B"})),
    ("adjacency_neighbor_non_string",
     lambda: _spec_with_adjacency({"A": ["B", 1], "B": ["A"]})),
    ("adjacency_neighbor_empty_string",
     lambda: _spec_with_adjacency({"A": ["", "B"], "B": ["A"]})),
    ("adjacency_neighbor_duplicate",
     lambda: _spec_with_adjacency({"A": ["B", "B"], "B": ["A"]})),
    ("adjacency_neighbor_missing",
     lambda: _spec_with_adjacency({"A": ["B", "Z"], "B": ["A"]})),
    ("adjacency_self_loop", lambda: _spec_with_adjacency({"A": ["A", "B"], "B": ["A"]})),
    ("adjacency_unsorted",
     lambda: _spec_with_adjacency({"A": ["C", "B"], "B": ["A"], "C": ["A"]})),
    ("adjacency_asymmetric_undirected",
     lambda: _spec_with_adjacency({"A": ["B"], "B": []})),
    ("start_not_in_adjacency", lambda: graph_spec(start="Z")),
    ("start_empty", lambda: graph_spec(start="")),
    ("initial_frontier_not_start",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"frontier": ["B"]}))),
    ("initial_visited_nonempty",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"visited": ["A"]}))),
    ("initial_last_visited_set",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"last_visited": "A"}))),
    ("initial_step_count_nonzero",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"step_count": 1}))),
    ("initial_done_true",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"done": True}))),
    ("initial_frontier_field_not_start",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"initial_frontier": ["B"]}))),
    ("initial_visited_field_nonempty",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"initial_visited": ["A"]}))),
    ("initial_adjacency_mismatch",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"initial_adjacency": _adjacency_without_ac_edge()}))),
    ("initial_adjacency_field_mismatch",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"adjacency": _adjacency_without_ac_edge()}))),
    ("initial_traversal_mismatch",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"traversal": "dfs"}))),
    ("initial_start_mismatch",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"start": "B"}))),
    ("initial_directed_mismatch",
     lambda: _spec_with_initial_mutation(
         lambda state: state.update({"directed": True}))),
])
def test_graph_rejects_illegal_adjacency_and_inconsistent_initial_state(name, builder):
    _assert_spec_rejected(builder())


def test_graph_rejects_unknown_action_wrong_kind_and_unknown_family():
    spec = graph_spec()
    for raw in (
        {"action": "visit", "args": {}},
        {"action": "Advance", "args": {}},
        {"action": "advance", "args": {"vertex": "A"}},
        {"action": "reset", "args": {"value": 1}},
    ):
        with pytest.raises(ValueError):
            spec_mod.evaluate_teaching_spec(spec, [raw])

    wrong_kind = graph_spec()
    wrong_kind["actions"][0]["kind"] = "mutation"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(wrong_kind, [_advance()])

    bad_family = graph_spec()
    bad_family["semantics"]["family"] = "graph_traversal"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_family, [])
    with pytest.raises(ValueError):
        spec_mod.independent_property_checks(bad_family, {})
    with pytest.raises(ValueError):
        spec_mod._engine_for(graph_spec(), "unknown_family")


# ---------------------------------------------------------------------------
# 三、冻结图与精确遍历序列
# ---------------------------------------------------------------------------

def test_bfs_frozen_trajectory_matches_exact_stepwise_states():
    spec = graph_spec(traversal="bfs")
    expected = _bfs_expected_views()
    trace = _trace(spec, [_advance()] * 6)

    assert [step["accepted"] for step in trace["steps"]] == [True] * 6
    assert trace["violations"] == []
    assert _view(trace["initial_state"]) == expected[0]
    assert _views(trace) == expected[1:]
    assert trace["terminal_state"] == trace["steps"][-1]["state"]

    assert [step["state"]["visited"] for step in trace["steps"]] == [
        ["A"],
        ["A", "B"],
        ["A", "B", "C"],
        ["A", "B", "C", "D"],
        ["A", "B", "C", "D", "E"],
        ["A", "B", "C", "D", "E", "F"],
    ]
    assert [step["state"]["frontier"] for step in trace["steps"]] == [
        ["B", "C"],
        ["C", "D"],
        ["D", "E"],
        ["E", "F"],
        ["F"],
        [],
    ]
    assert [step["state"]["last_visited"] for step in trace["steps"]] == [
        "A", "B", "C", "D", "E", "F"]
    assert [step["state"]["step_count"] for step in trace["steps"]] == [1, 2, 3, 4, 5, 6]
    assert [step["state"]["done"] for step in trace["steps"]] == [
        False, False, False, False, False, True]

    for step in trace["steps"]:
        assert set(step["observables"]) == set(STATE_FIELDS)
        state = step["state"]
        assert state["adjacency"] == FROZEN_ADJACENCY
        assert state["initial_adjacency"] == FROZEN_ADJACENCY
        assert state["initial_frontier"] == ["A"]
        assert state["initial_visited"] == []
        assert state["frontier_on_rejection"] == state["frontier"]
        assert state["visited_on_rejection"] == state["visited"]

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert GRAPH_CHECK_CODES - {RESET_CODE} <= codes
    state_match_steps = {item["step"] for item in checks
                         if item["code"] == STATE_MATCH_CODE}
    assert {1, 2, 3, 4, 5, 6} <= state_match_steps
    assert None in state_match_steps
    monotonic_rows = [item for item in checks if item["code"] == MONOTONIC_CODE]
    assert monotonic_rows and all(item["holds"] is True for item in monotonic_rows)
    assert {item["step"] for item in monotonic_rows} >= {1, 2, 3, 4, 5, 6}


def test_dfs_frozen_trajectory_matches_exact_stepwise_states():
    spec = graph_spec(traversal="dfs")
    expected = _dfs_expected_views()
    trace = _trace(spec, [_advance()] * 6)

    assert [step["accepted"] for step in trace["steps"]] == [True] * 6
    assert trace["violations"] == []
    assert _view(trace["initial_state"]) == expected[0]
    assert _views(trace) == expected[1:]
    assert trace["terminal_state"] == trace["steps"][-1]["state"]

    assert [step["state"]["visited"] for step in trace["steps"]] == [
        ["A"],
        ["A", "B"],
        ["A", "B", "D"],
        ["A", "B", "D", "F"],
        ["A", "B", "D", "F", "C"],
        ["A", "B", "D", "F", "C", "E"],
    ]
    assert [step["state"]["frontier"] for step in trace["steps"]] == [
        ["C", "B"],
        ["C", "D"],
        ["C", "F"],
        ["C"],
        ["E"],
        [],
    ]
    assert [step["state"]["last_visited"] for step in trace["steps"]] == [
        "A", "B", "D", "F", "C", "E"]
    assert [step["state"]["step_count"] for step in trace["steps"]] == [1, 2, 3, 4, 5, 6]
    assert [step["state"]["done"] for step in trace["steps"]] == [
        False, False, False, False, False, True]

    # step3 中 C 已在 frontier 被跳过，F 逆序压栈后位于栈顶。
    assert trace["steps"][2]["state"]["frontier"] == ["C", "F"]
    assert trace["steps"][1]["state"]["frontier"] == ["C", "D"]

    checks = _all_hold(spec, trace)
    codes = {item["code"] for item in checks}
    assert GRAPH_CHECK_CODES - {RESET_CODE} <= codes
    assert STATE_MATCH_CODE in codes
    assert MONOTONIC_CODE in codes


@pytest.mark.parametrize("traversal,rejected_last", [("bfs", "F"), ("dfs", "E")])
def test_graph_done_rejection_and_reset_restore_initial_state(traversal, rejected_last):
    spec = graph_spec(traversal=traversal)
    expected = _expected_views(traversal)

    # 完成后再 advance：拒绝 already_finished 且完整状态不变。
    done_trace = _trace(spec, [_advance()] * 7)
    assert [step["accepted"] for step in done_trace["steps"]] == [True] * 6 + [False]
    assert done_trace["violations"] == [{"code": "already_finished", "step": 7}]
    assert _view(done_trace["steps"][5]["state"]) == expected[-1]
    assert _view(done_trace["steps"][6]["state"]) == expected[-1]
    rejected = done_trace["steps"][6]
    assert rejected["state"] == done_trace["steps"][5]["state"]
    assert rejected["state"]["visited"] == expected[-1]["visited"]
    assert rejected["state"]["frontier"] == []
    assert rejected["state"]["last_visited"] == rejected_last
    assert rejected["state"]["step_count"] == 6
    assert rejected["state"]["done"] is True
    assert set(rejected["observables"]) == set(STATE_FIELDS + REJECTION_FIELDS)
    assert rejected["observables"]["frontier_on_rejection"] == []
    assert rejected["observables"]["visited_on_rejection"] == expected[-1]["visited"]
    assert done_trace["terminal_state"] == done_trace["steps"][5]["state"]

    done_checks = _all_hold(spec, done_trace)
    rejection_rows = [item for item in done_checks
                      if item["code"] == "rejection_preserves_state"]
    assert rejection_rows and all(item["holds"] is True for item in rejection_rows)
    assert {item["step"] for item in rejection_rows} >= {7}
    side_effect_rows = [item for item in done_checks
                        if item["code"] == "rejection_side_effects_absent"]
    assert side_effect_rows and all(item["holds"] is True for item in side_effect_rows)
    assert not any(item["code"] == RESET_CODE for item in done_checks)

    # 中间态 reset 恢复初态。
    mid_trace = _trace(spec, [_advance(), _advance(), _reset()])
    assert [step["accepted"] for step in mid_trace["steps"]] == [True, True, True]
    assert mid_trace["violations"] == []
    assert len(mid_trace["steps"]) == 3
    reset_mid = mid_trace["steps"][2]
    assert reset_mid["action"] == "reset"
    assert reset_mid["state"] == mid_trace["initial_state"]
    assert _view(reset_mid["state"]) == expected[0]
    assert mid_trace["terminal_state"] == mid_trace["initial_state"]
    mid_checks = _all_hold(spec, mid_trace)
    reset_rows = [item for item in mid_checks if item["code"] == RESET_CODE]
    assert reset_rows and all(item["holds"] is True for item in reset_rows)
    assert {item["step"] for item in reset_rows} >= {3}

    # 终态后 reset 恢复初态。
    terminal_reset = _trace(spec, [_advance()] * 7 + [_reset()])
    assert [step["accepted"] for step in terminal_reset["steps"]] == (
        [True] * 6 + [False, True])
    assert terminal_reset["violations"] == [{"code": "already_finished", "step": 7}]
    assert terminal_reset["steps"][6]["state"] == terminal_reset["steps"][5]["state"]
    reset_terminal = terminal_reset["steps"][7]
    assert reset_terminal["action"] == "reset"
    assert reset_terminal["state"] == terminal_reset["initial_state"]
    assert _view(reset_terminal["state"]) == expected[0]
    assert terminal_reset["terminal_state"] == terminal_reset["initial_state"]
    terminal_checks = _all_hold(spec, terminal_reset)
    terminal_reset_rows = [item for item in terminal_checks
                           if item["code"] == RESET_CODE]
    assert terminal_reset_rows and all(
        item["holds"] is True for item in terminal_reset_rows)
    assert {item["step"] for item in terminal_reset_rows} >= {8}


@pytest.mark.parametrize("traversal", ["bfs", "dfs"])
def test_graph_single_vertex_completes_once_and_rejects_after_done(traversal):
    adjacency = {"S": []}
    spec = graph_spec(adjacency=adjacency, start="S", traversal=traversal)
    trace = _trace(spec, [_advance()])
    assert trace["violations"] == []
    assert [step["accepted"] for step in trace["steps"]] == [True]
    assert _view(trace["initial_state"]) == _state_view(
        ["S"], [], None, 0, False, traversal=traversal, adjacency=adjacency,
        start="S")
    assert _views(trace) == [_state_view(
        [], ["S"], "S", 1, True, traversal=traversal, adjacency=adjacency,
        start="S")]
    assert trace["terminal_state"] == trace["steps"][0]["state"]
    _all_hold(spec, trace)

    rejected_trace = _trace(spec, [_advance(), _advance()])
    assert [step["accepted"] for step in rejected_trace["steps"]] == [True, False]
    assert rejected_trace["violations"] == [{"code": "already_finished", "step": 2}]
    assert rejected_trace["steps"][1]["state"] == rejected_trace["steps"][0]["state"]
    assert rejected_trace["steps"][1]["state"]["visited"] == ["S"]
    assert rejected_trace["steps"][1]["state"]["frontier"] == []
    assert rejected_trace["steps"][1]["state"]["done"] is True
    checks = _all_hold(spec, rejected_trace)
    rejection_rows = [item for item in checks
                      if item["code"] == "rejection_preserves_state"]
    assert rejection_rows and all(item["holds"] is True for item in rejection_rows)
    assert {item["step"] for item in rejection_rows} >= {2}


def test_graph_directed_graph_uses_only_outgoing_adjacency():
    adjacency = {"A": ["B"], "B": ["C"], "C": [], "D": ["A"]}
    for traversal in ("bfs", "dfs"):
        spec = graph_spec(
            adjacency=adjacency, start="A", directed=True, traversal=traversal)
        contracts.validate_teaching_spec(spec)
        trace = _trace(spec, [_advance()] * 3)
        assert [step["accepted"] for step in trace["steps"]] == [True, True, True]
        assert trace["violations"] == []
        assert trace["initial_state"]["directed"] is True
        assert trace["initial_state"]["adjacency"] == adjacency
        views = _views(trace)
        assert [view["visited"] for view in views] == [
            ["A"], ["A", "B"], ["A", "B", "C"]]
        assert [view["frontier"] for view in views] == [["B"], ["C"], []]
        assert [view["last_visited"] for view in views] == ["A", "B", "C"]
        assert [view["done"] for view in views] == [False, False, True]
        for state in _all_states_of(trace):
            assert state["adjacency"] == adjacency
            assert "D" not in state["visited"]
            assert "D" not in state["frontier"]
        _all_hold(spec, trace)

        after_done = _trace(spec, [_advance()] * 4)
        assert [step["accepted"] for step in after_done["steps"]] == [
            True, True, True, False]
        assert after_done["violations"] == [{"code": "already_finished", "step": 4}]
        assert after_done["steps"][3]["state"] == after_done["steps"][2]["state"]
        _all_hold(spec, after_done)


@pytest.mark.parametrize("traversal", ["bfs", "dfs"])
def test_graph_disconnected_graph_traverses_only_start_component(traversal):
    adjacency = {"A": ["B"], "B": ["A"], "C": ["D"], "D": ["C"]}
    spec = graph_spec(adjacency=adjacency, start="A", traversal=traversal)
    trace = _trace(spec, [_advance(), _advance()])
    assert trace["violations"] == []
    assert _view(trace["initial_state"]) == _state_view(
        ["A"], [], None, 0, False, traversal=traversal, adjacency=adjacency)
    assert _views(trace) == [
        _state_view(["B"], ["A"], "A", 1, False,
                    traversal=traversal, adjacency=adjacency),
        _state_view([], ["A", "B"], "B", 2, True,
                    traversal=traversal, adjacency=adjacency),
    ]
    for state in _all_states_of(trace):
        assert "C" not in state["visited"]
        assert "D" not in state["visited"]
        assert "C" not in state["frontier"]
        assert "D" not in state["frontier"]
    _all_hold(spec, trace)

    rejected_trace = _trace(spec, [_advance(), _advance(), _advance()])
    assert [step["accepted"] for step in rejected_trace["steps"]] == [
        True, True, False]
    assert rejected_trace["violations"] == [
        {"code": "already_finished", "step": 3}]
    assert rejected_trace["steps"][2]["state"] == rejected_trace["steps"][1]["state"]
    _all_hold(spec, rejected_trace)


# ---------------------------------------------------------------------------
# 四、独立属性检查与篡改检测
# ---------------------------------------------------------------------------

def test_graph_property_check_codes_hold_on_normal_trajectories():
    bfs_spec = graph_spec(traversal="bfs")
    dfs_spec = graph_spec(traversal="dfs")
    single_spec = graph_spec(adjacency={"S": []}, start="S", traversal="bfs")
    directed_spec = graph_spec(
        adjacency={"A": ["B"], "B": ["C"], "C": [], "D": ["A"]},
        start="A", directed=True, traversal="bfs",
    )
    scenarios = [
        ("bfs", bfs_spec, [_advance()] * 6, False),
        ("dfs", dfs_spec, [_advance()] * 6, False),
        ("bfs_done_reject_reset", bfs_spec, [_advance()] * 7 + [_reset()], True),
        ("directed", directed_spec, [_advance()] * 3, False),
        ("single_vertex", single_spec, [_advance()], False),
    ]
    for name, spec, actions, has_reset in scenarios:
        trace = _trace(spec, actions)
        assert _failed_codes(spec, trace) == set(), name
        checks = _all_hold(spec, trace)
        codes = {item["code"] for item in checks}
        assert BASE_GRAPH_CODES <= codes, name
        assert STATE_MATCH_CODE in codes, name
        assert MONOTONIC_CODE in codes, name
        assert codes - GENERIC_CHECK_CODES >= BASE_GRAPH_CODES, name
        if has_reset:
            assert RESET_CODE in codes, name
            reset_rows = [item for item in checks if item["code"] == RESET_CODE]
            assert reset_rows and all(item["holds"] is True for item in reset_rows)
            assert {item["step"] for item in reset_rows} >= {len(trace["steps"])}
        else:
            assert RESET_CODE not in codes, name
        state_match_rows = [item for item in checks if item["code"] == STATE_MATCH_CODE]
        assert state_match_rows and all(
            item["holds"] is True for item in state_match_rows)
        assert {1, *(range(2, len(trace["steps"]) + 1))} <= {
            item["step"] for item in state_match_rows if item["step"] is not None}
        if any(not step["accepted"] for step in trace["steps"]):
            rejection_rows = [item for item in checks
                              if item["code"] == "rejection_preserves_state"]
            assert rejection_rows and all(
                item["holds"] is True for item in rejection_rows), name
            side_effects = [item for item in checks
                            if item["code"] == "rejection_side_effects_absent"]
            assert side_effects and all(
                item["holds"] is True for item in side_effects), name


def _step_state(trace, position):
    return trace["steps"][position - 1]["state"]


def _alternate_undirected_adjacency():
    """合法但缺少 A-C 边的无向邻接表，用于内容/一致性篡改。"""
    adjacency = copy.deepcopy(FROZEN_ADJACENCY)
    adjacency["A"] = ["B"]
    adjacency["C"] = ["D", "E"]
    return adjacency


def _directed_fixture():
    adjacency = {"A": ["B"], "B": [], "C": ["A"]}
    spec = graph_spec(adjacency=adjacency, start="A", directed=True, traversal="bfs")
    trace = _trace(spec, [_advance(), _advance()])
    return spec, trace


def _base_fixture():
    spec = graph_spec(traversal="bfs")
    reset_trace = _trace(spec, [_advance()] * 7 + [_reset()])
    complete_trace = _trace(spec, [_advance()] * 6)
    return spec, reset_trace, complete_trace


def _tamper_cases():
    """每项篡改都只动 trace 状态；返回 (name, base, mutate, required graph code)。"""

    def adjacency_not_dict(trace):
        _step_state(trace, 1)["adjacency"] = ["A", "B"]

    def adjacency_asymmetric(trace):
        state = _step_state(trace, 1)
        adjacency = copy.deepcopy(state["adjacency"])
        adjacency["B"] = ["D"]
        state["adjacency"] = adjacency

    def adjacency_unsorted(trace):
        state = _step_state(trace, 1)
        adjacency = copy.deepcopy(state["adjacency"])
        adjacency["A"] = ["C", "B"]
        state["adjacency"] = adjacency

    def adjacency_content_differs(trace):
        _step_state(trace, 1)["adjacency"] = _alternate_undirected_adjacency()

    def adjacency_neighbor_missing(trace):
        state = _step_state(trace, 1)
        adjacency = copy.deepcopy(state["adjacency"])
        adjacency["A"] = ["B", "Z"]
        state["adjacency"] = adjacency

    def adjacency_duplicate_neighbor(trace):
        state = _step_state(trace, 1)
        adjacency = copy.deepcopy(state["adjacency"])
        adjacency["A"] = ["B", "B", "C"]
        state["adjacency"] = adjacency

    def adjacency_self_loop(trace):
        state = _step_state(trace, 1)
        adjacency = copy.deepcopy(state["adjacency"])
        adjacency["A"] = ["A", "B", "C"]
        state["adjacency"] = adjacency

    def initial_adjacency_in_step(trace):
        _step_state(trace, 1)["initial_adjacency"] = _alternate_undirected_adjacency()

    def initial_adjacency_in_initial(trace):
        trace["initial_state"]["initial_adjacency"] = _alternate_undirected_adjacency()

    def adjacency_in_initial(trace):
        trace["initial_state"]["adjacency"] = _alternate_undirected_adjacency()

    def frontier_duplicate(trace):
        _step_state(trace, 1)["frontier"] = ["B", "B"]

    def visited_duplicate(trace):
        state = _step_state(trace, 2)
        state["visited"] = ["A", "A"]
        state["last_visited"] = "A"

    def frontier_visited_intersect(trace):
        _step_state(trace, 2)["frontier"] = ["C", "D", "A"]

    def frontier_illegal_vertex(trace):
        _step_state(trace, 1)["frontier"] = ["B", "Z"]

    def frontier_non_string(trace):
        _step_state(trace, 1)["frontier"] = ["B", 1]

    def visited_illegal_vertex(trace):
        state = _step_state(trace, 2)
        state["visited"] = ["A", "Z"]
        state["last_visited"] = "Z"

    def visited_non_string(trace):
        _step_state(trace, 1)["visited"] = ["A", 1]

    def step_count_mismatch(trace):
        _step_state(trace, 2)["step_count"] = 5

    def step_count_negative(trace):
        _step_state(trace, 2)["step_count"] = -1

    def step_count_non_int(trace):
        _step_state(trace, 2)["step_count"] = "2"

    def step_count_rollback(trace):
        _step_state(trace, 3)["step_count"] = 1

    def last_visited_wrong(trace):
        _step_state(trace, 2)["last_visited"] = "A"

    def last_visited_none(trace):
        _step_state(trace, 2)["last_visited"] = None

    def last_visited_with_empty_visited(trace):
        trace["initial_state"]["last_visited"] = "A"

    def done_true_with_frontier(trace):
        _step_state(trace, 1)["done"] = True

    def done_non_bool(trace):
        _step_state(trace, 1)["done"] = 0

    def terminal_done_false(trace):
        trace["terminal_state"]["done"] = False

    def visited_order_first_not_start(trace):
        state = _step_state(trace, 2)
        state["visited"] = ["B", "A"]
        state["last_visited"] = "A"

    def visited_order_no_earlier_adjacency(trace):
        state = _step_state(trace, 2)
        state["visited"] = ["A", "F"]
        state["last_visited"] = "F"

    def visited_order_directed_reverse(trace):
        state = _step_state(trace, 2)
        state["visited"] = ["A", "C"]
        state["last_visited"] = "C"

    def frontier_unreachable(trace):
        _step_state(trace, 1)["frontier"] = ["B", "E"]

    def initial_frontier_not_start(trace):
        trace["initial_state"]["frontier"] = ["B"]

    def reset_not_restored(trace):
        state = trace["steps"][7]["state"]
        state["frontier"] = ["B", "C"]
        state["visited"] = ["A"]
        state["last_visited"] = "A"
        state["step_count"] = 1
        state["done"] = False

    def traversal_mismatch(trace):
        _step_state(trace, 1)["traversal"] = "dfs"

    def directed_mismatch(trace):
        _step_state(trace, 1)["directed"] = True

    def start_mismatch(trace):
        _step_state(trace, 1)["start"] = "B"

    return (
        ("adjacency_not_dict", "reset", adjacency_not_dict,
         {"graph_adjacency_valid"}),
        ("adjacency_asymmetric", "reset", adjacency_asymmetric,
         {"graph_adjacency_valid"}),
        ("adjacency_unsorted", "reset", adjacency_unsorted,
         {"graph_adjacency_valid"}),
        ("adjacency_content_differs", "reset", adjacency_content_differs,
         {"graph_adjacency_valid"}),
        ("adjacency_neighbor_missing", "reset", adjacency_neighbor_missing,
         {"graph_adjacency_valid"}),
        ("adjacency_duplicate_neighbor", "reset", adjacency_duplicate_neighbor,
         {"graph_adjacency_valid"}),
        ("adjacency_self_loop", "reset", adjacency_self_loop,
         {"graph_adjacency_valid"}),
        ("initial_adjacency_in_step", "reset", initial_adjacency_in_step,
         {"graph_adjacency_valid"}),
        ("initial_adjacency_in_initial", "reset", initial_adjacency_in_initial,
         {"graph_adjacency_valid"}),
        ("adjacency_in_initial", "reset", adjacency_in_initial,
         {"graph_adjacency_valid"}),
        ("frontier_duplicate", "reset", frontier_duplicate,
         {"graph_frontier_visited_disjoint"}),
        ("visited_duplicate", "reset", visited_duplicate,
         {"graph_frontier_visited_disjoint"}),
        ("frontier_visited_intersect", "reset", frontier_visited_intersect,
         {"graph_frontier_visited_disjoint"}),
        ("frontier_illegal_vertex", "reset", frontier_illegal_vertex,
         {"graph_frontier_visited_disjoint"}),
        ("frontier_non_string", "reset", frontier_non_string,
         {"graph_frontier_visited_disjoint"}),
        ("visited_illegal_vertex", "reset", visited_illegal_vertex,
         {"graph_frontier_visited_disjoint"}),
        ("visited_non_string", "reset", visited_non_string,
         {"graph_frontier_visited_disjoint"}),
        ("step_count_mismatch", "reset", step_count_mismatch,
         {"graph_visited_count_matches_step"}),
        ("step_count_negative", "reset", step_count_negative,
         {"graph_visited_count_matches_step"}),
        ("step_count_non_int", "reset", step_count_non_int,
         {"graph_visited_count_matches_step"}),
        ("step_count_rollback", "reset", step_count_rollback,
         {"graph_step_count_monotonic"}),
        ("last_visited_wrong", "reset", last_visited_wrong,
         {"graph_visited_count_matches_step"}),
        ("last_visited_none", "reset", last_visited_none,
         {"graph_visited_count_matches_step"}),
        ("last_visited_with_empty_visited", "reset", last_visited_with_empty_visited,
         {"graph_visited_count_matches_step"}),
        ("done_true_with_frontier", "reset", done_true_with_frontier,
         {"graph_done_means_no_frontier"}),
        ("done_non_bool", "reset", done_non_bool,
         {"graph_done_means_no_frontier"}),
        ("terminal_done_false", "complete", terminal_done_false,
         {"graph_done_means_no_frontier"}),
        ("visited_order_first_not_start", "reset", visited_order_first_not_start,
         {"graph_visited_order_connected"}),
        ("visited_order_no_earlier_adjacency", "reset",
         visited_order_no_earlier_adjacency, {"graph_visited_order_connected"}),
        ("visited_order_directed_reverse", "directed", visited_order_directed_reverse,
         {"graph_visited_order_connected"}),
        ("frontier_unreachable", "reset", frontier_unreachable,
         {"graph_frontier_reachable"}),
        ("initial_frontier_not_start", "reset", initial_frontier_not_start,
         {"graph_frontier_reachable"}),
        ("reset_not_restored", "reset", reset_not_restored,
         {"graph_reset_restores_initial"}),
        ("traversal_mismatch", "reset", traversal_mismatch,
         {"graph_state_matches_semantics"}),
        ("directed_mismatch", "reset", directed_mismatch,
         {"graph_state_matches_semantics"}),
        ("start_mismatch", "reset", start_mismatch,
         {"graph_state_matches_semantics"}),
    )


def test_graph_tampered_states_are_flagged_by_graph_specific_checks():
    spec, reset_trace, complete_trace = _base_fixture()
    directed_spec, directed_trace = _directed_fixture()
    traces = {
        "reset": (spec, reset_trace),
        "complete": (spec, complete_trace),
        "directed": (directed_spec, directed_trace),
    }
    # 未篡改轨迹不得出现任何 False。
    for base_name, (base_spec, base_trace) in traces.items():
        assert _failed_codes(base_spec, base_trace) == set(), base_name

    for name, base_key, mutate, required_codes in _tamper_cases():
        base_spec, base_trace = traces[base_key]
        tampered = copy.deepcopy(base_trace)
        mutate(tampered)
        failed = _failed_codes(base_spec, tampered)
        assert failed, name
        # 不能只依赖 step_state_matches_expected，必须出现其它独立检查失败。
        assert failed - {"step_state_matches_expected"}, (name, failed)
        assert failed - GENERIC_CHECK_CODES, (name, failed)
        graph_failed = {code for code in failed if code.startswith("graph_")}
        assert graph_failed, (name, failed)
        assert required_codes <= failed, (name, required_codes, failed)


def test_graph_tampered_initial_and_terminal_check_edges():
    spec, reset_trace, complete_trace = _base_fixture()

    # 初始状态篡改由 graph_* 状态检查捕获，而不是只靠 initial_state_matches_expected。
    tampered_initial = copy.deepcopy(reset_trace)
    tampered_initial["initial_state"]["adjacency"] = _alternate_undirected_adjacency()
    failed = _failed_codes(spec, tampered_initial)
    assert "initial_state_matches_expected" in failed
    assert "graph_adjacency_valid" in failed
    assert failed - GENERIC_CHECK_CODES

    # 终态篡改由 graph_* 状态检查捕获，而不是只靠 terminal_state_matches_expected。
    tampered_terminal = copy.deepcopy(complete_trace)
    tampered_terminal["terminal_state"]["visited"] = ["A", "F"]
    tampered_terminal["terminal_state"]["step_count"] = 2
    tampered_terminal["terminal_state"]["last_visited"] = "F"
    tampered_terminal["terminal_state"]["frontier"] = ["C", "E"]
    tampered_terminal["terminal_state"]["done"] = False
    failed = _failed_codes(spec, tampered_terminal)
    assert "terminal_state_matches_expected" in failed
    assert "graph_state_matches_semantics" in failed
    assert "graph_visited_order_connected" in failed
    assert "graph_frontier_reachable" in failed
    assert failed - GENERIC_CHECK_CODES

    # 缺乏 graph_* 列报的既有族不受影响；未知 family 仍抛 ValueError。
    bad_family = graph_spec()
    bad_family["semantics"]["family"] = "unknown_graph_family"
    with pytest.raises(ValueError):
        spec_mod.evaluate_teaching_spec(bad_family, [])


# ---------------------------------------------------------------------------
# 五、既有语义族回归
# ---------------------------------------------------------------------------

def _fixture_topics_for_regression():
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


def test_existing_families_emit_no_graph_check_codes_or_failures():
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
    for label, topic in _fixture_topics_for_regression().items():
        spec = topic["spec"]
        family = spec.get("semantics", {}).get("family")
        if family == GRAPH_FAMILY:
            continue
        covered.add(family)
        trace = _trace(spec, copy.deepcopy(topic["preflight_actions"]))
        gaps.append((label, spec, trace))

    assert {
        "linear_sequence", "tree", "recursion", "tournament_tree",
        "multi_stack", "sorting", "hash_table",
    } <= covered

    graph_state_names = (
        "adjacency", "directed", "frontier", "visited", "last_visited",
        "step_count", "initial_adjacency", "initial_frontier", "initial_visited",
        "frontier_on_rejection", "visited_on_rejection",
    )
    for label, spec, trace in gaps:
        checks = _all_hold(spec, trace)
        codes = {item["code"] for item in checks}
        failed = {item["code"] for item in checks if item["holds"] is False}
        assert failed == set(), label
        assert not any(code.startswith("graph_") for code in codes), (label, codes)
        assert not any(code.startswith("graph_") for code in failed), label
        for state in _all_states_of(trace):
            for name in graph_state_names:
                assert name not in state, (label, name)


# ---------------------------------------------------------------------------
# 六、扩展夹具与 14×7 场景矩阵
# ---------------------------------------------------------------------------

def _extension_payload():
    payload = json.loads(extension.EXTENSION_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == "visual_w14_extension_topics.v1"
    assert payload["version"] == 1
    return payload, {topic["id"]: topic for topic in payload["topics"]}


def test_extension_fixture_adds_graph_bfs_and_graph_dfs_topics():
    payload, topics = _extension_payload()
    assert len(payload["topics"]) == 10
    assert len(topics) == 10
    assert {"graph_bfs", "graph_dfs"} <= set(topics)
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert {"graph_bfs", "graph_dfs"} <= set(extension.EXPECTED_EXTENSION_IDS)
    assert set(topics) == set(extension.EXPECTED_EXTENSION_IDS)

    for topic_id, traversal in (("graph_bfs", "bfs"), ("graph_dfs", "dfs")):
        topic = topics[topic_id]
        spec = topic["spec"]
        contracts.validate_teaching_spec(spec)
        assert spec["semantics"] == {
            "family": "graph",
            "traversal": traversal,
            "directed": False,
            "start": "A",
            "neighbor_order": "ascending",
        }
        initial = spec["initial_state"]
        assert initial["adjacency"] == FROZEN_ADJACENCY
        assert initial["initial_adjacency"] == FROZEN_ADJACENCY
        assert initial["traversal"] == traversal
        assert initial["start"] == "A"
        assert initial["directed"] is False
        assert initial["frontier"] == ["A"]
        assert initial["visited"] == []
        assert initial["last_visited"] is None
        assert initial["step_count"] == 0
        assert initial["done"] is False
        assert initial["initial_frontier"] == ["A"]
        assert initial["initial_visited"] == []
        for name in ALL_OBSERVED_FIELDS:
            assert name in spec["observables"], (topic_id, name)
        for name in STATE_FIELDS + INITIAL_FIELDS:
            assert name in initial, (topic_id, name)
        timings = {
            name: declaration["timing"] for name, declaration in spec["observables"].items()
        }
        for name in STATE_FIELDS:
            assert timings[name] == "after_action", (topic_id, name)
        for name in INITIAL_FIELDS:
            assert timings[name] == "initial", (topic_id, name)
        for name in REJECTION_FIELDS:
            assert timings[name] == "on_rejection", (topic_id, name)
        assert {action["name"]: action["kind"] for action in spec["actions"]} == {
            "advance": "advance",
            "reset": "reset",
        }

        preflight = _trace(spec, topic["preflight_actions"])
        preflight_checks = _all_hold(spec, preflight)
        preflight_codes = {item["code"] for item in preflight_checks}
        assert BASE_GRAPH_CODES <= preflight_codes, topic_id
        assert STATE_MATCH_CODE in preflight_codes, topic_id
        assert MONOTONIC_CODE in preflight_codes, topic_id
        for state in _all_states_of(preflight):
            for name in ALL_OBSERVED_FIELDS:
                assert name in state, (topic_id, name)

        cases = topic["semantic_cases"]
        assert len(cases) >= 3, topic_id
        expected_views = _expected_views(traversal)
        full_cases = []
        single_cases = []
        done_reject_cases = []
        traces_by_name = {}
        for case in cases:
            find_names = [item["action"] for item in case["actions"]]
            if find_names == ["advance"] * 6:
                full_cases.append(case)
            if find_names == ["advance"]:
                single_cases.append(case)
            if "reset" in find_names and find_names.count("advance") >= 7:
                done_reject_cases.append(case)
            trace = _trace(spec, case["actions"])
            contracts.validate_semantic_trace(trace, spec)
            checks = _all_hold(spec, trace)
            assert BASE_GRAPH_CODES <= {item["code"] for item in checks}, (
                topic_id, case["name"])
            assert trace.get("violations", []) == case.get("violations", []), (
                topic_id, case["name"])
            terminal = trace["terminal_state"]
            assert set(case["expected"]) <= set(spec["observables"]), (
                topic_id, case["name"])
            assert set(STATE_FIELDS) <= set(case["expected"]), (
                topic_id, case["name"])
            for key, value in case["expected"].items():
                assert key in terminal, (topic_id, case["name"], key)
                assert _same_json(terminal[key], value), (topic_id, case["name"], key)
            for state in _all_states_of(trace):
                for name in ALL_OBSERVED_FIELDS:
                    assert name in state, (topic_id, case["name"], name)
            traces_by_name[case["name"]] = trace

        assert full_cases, topic_id
        assert single_cases, topic_id
        assert done_reject_cases, topic_id

        for case in full_cases:
            trace = traces_by_name[case["name"]]
            assert trace["violations"] == [], (topic_id, case["name"])
            assert _view(trace["initial_state"]) == expected_views[0], (
                topic_id, case["name"])
            assert _views(trace) == expected_views[1:], (topic_id, case["name"])
            assert trace["terminal_state"] == trace["steps"][-1]["state"]

        for case in single_cases:
            trace = traces_by_name[case["name"]]
            assert trace["violations"] == [], (topic_id, case["name"])
            assert _views(trace) == [expected_views[1]], (topic_id, case["name"])

        for case in done_reject_cases:
            trace = traces_by_name[case["name"]]
            assert trace["violations"] == [{"code": "already_finished", "step": 7}], (
                topic_id, case["name"])
            assert [step["accepted"] for step in trace["steps"]] == [
                True] * 6 + [False, True]
            assert trace["steps"][6]["state"] == trace["steps"][5]["state"]
            assert trace["steps"][-1]["action"] == "reset"
            assert trace["steps"][-1]["state"] == trace["initial_state"]
            assert trace["terminal_state"] == trace["initial_state"]
            assert _view(trace["terminal_state"]) == expected_views[0]
            checks = spec_mod.independent_property_checks(spec, trace)
            reset_rows = [item for item in checks if item["code"] == RESET_CODE]
            assert reset_rows and all(item["holds"] is True for item in reset_rows)
            assert {item["step"] for item in reset_rows} >= {len(trace["steps"])}


def test_extension_validation_reports_fourteen_topics_and_ninety_eight_zero_paid_scenarios():
    assert len(extension.EXPECTED_EXTENSION_IDS) == 10
    assert {"graph_bfs", "graph_dfs"} <= set(extension.EXPECTED_EXTENSION_IDS)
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
    assert len([row for row in rows if row["source"] == "frozen"]) == 4
    for row in rows:
        assert row["ok"] is True, row["id"]
        assert row["semantic_ok"] is True, row["id"]
        assert row["controls_ok"] is True, row["id"]
        assert row["compose_protocol_ok"] is True, row["id"]
        assert row["passed"] == row["total"] == 7, row["id"]

    for topic_id in ("graph_bfs", "graph_dfs"):
        row = by_id[topic_id]
        assert row["source"] == "extension", topic_id
        assert row["ok"] is True, topic_id
        assert row["semantic_ok"] is True, topic_id
        assert row["controls_ok"] is True, topic_id
        assert row["compose_protocol_ok"] is True, topic_id
        assert row["passed"] == 7, topic_id
        assert row["total"] == 7, topic_id
        assert sorted(row["scenarios"]) == sorted([
            "first_pass", *extension.FAILURE_MODES,
            "unknown_diagnostic", "repair_insufficient",
        ]), topic_id
        assert all(item["matched"] is True for item in row["scenarios"].values()), (
            topic_id)

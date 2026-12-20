"""同图广度优先与深度优先遍历参考程序的独立交叉校验。"""
import copy
from collections import deque
import random

import pytest

from app.services.visual_oracle import traversal_cases

GRAPH_SCHEMA = "traversal.graph.v1"
GRAPH_FRAMES = ("bfsOrder", "dfsOrder")
ALLOWED_SELECTORS = {"#next", "#runAll", "#reset"}
MAX_NODES = 32
MAX_IDENTIFIER = 24
RANDOM_SEED = 20261220


def _independent_bfs(start, adjacency):
    """用 deque 按邻接顺序独立计算广度优先访问序列，只遍历起点可达部分。"""
    queue = deque([start])
    seen = {start}
    order = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for neighbor in adjacency[node]:
            if neighbor not in seen:
                seen.add(neighbor)
                queue.append(neighbor)
    return order


def _independent_dfs(start, adjacency):
    """用迭代栈和逆序压入独立计算深度优先先序，不复制递归实现。"""
    order = []
    seen = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        order.append(node)
        for neighbor in reversed(adjacency[node]):
            stack.append(neighbor)
    return order


def _independent_orders(start, adjacency):
    return _independent_bfs(start, adjacency), _independent_dfs(start, adjacency)


def _new_stats():
    return {
        "next_steps": 0,
        "next_positions": set(),
        "run_all_steps": 0,
        "reset_steps": 0,
        "cases": 0,
    }


def _check_expected(expected, bfs_order, dfs_order, cursor):
    assert isinstance(expected, dict), "预期必须为对象"
    assert set(expected) == set(GRAPH_FRAMES), "图遍历预期必须完整且仅含两个序列字段"
    assert expected["bfsOrder"] == bfs_order[:cursor], "bfsOrder 与独立广度优先遍历不一致"
    assert expected["dfsOrder"] == dfs_order[:cursor], "dfsOrder 与独立深度优先遍历不一致"


def _verify_graph_cases(start, adjacency, cases, stats=None):
    """独立解释 click 动作，逐帧核对 #next、#runAll、#reset 与用例终态。"""
    assert isinstance(cases, list) and cases, "用例列表不能为空"
    if stats is None:
        stats = _new_stats()
    bfs_order, dfs_order = _independent_orders(start, adjacency)
    assert len(bfs_order) == len(dfs_order), "独立广度与深度遍历的可达节点数应一致"
    total = len(bfs_order)
    for case in cases:
        assert isinstance(case, dict), "用例必须为对象"
        steps = case.get("steps")
        assert isinstance(steps, list) and steps, "用例必须有动作"
        cursor = 0
        for step in steps:
            assert isinstance(step, dict), "动作必须为对象"
            action = step.get("action")
            selector = step.get("selector")
            value = step.get("value", "")
            assert action == "click", "图遍历协议仅支持 click 动作"
            assert selector in ALLOWED_SELECTORS, "图遍历协议不支持该控件"
            assert value == "", "click 不应携带非空取值"
            assert "expected" in step, "每个点击动作都必须提供逐帧预期"
            if selector == "#next":
                assert cursor < total, "访问完可达节点后不应继续 #next"
                cursor += 1
                stats["next_steps"] += 1
                stats["next_positions"].add(cursor)
            elif selector == "#runAll":
                cursor = total
                stats["run_all_steps"] += 1
            else:
                cursor = 0
                stats["reset_steps"] += 1
            _check_expected(step["expected"], bfs_order, dfs_order, cursor)
        _check_expected(case.get("expected"), bfs_order, dfs_order, cursor)
        stats["cases"] += 1
    return stats


def _assert_graph_coverage(start, adjacency, stats):
    bfs_order, _ = _independent_orders(start, adjacency)
    total = len(bfs_order)
    assert stats["next_positions"] >= set(range(1, total + 1)), "必须覆盖全部可达节点的每一帧 #next"
    assert stats["run_all_steps"] >= 1, "必须覆盖 #runAll"
    assert stats["reset_steps"] >= 1, "必须覆盖 #reset"


def _validate_graph_cases(state, cases):
    stats = _verify_graph_cases(state["start"], state["adjacency"], cases)
    _assert_graph_coverage(state["start"], state["adjacency"], stats)
    return stats


def _verify_graph(state):
    snapshot = copy.deepcopy(state)
    cases = traversal_cases(state, GRAPH_SCHEMA)
    assert state == snapshot, "用例生成不应修改输入状态"
    stats = _validate_graph_cases(state, cases)
    assert state == snapshot, "交叉校验不应修改输入状态"
    return cases, stats


def _raw_state(start, adjacency):
    return {"traversalKind": "graph-v1", "start": start, "adjacency": adjacency}


def _state(start, adjacency, order=None):
    keys = list(adjacency) if order is None else list(order)
    return {
        "traversalKind": "graph-v1",
        "start": start,
        "adjacency": {key: list(adjacency[key]) for key in keys},
    }


def _click_steps(cases):
    for case in cases:
        for step in case["steps"]:
            if isinstance(step, dict) and step.get("action") == "click":
                yield step


def _click_step(cases, selector):
    for step in _click_steps(cases):
        if step.get("selector") == selector:
            return step
    raise AssertionError(f"缺少 {selector} 步骤")


def _chain_state(size):
    keys = [f"v{index:02d}" for index in range(size)]
    adjacency = {
        key: ([keys[index + 1]] if index + 1 < size else [])
        for index, key in enumerate(keys)
    }
    return _state(keys[0], adjacency, order=list(reversed(keys)))


def _valid_fixtures():
    return [
        ("isolated_start", _state("only", {"only": []})),
        ("isolated_with_disconnected", _state(
            "s",
            {"s": ["t"], "t": ["s"], "island": []},
            order=["island", "t", "s"],
        )),
        ("directed_cycle", _state(
            "b",
            {"a": ["b"], "b": ["c"], "c": ["a"]},
            order=["c", "b", "a"],
        )),
        ("self_loop", _state("x", {"x": ["x", "y"], "y": ["x"]})),
        ("diamond", _state(
            "a",
            {"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": []},
        )),
        ("disconnected_components", _state(
            "b",
            {
                "a": ["b"], "b": ["c"], "c": [],
                "x": ["y"], "y": ["z"], "z": ["x"],
            },
            order=["z", "x", "a", "y", "c", "b"],
        )),
        ("directed_back_edge", _state(
            "a",
            {"a": ["b", "c"], "b": ["c"], "c": ["a"]},
        )),
        ("unsorted_labels", _state(
            "z9",
            {"z9": ["a1", "M2"], "a1": ["0b"], "M2": ["0b"], "0b": []},
        )),
        ("adjacency_duplicates", _state(
            "A",
            {"A": ["B", "B", "C"], "B": ["B", "C"], "C": []},
        )),
        ("max_32_nodes", _chain_state(MAX_NODES)),
    ]


@pytest.mark.parametrize(
    "state",
    [fixture[1] for fixture in _valid_fixtures()],
    ids=[fixture[0] for fixture in _valid_fixtures()],
)
def test_reference_graph_cases_follow_protocol(state):
    _verify_graph(state)


def test_isolated_start_only_visits_reachable_node():
    state = _state("only", {"only": [], "ghost": ["only"]})
    cases, stats = _verify_graph(state)
    assert stats["next_positions"] == {1}
    assert _click_step(cases, "#runAll")["expected"] == {
        "bfsOrder": ["only"],
        "dfsOrder": ["only"],
    }


def test_adjacency_order_changes_traversal_and_matches_independent_orders():
    first = _state("A", {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []})
    second = _state("A", {"A": ["C", "B"], "B": ["D"], "C": ["D"], "D": []})
    first_cases, _ = _verify_graph(first)
    second_cases, _ = _verify_graph(second)
    first_full = _click_step(first_cases, "#runAll")["expected"]
    second_full = _click_step(second_cases, "#runAll")["expected"]
    assert first_full == {
        "bfsOrder": _independent_bfs("A", first["adjacency"]),
        "dfsOrder": _independent_dfs("A", first["adjacency"]),
    }
    assert second_full == {
        "bfsOrder": _independent_bfs("A", second["adjacency"]),
        "dfsOrder": _independent_dfs("A", second["adjacency"]),
    }
    assert first_full["bfsOrder"] == ["A", "B", "C", "D"]
    assert second_full["bfsOrder"] == ["A", "C", "B", "D"]
    assert first_full["dfsOrder"] == ["A", "B", "D", "C"]
    assert second_full["dfsOrder"] == ["A", "C", "D", "B"]


def test_key_order_and_start_position_do_not_change_orders():
    adjacency = {"r": ["k", "m"], "k": ["z"], "m": ["z"], "z": []}
    orders = [
        list(adjacency),
        list(reversed(adjacency)),
        ["k", "z", "m", "r"],
    ]
    expected = {
        "bfsOrder": _independent_bfs("r", adjacency),
        "dfsOrder": _independent_dfs("r", adjacency),
    }
    for order in orders:
        state = _state("r", adjacency, order=order)
        assert list(state["adjacency"]) == order
        cases, _ = _verify_graph(state)
        assert _click_step(cases, "#runAll")["expected"] == expected


def test_node_renaming_preserves_structure_and_ignores_lexical_order():
    original = _state(
        "A",
        {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []},
    )
    mapping = {"A": "z", "B": "y", "C": "x", "D": "0"}
    adjacency = {
        mapping[key]: [mapping[node] for node in neighbors]
        for key, neighbors in original["adjacency"].items()
    }
    renamed = _state(mapping["A"], adjacency)
    original_bfs, original_dfs = _independent_orders(original["start"], original["adjacency"])
    renamed_cases, _ = _verify_graph(renamed)
    renamed_full = _click_step(renamed_cases, "#runAll")["expected"]
    assert renamed_full["bfsOrder"] == [mapping[node] for node in original_bfs]
    assert renamed_full["dfsOrder"] == [mapping[node] for node in original_dfs]
    assert renamed_full["bfsOrder"] == ["z", "y", "x", "0"]
    assert renamed_full["dfsOrder"] == ["z", "y", "0", "x"]


def test_uncommitted_constraints_are_not_assumed():
    state = _raw_state("A", {"A": ["A", "B", "B"], "B": ["A"], "island": []})
    cases, stats = _verify_graph(state)
    assert stats["next_positions"] == {1, 2}
    assert _click_step(cases, "#runAll")["expected"] == {
        "bfsOrder": ["A", "B"],
        "dfsOrder": ["A", "B"],
    }


def test_max_32_nodes_boundary_is_accepted():
    state = _chain_state(MAX_NODES)
    assert len(state["adjacency"]) == MAX_NODES
    cases, stats = _verify_graph(state)
    assert stats["next_positions"] == set(range(1, MAX_NODES + 1))
    full = _click_step(cases, "#runAll")["expected"]
    assert len(full["bfsOrder"]) == MAX_NODES
    assert len(full["dfsOrder"]) == MAX_NODES


def test_max_degree_32_is_accepted():
    keys = [f"n{index}" for index in range(MAX_NODES)]
    hub = keys[0]
    adjacency = {hub: list(keys), **{key: [] for key in keys[1:]}}
    state = _state(hub, adjacency)
    cases, stats = _verify_graph(state)
    assert stats["next_positions"] == set(range(1, MAX_NODES + 1))
    assert _click_step(cases, "#runAll")["expected"]["bfsOrder"] == keys


def test_case_generation_ignores_claimed_orders_and_preserves_input():
    base = _state(
        "A",
        {"A": ["B", "C", "D"], "B": ["D"], "C": ["D"], "D": ["C"]},
    )
    claimed = copy.deepcopy(base)
    claimed["bfsOrder"] = ["D", "B"]
    claimed["dfsOrder"] = ["C", "A"]
    snapshot = copy.deepcopy(claimed)
    cases = traversal_cases(claimed, GRAPH_SCHEMA)
    assert claimed == snapshot, "用例生成不应修改带缓存字段的输入"
    _validate_graph_cases(claimed, cases)
    assert claimed == snapshot, "交叉校验不应修改带缓存字段的输入"
    assert cases == traversal_cases(base, GRAPH_SCHEMA)
    full = _click_step(cases, "#runAll")["expected"]
    assert full == {
        "bfsOrder": _independent_bfs("A", base["adjacency"]),
        "dfsOrder": _independent_dfs("A", base["adjacency"]),
    }
    assert full["bfsOrder"] != claimed["bfsOrder"]
    assert full["dfsOrder"] != claimed["dfsOrder"]


def _random_label(rng, used, index):
    alphabet = "zAmQ0xB7kR2yCp8M"
    while True:
        label = f"{rng.choice(alphabet)}{rng.randrange(100000)}_{index}"
        if label not in used and 1 <= len(label) <= MAX_IDENTIFIER:
            used.add(label)
            return label


def _random_graph(rng, size):
    labels = []
    used = set()
    for index in range(size):
        labels.append(_random_label(rng, used, index))
    key_order = list(labels)
    rng.shuffle(key_order)
    adjacency = {}
    for key in key_order:
        degree = rng.randint(0, min(size, MAX_NODES))
        adjacency[key] = [rng.choice(labels) for _ in range(degree)]
    return _state(rng.choice(labels), adjacency, order=key_order)


def _graph_signature(state):
    return (
        state["start"],
        tuple((key, tuple(state["adjacency"][key])) for key in state["adjacency"]),
    )


def _generated_graphs(count=80):
    rng = random.Random(RANDOM_SEED)
    states = []
    signatures = set()
    attempts = 0
    while len(states) < count and attempts < 5000:
        attempts += 1
        size = rng.randint(1, MAX_NODES)
        state = _random_graph(rng, size)
        signature = _graph_signature(state)
        if signature in signatures:
            continue
        signatures.add(signature)
        states.append(state)
    assert len(states) >= count, "固定种子未生成至少 80 张不同的合法图"
    assert len({_graph_signature(state) for state in states}) == len(states)
    return states


def test_fixed_seed_generates_at_least_80_distinct_legal_graphs():
    states = _generated_graphs(80)
    assert len(states) >= 80
    for state in states:
        assert 1 <= len(state["adjacency"]) <= MAX_NODES
        _verify_graph(state)


INVALID_GRAPHS = {
    "empty_adjacency": _raw_state("A", {}),
    "too_many_nodes": _raw_state(
        "n0",
        {f"n{index}": [] for index in range(MAX_NODES + 1)},
    ),
    "too_many_neighbors": _raw_state(
        "A",
        {"A": ["A"] * (MAX_NODES + 1)},
    ),
    "missing_start_key": _raw_state("ghost", {"A": ["B"], "B": []}),
    "start_not_string": _raw_state(1, {"A": []}),
    "empty_identifier": _raw_state("", {"": []}),
    "identifier_too_long": _raw_state(
        "A",
        {"A": ["B" * (MAX_IDENTIFIER + 1)], "B" * (MAX_IDENTIFIER + 1): []},
    ),
    "non_string_key": _raw_state("A", {1: []}),
    "reference_missing": _raw_state("A", {"A": ["ghost"]}),
    "reference_null": _raw_state("A", {"A": [None]}),
    "reference_number": _raw_state("A", {"A": [1]}),
    "children_not_list": _raw_state("A", {"A": "B", "B": []}),
    "adjacency_not_dict": _raw_state("A", [["A", "B"]]),
    "wrong_kind": {
        "traversalKind": "tree-v1",
        "start": "A",
        "adjacency": {"A": []},
    },
    "missing_kind": {"start": "A", "adjacency": {"A": []}},
}


@pytest.mark.parametrize(
    "state",
    list(INVALID_GRAPHS.values()),
    ids=list(INVALID_GRAPHS),
)
def test_invalid_graph_inputs_are_rejected_without_mutation(state):
    snapshot = copy.deepcopy(state)
    with pytest.raises(ValueError):
        traversal_cases(state, GRAPH_SCHEMA)
    assert state == snapshot, "拒绝无效图时不应修改输入"


def test_graph_schema_rejects_mismatched_snapshot():
    for state in (None, {}, {"traversalKind": "tree-v1"}):
        with pytest.raises(ValueError, match="graph-v1"):
            traversal_cases(state, GRAPH_SCHEMA)


def _negative_state():
    return _state(
        "A",
        {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []},
    )


@pytest.mark.parametrize("field", GRAPH_FRAMES)
def test_tampered_next_frame_is_detected(field):
    state = _negative_state()
    cases = traversal_cases(state, GRAPH_SCHEMA)
    tampered = copy.deepcopy(cases)
    step = next(
        item for item in _click_steps(tampered)
        if item.get("selector") == "#next" and len(item["expected"][field]) == 2
    )
    values = step["expected"][field]
    step["expected"][field] = [values[-1], *values[:-1]]
    with pytest.raises(AssertionError):
        _validate_graph_cases(state, tampered)
    _validate_graph_cases(state, cases)


def test_omitted_next_step_is_detected():
    state = _negative_state()
    cases = traversal_cases(state, GRAPH_SCHEMA)
    tampered = copy.deepcopy(cases)
    case = next(
        item for item in tampered
        if any(step.get("selector") == "#next" for step in item["steps"])
    )
    positions = [
        index for index, step in enumerate(case["steps"])
        if step.get("selector") == "#next"
    ]
    assert len(positions) >= 3
    del case["steps"][positions[1]]
    with pytest.raises(AssertionError):
        _validate_graph_cases(state, tampered)
    _validate_graph_cases(state, cases)


def test_wrong_reset_is_detected():
    state = _negative_state()
    cases = traversal_cases(state, GRAPH_SCHEMA)
    tampered = copy.deepcopy(cases)
    reset_step = _click_step(tampered, "#reset")
    reset_step["expected"] = {"bfsOrder": ["A"], "dfsOrder": ["A"]}
    with pytest.raises(AssertionError):
        _validate_graph_cases(state, tampered)
    _validate_graph_cases(state, cases)


def test_tampered_terminal_case_expected_is_detected():
    state = _negative_state()
    cases = traversal_cases(state, GRAPH_SCHEMA)
    tampered = copy.deepcopy(cases)
    tampered[0]["expected"] = {"bfsOrder": [], "dfsOrder": []}
    with pytest.raises(AssertionError):
        _validate_graph_cases(state, tampered)
    _validate_graph_cases(state, cases)


def test_incomplete_step_coverage_is_detected():
    state = _negative_state()
    cases = traversal_cases(state, GRAPH_SCHEMA)
    only_next = [
        copy.deepcopy(case) for case in cases
        if any(step.get("selector") == "#next" for step in case["steps"])
    ]
    with pytest.raises(AssertionError):
        _validate_graph_cases(state, only_next)
    only_run_all_and_reset = [
        copy.deepcopy(case) for case in cases
        if not any(step.get("selector") == "#next" for step in case["steps"])
    ]
    with pytest.raises(AssertionError):
        _validate_graph_cases(state, only_run_all_and_reset)

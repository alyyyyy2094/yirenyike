"""生成式 UI 未见动作组合泛化测试：固定种子生成合法序列并验证语义不变量。

零模型、零网络、零数据库、零文件写入；只读既有扩展主题夹具作为起点，
在内存中派生容量边界/多图/插入排序等合法规格并生成未见动作组合。
覆盖环形队列、共享栈、双栈队列、排序、哈希表、BFS 与 DFS，
并区分规格自身不支持的动作与引擎真实缺陷。
"""
from __future__ import annotations

import copy
import math
import random

import pytest

from app.services import visual_teaching_spec as teaching
from app.services import visual_w14_contracts as contracts
from tools.visual_w14_extension import _load_topics

SEED = 20261223
MIN_GENERATED = 100
BASE_SUBJECT_IDS = (
    "circular_queue",
    "shared_stack",
    "two_stack_queue",
    "sorting_stability",
    "hash_table_tombstone",
    "graph_bfs",
    "graph_dfs",
)
TOPIC_GROUPS = {
    "circular_queue": "circular_queue",
    "shared_stack": "shared_stack",
    "two_stack_queue": "two_stack_queue",
    "sorting_stability": "sorting",
    "hash_table_tombstone": "hash_table",
    "graph_bfs": "graph_bfs",
    "graph_dfs": "graph_dfs",
}
SPEC_UNSUPPORTED_TOKENS = (
    "未知语义动作",
    "不支持的语义动作",
    "动作参数",
    "缺少必需参数",
    "动作类型与语义不一致",
    "环模式仅支持",
    "语义族",
    "键类型非法",
    "值类型非法",
    "元素类型非法",
    "排序标签非法",
)

_EXTENSION = _load_topics()[1]
BASE_SPECS = {
    topic_id: copy.deepcopy(_EXTENSION[topic_id]["spec"])
    for topic_id in BASE_SUBJECT_IDS
}


def _same(left, right):
    if type(left) is not type(right):
        return (type(left) in (int, float) and type(right) in (int, float)
                and left == right)
    if isinstance(left, list):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same(left[k], right[k]) for k in left)
    return left == right


def _canon(value):
    if isinstance(value, dict):
        return tuple((str(key), _canon(value[key]))
                     for key in sorted(value, key=lambda item: str(item)))
    if isinstance(value, list):
        return tuple(_canon(item) for item in value)
    if value is None:
        return ("none", None)
    if type(value) is bool:
        return ("bool", value)
    if type(value) is int:
        return ("int", value)
    if type(value) is float:
        return ("float", value)
    return (type(value).__name__, value)


def _act(name, **args):
    return {"action": name, "args": args}


def _action_signature(actions):
    return tuple((item["action"], _canon(item.get("args", {})))
                 for item in actions)


def _violation_codes_by_step(trace):
    result = {}
    for item in trace.get("violations", []):
        if type(item) is dict and type(item.get("step")) is int:
            result.setdefault(item["step"], set()).add(item["code"])
    return result


def _outcome_signature(trace):
    codes = _violation_codes_by_step(trace)
    steps = tuple(
        (step["action"], step["accepted"], _canon(step["state"]),
         tuple(sorted(codes.get(step["index"], set()))))
        for step in trace["steps"]
    )
    return (steps, _canon(trace["terminal_state"]))


# ---------------------------------------------------------------------------
# 规格派生：只改内存副本
# ---------------------------------------------------------------------------

def _subject(subject_id, coverage_group, spec, origin):
    return {
        "id": subject_id,
        "coverage_group": coverage_group,
        "spec": spec,
        "origin": origin,
    }


def _ring_variant(base_spec, capacity, items, subject_id):
    spec = copy.deepcopy(base_spec)
    spec["topic"] = subject_id
    spec["semantics"]["capacity"] = capacity
    spec["initial_state"] = {
        "items": list(items),
        "size": len(items),
        "last_result": None,
        "initial_items": list(items),
        "slots": list(items) + [None] * (capacity - len(items)),
        "head": 0,
        "tail": len(items) % capacity,
        "count": len(items),
        "wrap_count": 0,
    }
    return spec


def _shared_variant(base_spec, capacity, stack_a, stack_b, subject_id):
    spec = copy.deepcopy(base_spec)
    spec["topic"] = subject_id
    spec["semantics"]["capacity"] = capacity
    slots = (list(stack_a) + [None] * (capacity - len(stack_a) - len(stack_b))
             + list(reversed(stack_b)))
    spec["initial_state"] = {
        "stack_a": list(stack_a),
        "stack_b": list(stack_b),
        "slots": slots,
        "size_a": len(stack_a),
        "size_b": len(stack_b),
        "count": len(stack_a) + len(stack_b),
        "top_a": len(stack_a) - 1,
        "top_b": capacity - len(stack_b),
        "last_result": None,
        "initial_slots": list(slots),
        "initial_stack_a": list(stack_a),
        "initial_stack_b": list(stack_b),
    }
    return spec


def _queue_variant(base_spec, capacity, in_stack, out_stack, transfer_count, subject_id):
    spec = copy.deepcopy(base_spec)
    spec["topic"] = subject_id
    spec["semantics"]["capacity"] = capacity
    items = list(reversed(out_stack)) + list(in_stack)
    size = len(in_stack) + len(out_stack)
    spec["initial_state"] = {
        "in_stack": list(in_stack),
        "out_stack": list(out_stack),
        "items": items,
        "size": size,
        "in_size": len(in_stack),
        "out_size": len(out_stack),
        "count": size,
        "transfer_count": transfer_count,
        "last_result": None,
        "initial_in_stack": list(in_stack),
        "initial_out_stack": list(out_stack),
    }
    return spec


def _sorting_variant(base_spec, keys, labels, algorithm, subject_id):
    spec = copy.deepcopy(base_spec)
    spec["topic"] = subject_id
    spec["semantics"]["algorithm"] = algorithm
    n = len(keys)
    if algorithm == "insertion":
        done = n <= 1
        pass_index = 1 if n > 1 else n
        cursor = pass_index
        min_index = -1
    else:
        done = n <= 1
        pass_index = 0
        cursor = 1 if n > 1 else 0
        min_index = 0
    spec["initial_state"] = {
        "keys": list(keys),
        "labels": list(labels),
        "size": n,
        "algorithm": algorithm,
        "done": done,
        "is_sorted": all(keys[index] >= keys[index - 1]
                         for index in range(1, len(keys))),
        "compare_count": 0,
        "swap_count": 0,
        "last_action": "init",
        "pass_index": pass_index,
        "cursor": cursor,
        "min_index": min_index,
        "initial_keys": list(keys),
        "initial_labels": list(labels),
    }
    return spec


def _hash_variant(base_spec, capacity, subject_id):
    spec = copy.deepcopy(base_spec)
    spec["topic"] = subject_id
    spec["semantics"]["capacity"] = capacity
    empty_states = ["empty"] * capacity
    no_keys = [None] * capacity
    no_values = [None] * capacity
    spec["initial_state"] = {
        "capacity": capacity,
        "states": list(empty_states),
        "keys": list(no_keys),
        "values": list(no_values),
        "size": 0,
        "tombstone_count": 0,
        "last_result": None,
        "last_action": "init",
        "probes": [],
        "probe_count": 0,
        "initial_states": list(empty_states),
        "initial_keys": list(no_keys),
        "initial_values": list(no_values),
    }
    return spec


def _graph_variant(base_spec, traversal, directed, start, adjacency, subject_id,
                   coverage_group):
    spec = copy.deepcopy(base_spec)
    spec["topic"] = subject_id
    spec["semantics"]["traversal"] = traversal
    spec["semantics"]["directed"] = directed
    spec["semantics"]["start"] = start
    spec["initial_state"] = {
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
    return _subject(subject_id, coverage_group, spec, "derived")


DIRECTED_ADJACENCY = {
    "A": ["B", "C"],
    "B": ["C", "D"],
    "C": ["E"],
    "D": ["E"],
    "E": [],
}
MULTI_COMPONENT_ADJACENCY = {
    "A": ["B"],
    "B": ["A"],
    "C": ["D"],
    "D": ["C"],
}
SINGLE_VERTEX_ADJACENCY = {"A": []}


def _build_subjects():
    subjects = [
        _subject(topic_id, TOPIC_GROUPS[topic_id], copy.deepcopy(BASE_SPECS[topic_id]), "base")
        for topic_id in BASE_SUBJECT_IDS
    ]
    subjects.append(_subject(
        "circular_queue_cap1_empty", "circular_queue",
        _ring_variant(BASE_SPECS["circular_queue"], 1, [], "circular_queue_cap1_empty"),
        "derived",
    ))
    subjects.append(_subject(
        "circular_queue_cap2_full", "circular_queue",
        _ring_variant(BASE_SPECS["circular_queue"], 2, [1, 2], "circular_queue_cap2_full"),
        "derived",
    ))
    subjects.append(_subject(
        "shared_stack_cap2_full", "shared_stack",
        _shared_variant(BASE_SPECS["shared_stack"], 2, ["A"], ["B"], "shared_stack_cap2_full"),
        "derived",
    ))
    subjects.append(_subject(
        "shared_stack_cap1_empty", "shared_stack",
        _shared_variant(BASE_SPECS["shared_stack"], 1, [], [], "shared_stack_cap1_empty"),
        "derived",
    ))
    subjects.append(_subject(
        "two_stack_queue_cap1_empty", "two_stack_queue",
        _queue_variant(BASE_SPECS["two_stack_queue"], 1, [], [], 0,
                       "two_stack_queue_cap1_empty"),
        "derived",
    ))
    subjects.append(_subject(
        "two_stack_queue_out_seeded", "two_stack_queue",
        _queue_variant(BASE_SPECS["two_stack_queue"], 4, ["C"], ["B", "A"], 2,
                       "two_stack_queue_out_seeded"),
        "derived",
    ))
    subjects.append(_subject(
        "sorting_insertion_duplicates", "sorting",
        _sorting_variant(BASE_SPECS["sorting_stability"], [3, 1, 2, 3, 1],
                         ["a", "b", "c", "d", "e"], "insertion",
                         "sorting_insertion_duplicates"),
        "derived",
    ))
    subjects.append(_subject(
        "sorting_selection_single", "sorting",
        _sorting_variant(BASE_SPECS["sorting_stability"], [4], ["s"], "selection",
                         "sorting_selection_single"),
        "derived",
    ))
    subjects.append(_subject(
        "hash_table_cap2", "hash_table",
        _hash_variant(BASE_SPECS["hash_table_tombstone"], 2, "hash_table_cap2"),
        "derived",
    ))
    subjects.append(_subject(
        "hash_table_cap1", "hash_table",
        _hash_variant(BASE_SPECS["hash_table_tombstone"], 1, "hash_table_cap1"),
        "derived",
    ))
    subjects.append(_graph_variant(
        BASE_SPECS["graph_bfs"], "bfs", True, "A", DIRECTED_ADJACENCY,
        "graph_directed_bfs", "graph_bfs",
    ))
    subjects.append(_graph_variant(
        BASE_SPECS["graph_dfs"], "dfs", True, "A", DIRECTED_ADJACENCY,
        "graph_directed_dfs", "graph_dfs",
    ))
    subjects.append(_graph_variant(
        BASE_SPECS["graph_bfs"], "bfs", False, "A", MULTI_COMPONENT_ADJACENCY,
        "graph_multi_component_bfs", "graph_bfs",
    ))
    subjects.append(_graph_variant(
        BASE_SPECS["graph_dfs"], "dfs", False, "A", MULTI_COMPONENT_ADJACENCY,
        "graph_multi_component_dfs", "graph_dfs",
    ))
    subjects.append(_graph_variant(
        BASE_SPECS["graph_bfs"], "bfs", False, "A", SINGLE_VERTEX_ADJACENCY,
        "graph_single_vertex_bfs", "graph_bfs",
    ))
    return subjects


# ---------------------------------------------------------------------------
# 动作参数与随机/定向序列生成
# ---------------------------------------------------------------------------

_STRING_POOL = ("a", "b", "c", "d", "e", "f", "g", "h")


def _make_action(spec, name, rng):
    action = next(item for item in spec["actions"] if item["name"] == name)
    args = {}
    family = spec["semantics"]["family"]
    for param in action["params"]:
        param_name = param["name"]
        kind = param["kind"]
        if kind == "string":
            if param_name == "value":
                args[param_name] = rng.choice(_STRING_POOL)
            else:
                args[param_name] = rng.choice(_STRING_POOL)
        elif kind == "number":
            if param_name == "key":
                capacity = spec["semantics"].get("capacity", 5)
                args[param_name] = rng.randrange(0, capacity * 2 + 2)
            elif family == teaching.FAMILY_LINEAR:
                args[param_name] = rng.randrange(0, 20)
            else:
                args[param_name] = rng.randrange(0, 20)
        elif kind == "boolean":
            args[param_name] = rng.choice([True, False])
        elif kind == "enum":
            args[param_name] = rng.choice(param["values"])
        if param.get("required", False) and param_name not in args:
            raise ValueError(f"随机参数生成失败: {param_name}")
    return {"action": name, "args": args}


def _random_mixed(spec, rng, length):
    actions = []
    names = [item["name"] for item in spec["actions"]]
    non_reset = [name for name in names if name != "reset"]
    for _ in range(length):
        if "reset" in names and rng.random() < 0.15:
            name = "reset"
        else:
            name = rng.choice(non_reset)
        actions.append(_make_action(spec, name, rng))
    return actions


def _ring_sequences(spec, rng):
    capacity = spec["semantics"]["capacity"]

    def push():
        return _act("push_rear", value=rng.randrange(0, 20))

    def pop():
        return _act("pop_front")

    def peek():
        return _act("peek_front")

    def reset():
        return _act("reset")

    half = max(1, capacity // 2)
    sequences = [
        ("consecutive", [push() for _ in range(capacity + 2)] + [peek(), pop(), peek()]),
        ("consecutive", [push() for _ in range(3)] + [peek()] + [pop(), pop()]),
        ("alternating", [push() if index % 2 == 0 else pop() for index in range(8)]),
        ("alternating", [pop() if index % 2 == 0 else push() for index in range(10)]),
        ("boundary", [reset()] + [push() for _ in range(capacity + 2)]
         + [peek(), pop(), push(), peek()]
         + [pop() for _ in range(capacity + 2)]
         + [peek(), push(), pop()]),
        ("rejection_recovery", [reset()] + [pop() for _ in range(capacity + 1)]
         + [peek(), push(), peek(), pop()]),
        ("multi_reset", [push(), push(), reset(), push(), peek(), reset(), reset(),
                         push(), pop(), reset(), peek()]),
        ("boundary", [reset()] + [push() for _ in range(capacity)]
         + [pop() for _ in range(half)]
         + [push() for _ in range(half + 1)]
         + [pop(), pop(), peek()]),
        ("post_completion", [push() for _ in range(capacity + 3)]
         + [pop(), reset(), push(), push()]),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 14))),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 14))),
    ]
    return sequences


def _shared_sequences(spec, rng):
    capacity = spec["semantics"]["capacity"]
    initial = spec["initial_state"]
    a0 = len(initial.get("stack_a", initial.get("initial_stack_a", [])))
    b0 = len(initial.get("stack_b", initial.get("initial_stack_b", [])))

    def push(side):
        return _act(f"push_{side}", value=rng.choice(_STRING_POOL))

    def pop(side):
        return _act(f"pop_{side}")

    def peek(side):
        return _act(f"peek_{side}")

    def reset():
        return _act("reset")

    fill = [push("a") if index % 2 == 0 else push("b")
            for index in range(max(0, capacity - a0 - b0))]
    return [
        ("consecutive", [reset()] + [push("a") for _ in range(capacity + 2)]
         + [peek("a"), pop("a")]),
        ("consecutive", [reset()] + [push("b") for _ in range(capacity + 2)]
         + [peek("b"), pop("b")]),
        ("alternating", [reset()]
         + [push("a") if index % 2 == 0 else push("b")
            for index in range(capacity + 2)]
         + [pop("a") if index % 2 == 0 else pop("b")
            for index in range(capacity + 2)]),
        ("boundary", [reset()] + fill
         + [push("a"), push("b"), pop("b"), push("a"), peek("a"), peek("b")]),
        ("rejection_recovery", [reset()]
         + [pop("a") for _ in range(a0 + 1)]
         + [pop("b") for _ in range(b0 + 1)]
         + [peek("a"), peek("b"), push("a"), peek("a"), pop("a")]),
        ("multi_reset", [push("a"), push("b"), reset(), push("b"), pop("b"),
                         push("a"), reset(), reset(), peek("a"), push("b")]),
        ("post_completion", [reset()] + fill
         + [push("a"), push("b"), pop("a"), pop("b"), reset(), push("a"), peek("a")]),
        ("alternating", [reset()]
         + [pop("a") if index % 2 == 0 else push("b") for index in range(8)]
         + [peek("b"), pop("b")]),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 12))),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 12))),
    ]


def _queue_sequences(spec, rng):
    capacity = spec["semantics"]["capacity"]
    initial = spec["initial_state"]
    in0 = len(initial.get("in_stack", initial.get("initial_in_stack", [])))
    out0 = len(initial.get("out_stack", initial.get("initial_out_stack", [])))
    size0 = in0 + out0

    def enqueue():
        return _act("enqueue", value=rng.choice(_STRING_POOL))

    def dequeue():
        return _act("dequeue")

    def peek_front():
        return _act("peek_front")

    def reset():
        return _act("reset")

    fill_count = max(0, capacity - size0)
    return [
        ("consecutive", [reset()] + [enqueue() for _ in range(capacity + 2)]
         + [peek_front(), dequeue()]),
        ("consecutive", [reset()] + [dequeue() for _ in range(size0 + 2)]
         + [enqueue(), peek_front(), dequeue()]),
        ("alternating", [enqueue() if index % 2 == 0 else dequeue()
                         for index in range(8)]),
        ("alternating", [peek_front() if index % 2 == 0 else enqueue()
                         for index in range(8)]),
        ("boundary", [reset()] + [enqueue() for _ in range(fill_count + 2)]
         + [peek_front(), enqueue(), dequeue(), dequeue(), peek_front(), enqueue()]),
        ("rejection_recovery", [reset()] + [dequeue() for _ in range(size0 + 1)]
         + [peek_front(), enqueue(), peek_front(), dequeue(), peek_front(), enqueue()]),
        ("multi_reset", [enqueue(), enqueue(), peek_front(), reset(), enqueue(),
                         dequeue(), reset(), reset(), enqueue(), peek_front()]),
        ("post_completion", [reset()] + [enqueue() for _ in range(fill_count + 3)]
         + [peek_front(), dequeue(), enqueue(), reset(), enqueue(), peek_front()]),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 12))),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 12))),
    ]


def _sorting_sequences(spec, rng):
    initial = spec["initial_state"]
    n = len(initial.get("keys", initial.get("initial_keys", [])))
    upper = max(1, n * (n - 1) // 2)

    def advance():
        return _act("advance")

    def reset():
        return _act("reset")

    return [
        ("consecutive", [advance() for _ in range(upper)]),
        ("consecutive", [advance() for _ in range(upper + 2)]),
        ("alternating", [advance() if index % 2 == 0 else reset()
                         for index in range(6)]),
        ("boundary", [advance() for _ in range(upper + 1)] + [reset(), advance()]),
        ("rejection_recovery", [advance() for _ in range(upper + 2)]
         + [reset(), advance()]),
        ("multi_reset", [advance(), advance(), reset(), advance(), reset(), reset(),
                         advance(), reset()]),
        ("post_completion", [advance() for _ in range(upper + 2)]
         + [reset()] + [advance() for _ in range(upper + 2)]
         + [reset(), advance()]),
        ("boundary", [reset(), advance()] + [advance() for _ in range(upper)]
         + [reset(), reset(), advance()]),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(4, 12))),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(4, 12))),
    ]


def _hash_sequences(spec, rng):
    capacity = spec["semantics"]["capacity"]

    def insert(key, value):
        return _act("insert", key=key, value=value)

    def find(key):
        return _act("find", key=key)

    def delete(key):
        return _act("delete", key=key)

    def reset():
        return _act("reset")

    fills = [insert(index, f"v{index}") for index in range(capacity)]
    first, second, third = 1, 1 + capacity, 1 + 2 * capacity
    return [
        ("consecutive", [reset()] + fills
         + [insert(capacity, "over"), find(0), delete(0)]),
        ("consecutive", [reset(), find(2 * capacity + 1), insert(2 * capacity + 1, "z"),
                         find(2 * capacity + 1), delete(2 * capacity + 1),
                         find(2 * capacity + 1)]),
        ("alternating", [reset(), insert(0, "a"), find(0), insert(capacity, "b"),
                         find(capacity), delete(0), find(capacity),
                         insert(0, "c"), insert(capacity, "d")]),
        ("boundary", [reset()] + fills
         + [insert(capacity, "over"), delete(0), insert(capacity, "reuse"),
            find(capacity), delete(capacity), insert(capacity, "again"),
            find(capacity)]),
        ("rejection_recovery", [reset(), find(99), insert(99, "x"), find(99),
                                delete(99), find(99), insert(99, "y"), find(99)]),
        ("boundary", [reset(), insert(first, "a"), insert(second, "b"),
                      delete(first), find(second), insert(third, "c"), find(third)]),
        ("multi_reset", [insert(0, "a"), insert(capacity, "b"), delete(0), reset(),
                         insert(1, "c"), find(1), reset(), reset(),
                         insert(2, "d"), delete(2), insert(2, "e")]),
        ("post_completion", [reset()] + fills
         + [insert(capacity, "over"), delete(1), insert(capacity + 1, "fit"),
            find(capacity + 1), reset(), insert(0, "new"), find(0)]),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 14))),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(5, 14))),
    ]


def _graph_sequences(spec, rng):
    initial = spec["initial_state"]
    vertices = len(initial.get("adjacency", initial.get("initial_adjacency", {})))

    def advance():
        return _act("advance")

    def reset():
        return _act("reset")

    return [
        ("consecutive", [advance() for _ in range(max(1, vertices))]),
        ("consecutive", [advance() for _ in range(vertices + 2)]),
        ("alternating", [advance() if index % 2 == 0 else reset()
                         for index in range(6)]),
        ("boundary", [advance() for _ in range(vertices + 2)] + [reset(), advance()]),
        ("rejection_recovery", [advance() for _ in range(vertices + 2)]
         + [reset(), advance(), advance()]),
        ("multi_reset", [advance(), advance(), reset(), advance(), reset(), reset(),
                         advance(), advance()]),
        ("post_completion", [advance() for _ in range(vertices + 2)]
         + [reset()] + [advance() for _ in range(vertices + 2)]
         + [reset(), advance()]),
        ("boundary", [reset(), advance()] + [advance() for _ in range(vertices)]
         + [advance(), reset(), reset()]),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(4, 10))),
        ("random_mixed", _random_mixed(spec, rng, rng.randint(4, 10))),
    ]


def _subject_sequences(spec, rng):
    family = spec["semantics"]["family"]
    if family == teaching.FAMILY_LINEAR:
        return _ring_sequences(spec, rng)
    if family == teaching.FAMILY_MULTI_STACK:
        return _shared_sequences(spec, rng) if spec["semantics"]["mode"] == "shared" else _queue_sequences(spec, rng)
    if family == teaching.FAMILY_SORTING:
        return _sorting_sequences(spec, rng)
    if family == teaching.FAMILY_HASH_TABLE:
        return _hash_sequences(spec, rng)
    if family == teaching.FAMILY_GRAPH:
        return _graph_sequences(spec, rng)
    raise ValueError(f"未覆盖语义族: {family}")


def _case(subject, pattern, actions, index):
    return {
        "id": f"{subject['id']}-{index:02d}",
        "subject_id": subject["id"],
        "coverage_group": subject["coverage_group"],
        "origin": subject["origin"],
        "pattern": pattern,
        "spec": copy.deepcopy(subject["spec"]),
        "actions": copy.deepcopy(actions),
    }


def _build_cases():
    cases = []
    for subject_index, subject in enumerate(_build_subjects()):
        rng = random.Random(SEED * 1000 + subject_index)
        seen = set()
        local_index = 0
        for pattern, actions in _subject_sequences(subject["spec"], rng):
            signature = _action_signature(actions)
            if signature in seen or not actions or len(actions) > teaching.MAX_STEPS:
                continue
            seen.add(signature)
            cases.append(_case(subject, pattern, actions, local_index))
            local_index += 1
        attempts = 0
        while len(seen) < 8 and attempts < 200:
            attempts += 1
            actions = _random_mixed(subject["spec"], rng, rng.randint(4, 14))
            signature = _action_signature(actions)
            if signature in seen:
                continue
            seen.add(signature)
            cases.append(_case(subject, "random_mixed", actions, local_index))
            local_index += 1
    return cases


CASES = _build_cases()
CASES_BY_ID = {case["id"]: case for case in CASES}
_TRACE_CACHE = {}


def _case_trace(case):
    key = case["id"]
    if key not in _TRACE_CACHE:
        trace = teaching.evaluate_teaching_spec(case["spec"], case["actions"])
        checks = teaching.independent_property_checks(case["spec"], trace)
        _TRACE_CACHE[key] = (trace, checks)
    return _TRACE_CACHE[key]


# ---------------------------------------------------------------------------
# 规格不支持 vs 引擎缺陷 的分类与最小反例
# ---------------------------------------------------------------------------

def _schema_precheck(spec, actions):
    if type(actions) is not list:
        return "semantic_actions_invalid"
    if len(actions) > teaching.MAX_STEPS:
        return "too_many_steps"
    action_map = {item["name"]: item for item in spec["actions"]}
    for position, raw in enumerate(actions, 1):
        if (type(raw) is not dict or "action" not in raw
                or set(raw) - {"action", "args"}):
            return f"action_item_invalid:{position}"
        name = raw["action"]
        if type(name) is not str or name not in action_map:
            return f"undeclared_action:{position}"
        args = raw.get("args", {})
        if type(args) is not dict:
            return f"args_invalid:{position}"
        action = action_map[name]
        declared = {param["name"]: param for param in action["params"]}
        if set(args) - set(declared):
            return f"undeclared_param:{position}"
        for param_name, param in declared.items():
            if param_name not in args:
                if param.get("required", False):
                    return f"missing_param:{position}:{param_name}"
                continue
            value = args[param_name]
            kind = param["kind"]
            if kind == "string":
                ok = type(value) is str and 1 <= len(value) <= 128
            elif kind == "number":
                ok = type(value) is int or (type(value) is float and math.isfinite(value))
            elif kind == "boolean":
                ok = type(value) is bool
            elif kind == "enum":
                values = param.get("values")
                ok = type(value) is str and type(values) is list and value in values
            else:
                ok = False
            if not ok:
                return f"param_type_invalid:{position}:{param_name}"
    return None


def _classify_sequence(spec, actions):
    reason = _schema_precheck(spec, actions)
    if reason is not None:
        return {
            "kind": "spec_unsupported",
            "reason": reason,
            "actions": copy.deepcopy(actions),
        }
    try:
        trace = teaching.evaluate_teaching_spec(spec, actions)
    except ValueError as exc:
        message = str(exc)
        kind = ("spec_unsupported"
                if any(token in message for token in SPEC_UNSUPPORTED_TOKENS)
                else "engine_defect")
        return {"kind": kind, "reason": message, "actions": copy.deepcopy(actions)}
    except Exception as exc:  # noqa: BLE001
        return {
            "kind": "engine_defect",
            "reason": f"{type(exc).__name__}: {exc}",
            "actions": copy.deepcopy(actions),
        }
    try:
        checks = teaching.independent_property_checks(spec, trace)
    except Exception as exc:  # noqa: BLE001
        return {
            "kind": "engine_defect",
            "reason": f"property_checks:{type(exc).__name__}: {exc}",
            "actions": copy.deepcopy(actions),
            "trace": trace,
        }
    failures = [row for row in checks if not row["holds"]]
    if failures:
        return {
            "kind": "engine_defect",
            "failures": failures,
            "actions": copy.deepcopy(actions),
            "trace": trace,
        }
    return {"kind": "ok", "trace": trace, "checks": checks, "actions": copy.deepcopy(actions)}


def _classify_trace(spec, trace):
    try:
        checks = teaching.independent_property_checks(spec, trace)
    except ValueError as exc:
        return {"kind": "spec_unsupported", "reason": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"kind": "engine_defect", "reason": f"{type(exc).__name__}: {exc}"}
    failures = [row for row in checks if not row["holds"]]
    if failures:
        return {"kind": "engine_defect", "failures": failures}
    return {"kind": "ok", "checks": checks}


def _minimize_defect(spec, actions):
    current = copy.deepcopy(actions)
    changed = True
    while changed and current:
        changed = False
        for index in range(len(current)):
            candidate = current[:index] + current[index + 1:]
            if _classify_sequence(spec, candidate)["kind"] == "engine_defect":
                current = candidate
                changed = True
                break
    for index, item in enumerate(current):
        for name, value in list(item.get("args", {}).items()):
            if type(value) is int and value != 0:
                replacements = [0]
            elif type(value) is float:
                replacements = [0]
            elif type(value) is str and value != "a":
                replacements = ["a"]
            else:
                replacements = []
            for replacement in replacements:
                candidate = copy.deepcopy(current)
                candidate[index]["args"][name] = replacement
                if _classify_sequence(spec, candidate)["kind"] == "engine_defect":
                    current = candidate
                    break
    return current


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------

def test_pool_size_discrimination_and_required_coverage():
    assert len(CASES) >= MIN_GENERATED
    assert len(CASES_BY_ID) == len(CASES)
    base_groups = {case["coverage_group"] for case in CASES if case["origin"] == "base"}
    assert base_groups == set(TOPIC_GROUPS.values())
    per_subject = {}
    for case in CASES:
        per_subject.setdefault(case["subject_id"], 0)
        per_subject[case["subject_id"]] += 1
    assert min(per_subject.values()) >= 8

    action_signatures = {_action_signature(case["actions"]) for case in CASES}
    assert len(action_signatures) >= MIN_GENERATED

    outcome_signatures = set()
    features = {
        "consecutive": 0,
        "alternating": 0,
        "capacity_boundary": 0,
        "rejection_recovery": 0,
        "multi_reset": 0,
        "post_completion_capacity": 0,
        "post_completion_done": 0,
        "empty_or_missing_rejection": 0,
    }
    groups_with_recovery = set()
    groups_with_multi_reset = set()
    for case in CASES:
        trace, _ = _case_trace(case)
        outcome_signatures.add(_outcome_signature(trace))
        steps = trace["steps"]
        names = [step["action"] for step in steps]
        codes = _violation_codes_by_step(trace)
        all_codes = {code for values in codes.values() for code in values}
        has_run = any(
            names[index] != "reset"
            and names[index] == names[index + 1] == names[index + 2]
            for index in range(max(0, len(names) - 2))
        )
        has_alternation = any(
            names[index] == names[index + 2]
            and names[index + 1] == names[index + 3]
            and names[index] != names[index + 1]
            for index in range(max(0, len(names) - 3))
        )
        has_recovery = any(
            not steps[index]["accepted"]
            and any(later["accepted"] for later in steps[index + 1:])
            for index in range(len(steps))
        )
        reset_count = sum(1 for step in steps if step["action"] == "reset")
        if has_run:
            features["consecutive"] += 1
        if has_alternation:
            features["alternating"] += 1
        if "capacity_full" in all_codes:
            features["capacity_boundary"] += 1
        if has_recovery:
            features["rejection_recovery"] += 1
            groups_with_recovery.add(case["coverage_group"])
        if reset_count >= 2:
            features["multi_reset"] += 1
            groups_with_multi_reset.add(case["coverage_group"])
        if "empty_removal_rejected" in all_codes or "key_not_found" in all_codes:
            features["empty_or_missing_rejection"] += 1
        for index, step in enumerate(steps):
            step_codes = codes.get(step["index"], set())
            if "capacity_full" in step_codes and index + 1 < len(steps):
                features["post_completion_capacity"] += 1
            if "already_finished" in step_codes and index + 1 < len(steps):
                features["post_completion_done"] += 1

    assert len(outcome_signatures) >= MIN_GENERATED
    assert all(value > 0 for value in features.values()), features
    assert groups_with_recovery == set(TOPIC_GROUPS.values())
    assert groups_with_multi_reset == set(TOPIC_GROUPS.values())


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_generated_sequence_trace_legality_determinism_reset_and_rejection(case):
    spec = case["spec"]
    actions = case["actions"]
    spec_before = copy.deepcopy(spec)
    actions_before = copy.deepcopy(actions)

    classification = _classify_sequence(spec, actions)
    if classification["kind"] == "engine_defect":
        minimal = _minimize_defect(spec, actions)
        detail = classification.get("failures") or classification.get("reason")
        pytest.fail(f"引擎缺陷最小反例 {case['id']}: actions={minimal} detail={detail}")
    assert classification["kind"] == "ok", (
        f"规格自身不支持 {case['id']}: reason={classification.get('reason')} "
        f"actions={actions}"
    )
    trace = classification["trace"]
    checks = classification["checks"]

    contracts.validate_semantic_trace(trace, spec)
    assert _same(spec, spec_before)
    assert _same(actions, actions_before)

    trace_again = teaching.evaluate_teaching_spec(spec, actions)
    checks_again = teaching.independent_property_checks(spec, trace_again)
    assert _same(trace, trace_again)
    assert checks == checks_again
    assert _same(spec, spec_before) and _same(actions, actions_before)
    assert checks and all(row["holds"] for row in checks), (
        f"{case['id']} 独立属性检查失败: "
        f"{[row for row in checks if not row['holds']]}"
    )

    previous_state = trace["initial_state"]
    for step in trace["steps"]:
        state = step["state"]
        if step["action"] == "reset" and step["accepted"]:
            assert _same(state, trace["initial_state"]), (
                f"{case['id']} reset 未恢复初态 step={step['index']}"
            )
            reset_checks = [
                row for row in checks
                if row["step"] == step["index"]
                and row["code"].endswith("reset_restores_initial")
            ]
            assert reset_checks and all(row["holds"] for row in reset_checks)
        if not step["accepted"]:
            assert _same(state, previous_state), (
                f"{case['id']} 拒绝改变了状态 step={step['index']} "
                f"action={step['action']}"
            )
            assert any(
                item.get("step") == step["index"]
                for item in trace.get("violations", [])
            ), f"{case['id']} 拒绝缺少违规记录 step={step['index']}"
        previous_state = state

    for index, step in enumerate(trace["steps"]):
        if step["action"] != "reset" or not step["accepted"]:
            continue
        suffix = actions[index + 1:]
        if not suffix:
            continue
        suffix_trace = teaching.evaluate_teaching_spec(spec, suffix)
        original_tail = trace["steps"][index + 1:]
        assert len(suffix_trace["steps"]) == len(original_tail)
        for got, want in zip(suffix_trace["steps"], original_tail):
            assert got["action"] == want["action"]
            assert got["accepted"] == want["accepted"]
            assert _same(got["state"], want["state"])
            assert _same(got["observables"], want["observables"])
        assert _same(suffix_trace["terminal_state"], trace["terminal_state"])


def test_topic_semantic_coverage_across_generated_sequences():
    ring_states = []
    shared_states = []
    queue_states = []
    queue_specs = {}
    sorting_terminals = []
    sorting_acceptance = []
    hash_states = []
    hash_steps = []
    graph_terminals = {}
    graph_resets = 0
    violations_by_group = {}
    actions_by_group = {}

    for case in CASES:
        trace, checks = _case_trace(case)
        group = case["coverage_group"]
        actions_by_group.setdefault(group, set()).update(
            step["action"] for step in trace["steps"]
        )
        for code in _violation_codes_by_step(trace).values():
            violations_by_group.setdefault(group, set()).update(code)
        for step in trace["steps"]:
            state = step["state"]
            if group == "circular_queue":
                ring_states.append(state)
            elif group == "shared_stack":
                shared_states.append(state)
            elif group == "two_stack_queue":
                queue_states.append(state)
                queue_specs[id(case)] = case["spec"]
            elif group == "sorting":
                sorting_steps = trace["steps"]
                sorting_terminals.append((case, trace["terminal_state"], checks))
            elif group == "hash_table":
                hash_states.append(state)
                hash_steps.append(step)
            elif group in ("graph_bfs", "graph_dfs"):
                graph_terminals.setdefault(case["subject_id"], set()).add(
                    (trace["terminal_state"]["done"],
                     tuple(trace["terminal_state"]["visited"]))
                )
                if step["action"] == "reset" and step["accepted"]:
                    graph_resets += 1
        if group == "sorting":
            sorting_acceptance.append((case, checks))

    assert any(state["wrap_count"] > 0 for state in ring_states)
    assert any(state["head"] > 0 or state["tail"] > 0 for state in ring_states)
    assert {"capacity_full", "empty_removal_rejected"} <= violations_by_group["circular_queue"]

    assert any(state["count"] == len(state["slots"]) for state in shared_states)
    assert any(state["size_a"] > 0 and state["size_b"] > 0 for state in shared_states)
    assert any(
        state["count"] == len(state["slots"])
        and state["top_a"] + 1 == state["top_b"]
        for state in shared_states
    )
    assert {"capacity_full", "empty_removal_rejected"} <= violations_by_group["shared_stack"]

    assert any(state["transfer_count"] > 0 for state in queue_states)
    assert any(
        state["in_stack"] and state["out_stack"] for state in queue_states
    )
    transfer_triggered = False
    queue_resets = 0
    for case in CASES:
        if case["coverage_group"] != "two_stack_queue":
            continue
        trace, _ = _case_trace(case)
        previous = trace["initial_state"]
        for step in trace["steps"]:
            if step["action"] == "peek_front" and step["accepted"]:
                if step["state"]["transfer_count"] > previous["transfer_count"]:
                    transfer_triggered = True
            if step["action"] == "reset" and step["accepted"]:
                queue_resets += 1
                assert step["state"]["transfer_count"] == trace["initial_state"]["transfer_count"]
            previous = step["state"]
    assert transfer_triggered
    assert queue_resets > 0
    assert {"capacity_full", "empty_removal_rejected"} <= violations_by_group["two_stack_queue"]

    assert any(state["done"] for _, state, _ in sorting_terminals)
    assert "already_finished" in violations_by_group["sorting"]
    assert "reset" in actions_by_group["sorting"]
    insertion_checks = [
        row for case, checks in sorting_acceptance
        if case["spec"]["semantics"]["algorithm"] == "insertion"
        for row in checks
        if row["code"] == "sorting_stable_preserves_equal_order"
    ]
    assert insertion_checks and all(row["holds"] for row in insertion_checks)
    insertion_stable = False
    for case, state, _ in sorting_terminals:
        spec = case["spec"]
        if (spec["semantics"]["algorithm"] == "insertion"
                and state["done"]):
            initial = spec["initial_state"]
            initial_equal = [label for key, label in zip(initial["keys"], initial["labels"])
                             if key == 3]
            final_equal = [label for key, label in zip(state["keys"], state["labels"])
                           if key == 3]
            assert initial_equal == ["a", "d"]
            assert final_equal == initial_equal
            insertion_stable = True
    assert insertion_stable
    selection_unstable = False
    for case, state, _ in sorting_terminals:
        if (case["subject_id"] == "sorting_stability"
                and state["done"] and state["is_sorted"]):
            initial = case["spec"]["initial_state"]
            if state["labels"] != initial["labels"]:
                assert state["labels"] == ["c", "b", "a"]
                selection_unstable = True
    assert selection_unstable

    assert any(state["tombstone_count"] > 0 for state in hash_states)
    assert any(state["probe_count"] > 0 for state in hash_states)
    assert any(state["probes"] for state in hash_states)
    assert {"key_not_found", "capacity_full"} <= violations_by_group["hash_table"]
    assert {"insert", "update", "find", "delete"} <= {
        step["state"]["last_action"] for step in hash_steps
    }

    assert graph_resets > 0
    assert {"already_finished"} <= violations_by_group["graph_bfs"]
    assert {"already_finished"} <= violations_by_group["graph_dfs"]
    bfs_done = {
        visited for done, visited in graph_terminals["graph_bfs"] if done
    }
    dfs_done = {
        visited for done, visited in graph_terminals["graph_dfs"] if done
    }
    assert any(visited == ("A", "B", "C", "D", "E", "F") for visited in bfs_done)
    assert any(visited == ("A", "B", "D", "F", "C", "E") for visited in dfs_done)
    assert bfs_done != dfs_done
    for subject_id, allowed in (
        ("graph_directed_bfs", {"A", "B", "C", "D", "E"}),
        ("graph_directed_dfs", {"A", "B", "C", "D", "E"}),
        ("graph_multi_component_bfs", {"A", "B"}),
        ("graph_multi_component_dfs", {"A", "B"}),
        ("graph_single_vertex_bfs", {"A"}),
    ):
        done_visits = {
            visited for done, visited in graph_terminals[subject_id] if done
        }
        assert done_visits, subject_id
        for visited in done_visits:
            assert set(visited) <= allowed
    assert any(
        visited == ("A", "B")
        for done, visited in graph_terminals["graph_multi_component_bfs"]
        if done
    )


def _replay_expectation(spec):
    sem = spec["semantics"]
    family = sem["family"]
    if family == teaching.FAMILY_LINEAR:
        if sem.get("storage") == "ring":
            return "linear_items_match_semantics", ("wrap_count",)
        return "linear_items_match_semantics", ()
    if family == teaching.FAMILY_MULTI_STACK:
        if sem["mode"] == "shared":
            return "multi_stack_state_matches_semantics", ()
        return "queue_adapter_state_matches_semantics", ("transfer_count",)
    if family == teaching.FAMILY_SORTING:
        return "sorting_state_matches_semantics", ("compare_count", "swap_count")
    if family == teaching.FAMILY_HASH_TABLE:
        return "hash_state_matches_semantics", ("probe_count",)
    if family == teaching.FAMILY_GRAPH:
        return "graph_state_matches_semantics", ("step_count",)
    raise AssertionError(f"未覆盖语义族: {family}")


def test_unified_replay_and_counter_monotonicity_across_generated_sequences():
    seen_groups = set()
    for case in CASES:
        trace, checks = _case_trace(case)
        expected_code, counters = _replay_expectation(case["spec"])
        assert any(row["code"] == expected_code and row["holds"] for row in checks)
        if counters:
            previous = trace["initial_state"]
            for step in trace["steps"]:
                current = step["state"]
                if step["action"] == "reset":
                    if step["accepted"]:
                        for field in counters:
                            assert _same(current[field], trace["initial_state"][field])
                else:
                    for field in counters:
                        assert type(current[field]) is int
                        assert type(previous[field]) is int
                        assert current[field] >= previous[field], (
                            f"{case['id']} 累计量回退 {field} step={step['index']}"
                        )
                        if not step["accepted"]:
                            assert current[field] == previous[field]
                previous = current
        seen_groups.add(case["coverage_group"])
    assert seen_groups == set(TOPIC_GROUPS.values())


def test_spec_unsupported_actions_are_classified_separately_from_engine_defects():
    ring = BASE_SPECS["circular_queue"]
    shared = BASE_SPECS["shared_stack"]
    queue = BASE_SPECS["two_stack_queue"]
    sorting = BASE_SPECS["sorting_stability"]
    hash_spec = BASE_SPECS["hash_table_tombstone"]
    graph = BASE_SPECS["graph_bfs"]

    probes = [
        (ring, [_act("push_front", value=1)], "undeclared_action"),
        (ring, [_act("push_rear")], "missing_param"),
        (shared, [_act("pop_a", value="a")], "undeclared_param"),
        (queue, [_act("enqueue")], "missing_param"),
        (sorting, [_act("reset", value=1)], "undeclared_param"),
        (graph, [_act("advance", x=1)], "undeclared_param"),
        (hash_spec, [_act("insert", key=1.5, value="a")], "键类型非法"),
        (sorting, [_act("advance") for _ in range(teaching.MAX_STEPS + 1)], "too_many_steps"),
    ]
    for spec, actions, expected in probes:
        result = _classify_sequence(spec, actions)
        assert result["kind"] == "spec_unsupported", (expected, result)
        assert expected in result["reason"], (expected, result)

    valid_case = CASES[0]
    assert _classify_sequence(valid_case["spec"], valid_case["actions"])["kind"] == "ok"

    trace, _ = _case_trace(valid_case)
    tampered = copy.deepcopy(trace)
    tampered["terminal_state"]["items"] = ["tampered"]
    defect = _classify_trace(valid_case["spec"], tampered)
    assert defect["kind"] == "engine_defect"
    assert defect["failures"]

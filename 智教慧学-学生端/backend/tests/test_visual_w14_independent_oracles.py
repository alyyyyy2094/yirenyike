"""W14-AA 独立参考算法交叉验证。

纯标准库、离线测试。生产语义只通过公开入口 evaluate_teaching_spec 驱动；
独立参考实现使用 collections.deque / 独立 Python 容器 / Python sorted 等
与生产引擎不同的数据结构与写法，避免共用错误逻辑导致自证正确。
"""
from __future__ import annotations

import copy
import random
from collections import Counter, deque

import pytest

from app.services import visual_teaching_spec as spec_mod
from app.services import visual_w14_contracts as contracts

RANDOM_CASES = 24
SEED_RING = 20261223
SEED_SHARED = 20261224
SEED_QUEUE = 20261225
SEED_SORTING = 20261226
SEED_HASH = 20261227
SEED_GRAPH = 20261228

RING_STATE = (
    "items", "size", "last_result", "slots", "head", "tail", "count", "wrap_count",
)
RING_EXTRA = ("items_on_rejection", "initial_items")

SHARED_STATE = (
    "slots", "stack_a", "stack_b", "size_a", "size_b", "count",
    "top_a", "top_b", "last_result",
)
SHARED_EXTRA = ("initial_slots", "initial_stack_a", "initial_stack_b", "slots_on_rejection")

QUEUE_STATE = (
    "in_stack", "out_stack", "items", "size", "in_size", "out_size",
    "transfer_count", "last_result",
)
QUEUE_EXTRA = (
    "initial_in_stack", "initial_out_stack",
    "items_on_rejection", "in_stack_on_rejection", "out_stack_on_rejection",
)

SORTING_STATE = (
    "keys", "labels", "size", "algorithm", "done", "is_sorted",
    "compare_count", "swap_count", "last_action", "pass_index", "cursor", "min_index",
)
SORTING_EXTRA = (
    "keys_on_rejection", "labels_on_rejection", "initial_keys", "initial_labels",
)

HASH_STATE = (
    "capacity", "states", "keys", "values", "size", "tombstone_count",
    "last_result", "last_action", "probes", "probe_count",
)
HASH_EXTRA = (
    "initial_states", "initial_keys", "initial_values",
    "states_on_rejection", "keys_on_rejection", "values_on_rejection",
)

GRAPH_STATE = (
    "adjacency", "traversal", "start", "directed", "frontier", "visited",
    "last_visited", "step_count", "done",
)
GRAPH_EXTRA = (
    "initial_adjacency", "initial_frontier", "initial_visited",
    "frontier_on_rejection", "visited_on_rejection",
)


def _obs(kind, timing="after_action", *, item_kind=None, nullable=False):
    decl = {"kind": kind, "compare": "exact", "timing": timing}
    if item_kind is not None:
        decl["item_kind"] = item_kind
    if nullable:
        decl["nullable"] = True
    return decl


def _spec(topic, semantics, initial_state, actions, observables):
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": topic,
        "source": {
            "origin": "clarified_default",
            "references": ["W14-AA 独立参考算法交叉验证合成教学规格"],
        },
        "semantics": semantics,
        "initial_state": initial_state,
        "actions": actions,
        "observables": observables,
    }


def _action(name, kind, preconditions, observables, params=None, rejection_observables=None):
    action = {
        "name": name,
        "kind": kind,
        "params": list(params or []),
        "preconditions": list(preconditions),
        "completion": {"timing": "restore" if kind == "reset" else "after_action",
                       "observables": list(observables)},
    }
    if rejection_observables is not None:
        action["rejection"] = {
            "preserves_state": True,
            "feedback_required": True,
            "observables": list(rejection_observables),
        }
    return action


# ---------------------------------------------------------------------------
# 独立参考实现：环形队列（collections.deque 维护逻辑序列）
# ---------------------------------------------------------------------------

class _RingOracle:
    def __init__(self, capacity, initial_items):
        self.capacity = capacity
        self.initial_items = list(initial_items)
        self.reset()

    def reset(self):
        self._items = deque(self.initial_items)
        self._slots = list(self.initial_items) + [None] * (self.capacity - len(self.initial_items))
        self._head = 0
        self._tail = len(self.initial_items) % self.capacity
        self._wrap = 0
        self._result = None

    def state(self):
        items = list(self._items)
        return {
            "items": items,
            "size": len(items),
            "last_result": self._result,
            "slots": list(self._slots),
            "head": self._head,
            "tail": self._tail,
            "count": len(items),
            "wrap_count": self._wrap,
            "items_on_rejection": list(items),
            "initial_items": list(self.initial_items),
        }

    def apply(self, name, args):
        if name == "reset":
            self.reset()
            return True, None
        if name == "push_rear":
            value = args["value"]
            if len(self._items) >= self.capacity:
                return False, "capacity_full"
            assert self._slots[self._tail] is None
            self._slots[self._tail] = value
            if self._tail == self.capacity - 1:
                self._wrap += 1
            self._tail = (self._tail + 1) % self.capacity
            self._items.append(value)
            return True, None
        if name in ("pop_front", "peek_front"):
            if not self._items:
                return False, "empty_removal_rejected"
            assert self._slots[self._head] == self._items[0]
            if name == "peek_front":
                self._result = self._items[0]
                return True, None
            value = self._items.popleft()
            self._slots[self._head] = None
            if self._head == self.capacity - 1:
                self._wrap += 1
            self._head = (self._head + 1) % self.capacity
            self._result = value
            return True, None
        raise ValueError(f"unsupported ring action: {name}")


def _ring_spec(capacity, initial_items):
    oracle = _RingOracle(capacity, initial_items)
    initial = oracle.state()
    observables = {
        "items": _obs("array", item_kind="number"),
        "size": _obs("number"),
        "last_result": _obs("number", nullable=True),
        "slots": _obs("array", item_kind="mixed"),
        "head": _obs("number"),
        "tail": _obs("number"),
        "count": _obs("number"),
        "wrap_count": _obs("number"),
        "items_on_rejection": _obs("array", "on_rejection", item_kind="number"),
        "initial_items": _obs("array", "initial", item_kind="number"),
    }
    reject_obs = list(RING_STATE) + ["items_on_rejection"]
    actions = [
        _action("push_rear", "mutation", ["队列未满"],
                RING_STATE, params=[{"name": "value", "kind": "number", "required": True}],
                rejection_observables=reject_obs),
        _action("pop_front", "query", ["队列非空"], RING_STATE,
                rejection_observables=reject_obs),
        _action("peek_front", "query", ["队列非空"], RING_STATE,
                rejection_observables=reject_obs),
        _action("reset", "reset", [], RING_STATE),
    ]
    semantics = {
        "family": "linear_sequence",
        "front": "left",
        "rear": "right",
        "capacity": capacity,
        "empty_removal": "reject",
        "elements": ["number"],
        "storage": "ring",
    }
    return _spec("ring_independent_oracle", semantics, initial, actions, observables)


# ---------------------------------------------------------------------------
# 独立参考实现：共享栈（独立 Python 列表）
# ---------------------------------------------------------------------------

class _SharedOracle:
    def __init__(self, capacity, initial_a, initial_b):
        self.capacity = capacity
        self.initial_a = list(initial_a)
        self.initial_b = list(initial_b)
        self.initial_slots = self._layout(self.initial_a, self.initial_b)
        self.reset()

    def _layout(self, stack_a, stack_b):
        gap = self.capacity - len(stack_a) - len(stack_b)
        return list(stack_a) + [None] * gap + list(reversed(stack_b))

    def reset(self):
        self.a = list(self.initial_a)
        self.b = list(self.initial_b)
        self.result = None

    def state(self):
        slots = self._layout(self.a, self.b)
        return {
            "slots": slots,
            "stack_a": list(self.a),
            "stack_b": list(self.b),
            "size_a": len(self.a),
            "size_b": len(self.b),
            "count": len(self.a) + len(self.b),
            "top_a": len(self.a) - 1,
            "top_b": self.capacity - len(self.b),
            "last_result": self.result,
            "initial_slots": list(self.initial_slots),
            "initial_stack_a": list(self.initial_a),
            "initial_stack_b": list(self.initial_b),
            "slots_on_rejection": list(slots),
        }

    def apply(self, name, args):
        if name == "reset":
            self.reset()
            return True, None
        if name in ("push_a", "push_b"):
            if len(self.a) + len(self.b) >= self.capacity:
                return False, "capacity_full"
            value = args["value"]
            if name == "push_a":
                self.a.append(value)
            else:
                self.b.append(value)
            return True, None
        if name in ("pop_a", "pop_b", "peek_a", "peek_b"):
            target = self.a if name.endswith("_a") else self.b
            if not target:
                return False, "empty_removal_rejected"
            if name.startswith("peek"):
                self.result = target[-1]
            else:
                self.result = target.pop()
            return True, None
        raise ValueError(f"unsupported shared stack action: {name}")


def _shared_spec(capacity, stack_a, stack_b):
    oracle = _SharedOracle(capacity, stack_a, stack_b)
    initial = oracle.state()
    observables = {
        "slots": _obs("array", item_kind="mixed"),
        "stack_a": _obs("array", item_kind="string"),
        "stack_b": _obs("array", item_kind="string"),
        "size_a": _obs("number"),
        "size_b": _obs("number"),
        "count": _obs("number"),
        "top_a": _obs("number"),
        "top_b": _obs("number"),
        "last_result": _obs("string", nullable=True),
        "initial_slots": _obs("array", "initial", item_kind="mixed"),
        "initial_stack_a": _obs("array", "initial", item_kind="string"),
        "initial_stack_b": _obs("array", "initial", item_kind="string"),
        "slots_on_rejection": _obs("array", "on_rejection", item_kind="mixed"),
    }
    reject_obs = list(SHARED_STATE) + ["slots_on_rejection"]
    push_params = [{"name": "value", "kind": "string", "required": True}]
    actions = []
    for side in ("a", "b"):
        actions.append(_action(f"push_{side}", "mutation", ["共享槽位未满"],
                               SHARED_STATE, params=push_params,
                               rejection_observables=reject_obs))
    for verb in ("pop", "peek"):
        for side in ("a", "b"):
            actions.append(_action(f"{verb}_{side}", "query", [f"栈 {side} 非空"],
                                   SHARED_STATE, rejection_observables=reject_obs))
    actions.append(_action("reset", "reset", [], SHARED_STATE))
    semantics = {
        "family": "multi_stack",
        "mode": "shared",
        "capacity": capacity,
        "elements": ["string"],
    }
    return _spec("shared_stack_independent_oracle", semantics, initial, actions, observables)


# ---------------------------------------------------------------------------
# 独立参考实现：双栈队列（双 Python 列表 + 逻辑 FIFO deque 交叉核对）
# ---------------------------------------------------------------------------

class _QueueOracle:
    def __init__(self, capacity, initial_in, initial_out):
        self.capacity = capacity
        self.initial_in = list(initial_in)
        self.initial_out = list(initial_out)
        self._initial_fifo = list(reversed(self.initial_out)) + list(self.initial_in)
        self.reset()

    def reset(self):
        self.in_stack = list(self.initial_in)
        self.out_stack = list(self.initial_out)
        self.transfer_count = 0
        self.result = None
        self.fifo = deque(self._initial_fifo)

    def state(self):
        items = list(reversed(self.out_stack)) + list(self.in_stack)
        assert items == list(self.fifo)
        return {
            "in_stack": list(self.in_stack),
            "out_stack": list(self.out_stack),
            "items": items,
            "size": len(self.in_stack) + len(self.out_stack),
            "in_size": len(self.in_stack),
            "out_size": len(self.out_stack),
            "transfer_count": self.transfer_count,
            "last_result": self.result,
            "initial_in_stack": list(self.initial_in),
            "initial_out_stack": list(self.initial_out),
            "items_on_rejection": list(items),
            "in_stack_on_rejection": list(self.in_stack),
            "out_stack_on_rejection": list(self.out_stack),
        }

    def apply(self, name, args):
        if name == "reset":
            self.reset()
            return True, None
        if name == "enqueue":
            if len(self.in_stack) + len(self.out_stack) >= self.capacity:
                return False, "capacity_full"
            value = args["value"]
            self.in_stack.append(value)
            self.fifo.append(value)
            return True, None
        if name in ("dequeue", "peek_front"):
            if not self.in_stack and not self.out_stack:
                return False, "empty_removal_rejected"
            if not self.out_stack:
                while self.in_stack:
                    self.out_stack.append(self.in_stack.pop())
                    self.transfer_count += 1
            if name == "peek_front":
                assert self.out_stack[-1] == self.fifo[0]
                self.result = self.out_stack[-1]
                return True, None
            expected = self.fifo.popleft()
            self.result = self.out_stack.pop()
            assert self.result == expected
            return True, None
        raise ValueError(f"unsupported queue action: {name}")


def _queue_spec(capacity, initial_in, initial_out):
    oracle = _QueueOracle(capacity, initial_in, initial_out)
    initial = oracle.state()
    observables = {
        "in_stack": _obs("array", item_kind="string"),
        "out_stack": _obs("array", item_kind="string"),
        "items": _obs("array", item_kind="string"),
        "size": _obs("number"),
        "in_size": _obs("number"),
        "out_size": _obs("number"),
        "transfer_count": _obs("number"),
        "last_result": _obs("string", nullable=True),
        "initial_in_stack": _obs("array", "initial", item_kind="string"),
        "initial_out_stack": _obs("array", "initial", item_kind="string"),
        "items_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "in_stack_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "out_stack_on_rejection": _obs("array", "on_rejection", item_kind="string"),
    }
    reject_obs = list(QUEUE_STATE) + [
        "items_on_rejection", "in_stack_on_rejection", "out_stack_on_rejection",
    ]
    actions = [
        _action("enqueue", "mutation", ["队列未满"], QUEUE_STATE,
                params=[{"name": "value", "kind": "string", "required": True}],
                rejection_observables=reject_obs),
        _action("dequeue", "query", ["队列非空"], QUEUE_STATE,
                rejection_observables=reject_obs),
        _action("peek_front", "query", ["队列非空"], QUEUE_STATE,
                rejection_observables=reject_obs),
        _action("reset", "reset", [], QUEUE_STATE),
    ]
    semantics = {
        "family": "multi_stack",
        "mode": "queue_adapter",
        "capacity": capacity,
        "elements": ["string"],
    }
    return _spec("queue_adapter_independent_oracle", semantics, initial, actions, observables)


# ---------------------------------------------------------------------------
# 独立参考实现：排序（记录元组 + Python sorted 稳定性核对）
# ---------------------------------------------------------------------------

class _SortingOracle:
    def __init__(self, algorithm, keys, labels):
        self.algorithm = algorithm
        self.initial_records = list(zip(keys, labels))
        self.initial_keys = list(keys)
        self.initial_labels = list(labels)
        self.reset()

    def reset(self):
        self.records = list(self.initial_records)
        n = len(self.records)
        self.compare_count = 0
        self.swap_count = 0
        self.last_action = "init"
        if self.algorithm == "insertion":
            self.pass_index = 1 if n > 1 else n
            self.cursor = self.pass_index
            self.min_index = -1
            self.done = n <= 1
        else:
            self.pass_index = 0
            self.cursor = 1 if n > 1 else 0
            self.min_index = 0
            self.done = n <= 1

    def state(self):
        keys = [record[0] for record in self.records]
        labels = [record[1] for record in self.records]
        return {
            "keys": keys,
            "labels": labels,
            "size": len(keys),
            "algorithm": self.algorithm,
            "done": self.done,
            "is_sorted": all(keys[index] >= keys[index - 1] for index in range(1, len(keys))),
            "compare_count": self.compare_count,
            "swap_count": self.swap_count,
            "last_action": self.last_action,
            "pass_index": self.pass_index,
            "cursor": self.cursor,
            "min_index": self.min_index,
            "keys_on_rejection": list(keys),
            "labels_on_rejection": list(labels),
            "initial_keys": list(self.initial_keys),
            "initial_labels": list(self.initial_labels),
        }

    def apply(self, name, args):
        if name == "reset":
            self.reset()
            return True, None
        if name != "advance":
            raise ValueError(f"unsupported sorting action: {name}")
        if self.done:
            return False, "already_finished"
        n = len(self.records)
        self.compare_count += 1
        if self.algorithm == "insertion":
            cursor = self.cursor
            if self.records[cursor][0] < self.records[cursor - 1][0]:
                self.records[cursor - 1], self.records[cursor] = (
                    self.records[cursor], self.records[cursor - 1],
                )
                self.swap_count += 1
                self.last_action = "swap"
                self.cursor = cursor - 1
            else:
                self.last_action = "compare"
                self.cursor = 0
            if self.cursor == 0:
                self.pass_index += 1
                self.cursor = self.pass_index
                self.done = self.pass_index >= n
            else:
                self.done = False
            return True, None
        cursor = self.cursor
        min_index = self.min_index
        if self.records[cursor][0] < self.records[min_index][0]:
            min_index = cursor
        cursor += 1
        if cursor >= n:
            if min_index != self.pass_index:
                self.records[self.pass_index], self.records[min_index] = (
                    self.records[min_index], self.records[self.pass_index],
                )
                self.swap_count += 1
                self.last_action = "swap"
            else:
                self.last_action = "commit"
            self.pass_index += 1
            self.cursor = self.pass_index + 1
            self.min_index = self.pass_index
            self.done = self.pass_index >= n - 1
        else:
            self.cursor = cursor
            self.min_index = min_index
            self.last_action = "compare"
            self.done = False
        return True, None


def _sorting_spec(algorithm, keys, labels):
    oracle = _SortingOracle(algorithm, keys, labels)
    initial = oracle.state()
    observables = {
        "keys": _obs("array", item_kind="number"),
        "labels": _obs("array", item_kind="string"),
        "size": _obs("number"),
        "algorithm": _obs("string", "initial"),
        "done": _obs("boolean"),
        "is_sorted": _obs("boolean"),
        "compare_count": _obs("number"),
        "swap_count": _obs("number"),
        "last_action": _obs("string"),
        "pass_index": _obs("number"),
        "cursor": _obs("number"),
        "min_index": _obs("number"),
        "keys_on_rejection": _obs("array", "on_rejection", item_kind="number"),
        "labels_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "initial_keys": _obs("array", "initial", item_kind="number"),
        "initial_labels": _obs("array", "initial", item_kind="string"),
    }
    reject_obs = list(SORTING_STATE) + ["keys_on_rejection", "labels_on_rejection"]
    actions = [
        _action("advance", "advance", ["尚未完成排序"], SORTING_STATE,
                rejection_observables=reject_obs),
        _action("reset", "reset", [], SORTING_STATE),
    ]
    return _spec(
        "sorting_independent_oracle",
        {"family": "sorting", "algorithm": algorithm},
        initial, actions, observables,
    )


def _sorting_plan(algorithm, keys, labels, *, include_reset=False):
    oracle = _SortingOracle(algorithm, keys, labels)
    steps = 0
    while not oracle.done:
        oracle.apply("advance", {})
        steps += 1
        assert steps <= 128
    actions = [{"action": "advance", "args": {}}] * (steps + 1)
    if include_reset:
        actions.append({"action": "reset", "args": {}})
        actions.extend([{"action": "advance", "args": {}}] * max(1, min(2, steps)))
    return actions


# ---------------------------------------------------------------------------
# 独立参考实现：哈希表（线性探测/tombstone 逐操作独立模拟）
# ---------------------------------------------------------------------------

class _HashOracle:
    def __init__(self, capacity):
        self.capacity = capacity
        self.reset()

    def reset(self):
        self.states = ["empty"] * self.capacity
        self.keys = [None] * self.capacity
        self.values = [None] * self.capacity
        self.size = 0
        self.tombstone_count = 0
        self.last_result = None
        self.last_action = "init"
        self.probes = []
        self.probe_count = 0

    def state(self):
        return {
            "capacity": self.capacity,
            "states": list(self.states),
            "keys": list(self.keys),
            "values": list(self.values),
            "size": self.size,
            "tombstone_count": self.tombstone_count,
            "last_result": self.last_result,
            "last_action": self.last_action,
            "probes": list(self.probes),
            "probe_count": self.probe_count,
            "initial_states": ["empty"] * self.capacity,
            "initial_keys": [None] * self.capacity,
            "initial_values": [None] * self.capacity,
            "states_on_rejection": list(self.states),
            "keys_on_rejection": list(self.keys),
            "values_on_rejection": list(self.values),
        }

    def _record(self, visited, action, result):
        self.probes = list(visited)
        self.probe_count += len(visited)
        self.last_action = action
        self.last_result = result

    def apply(self, name, args):
        if name == "reset":
            self.reset()
            return True, None
        capacity = self.capacity
        if name == "insert":
            key = args["key"]
            value = args["value"]
            visited = []
            first_tombstone = None
            index = key % capacity
            for _ in range(capacity):
                visited.append(index)
                if self.states[index] == "occupied":
                    if self.keys[index] == key:
                        self.values[index] = value
                        self._record(visited, "update", value)
                        return True, None
                elif self.states[index] == "tombstone":
                    if first_tombstone is None:
                        first_tombstone = index
                else:
                    target = first_tombstone if first_tombstone is not None else index
                    if first_tombstone is not None:
                        self.tombstone_count -= 1
                    self.states[target] = "occupied"
                    self.keys[target] = key
                    self.values[target] = value
                    self.size += 1
                    self._record(visited, "insert", value)
                    return True, None
                index = (index + 1) % capacity
            if first_tombstone is not None:
                self.states[first_tombstone] = "occupied"
                self.keys[first_tombstone] = key
                self.values[first_tombstone] = value
                self.size += 1
                self.tombstone_count -= 1
                self._record(visited, "insert", value)
                return True, None
            return False, "capacity_full"
        if name in ("find", "delete"):
            key = args["key"]
            visited = []
            index = key % capacity
            for _ in range(capacity):
                visited.append(index)
                if self.states[index] == "empty":
                    return False, "key_not_found"
                if self.states[index] == "occupied" and self.keys[index] == key:
                    old_value = self.values[index]
                    if name == "find":
                        self._record(visited, "find", old_value)
                        return True, None
                    self.states[index] = "tombstone"
                    self.keys[index] = None
                    self.values[index] = None
                    self.size -= 1
                    self.tombstone_count += 1
                    self._record(visited, "delete", old_value)
                    return True, None
                index = (index + 1) % capacity
            return False, "key_not_found"
        raise ValueError(f"unsupported hash action: {name}")


def _hash_spec(capacity):
    oracle = _HashOracle(capacity)
    initial = oracle.state()
    observables = {
        "capacity": _obs("number"),
        "states": _obs("array", item_kind="string"),
        "keys": _obs("array", item_kind="mixed"),
        "values": _obs("array", item_kind="mixed"),
        "size": _obs("number"),
        "tombstone_count": _obs("number"),
        "last_result": _obs("string", nullable=True),
        "last_action": _obs("string"),
        "probes": _obs("array", item_kind="number"),
        "probe_count": _obs("number"),
        "initial_states": _obs("array", "initial", item_kind="string"),
        "initial_keys": _obs("array", "initial", item_kind="mixed"),
        "initial_values": _obs("array", "initial", item_kind="mixed"),
        "states_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "keys_on_rejection": _obs("array", "on_rejection", item_kind="mixed"),
        "values_on_rejection": _obs("array", "on_rejection", item_kind="mixed"),
    }
    reject_obs = list(HASH_STATE) + [
        "states_on_rejection", "keys_on_rejection", "values_on_rejection",
    ]
    actions = [
        _action("insert", "mutation", ["表未满或存在同键/删除标记可复用"], HASH_STATE,
                params=[
                    {"name": "key", "kind": "number", "required": True},
                    {"name": "value", "kind": "string", "required": True},
                ],
                rejection_observables=reject_obs),
        _action("find", "query", ["键存在"], HASH_STATE,
                params=[{"name": "key", "kind": "number", "required": True}],
                rejection_observables=reject_obs),
        _action("delete", "mutation", ["键存在"], HASH_STATE,
                params=[{"name": "key", "kind": "number", "required": True}],
                rejection_observables=reject_obs),
        _action("reset", "reset", [], HASH_STATE),
    ]
    semantics = {
        "family": "hash_table",
        "capacity": capacity,
        "hash": "mod",
        "collision": "linear_probe",
        "deleted": "tombstone",
    }
    return _spec("hash_table_independent_oracle", semantics, initial, actions, observables)


# ---------------------------------------------------------------------------
# 独立参考实现：图遍历（BFS deque / DFS 栈，严格升序邻接）
# ---------------------------------------------------------------------------

class _GraphOracle:
    def __init__(self, adjacency, traversal, directed, start):
        self.initial_adjacency = {
            vertex: list(adjacency[vertex]) for vertex in sorted(adjacency)
        }
        self.traversal = traversal
        self.directed = directed
        self.start = start
        self.reset()

    def reset(self):
        if self.traversal == "bfs":
            self._frontier = deque([self.start])
        else:
            self._frontier = [self.start]
        self.visited = []
        self.last_visited = None
        self.step_count = 0
        self.done = False

    def state(self):
        frontier = list(self._frontier)
        return {
            "adjacency": copy.deepcopy(self.initial_adjacency),
            "traversal": self.traversal,
            "start": self.start,
            "directed": self.directed,
            "frontier": frontier,
            "visited": list(self.visited),
            "last_visited": self.last_visited,
            "step_count": self.step_count,
            "done": self.done,
            "initial_adjacency": copy.deepcopy(self.initial_adjacency),
            "initial_frontier": [self.start],
            "initial_visited": [],
            "frontier_on_rejection": list(frontier),
            "visited_on_rejection": list(self.visited),
        }

    def apply(self, name, args):
        if name == "reset":
            self.reset()
            return True, None
        if name != "advance":
            raise ValueError(f"unsupported graph action: {name}")
        if self.done:
            return False, "already_finished"
        if self.traversal == "bfs":
            vertex = self._frontier.popleft()
        else:
            vertex = self._frontier.pop()
        self.visited.append(vertex)
        self.last_visited = vertex
        self.step_count += 1
        undiscovered = [
            neighbor for neighbor in self.initial_adjacency[vertex]
            if neighbor not in self.visited and neighbor not in self._frontier
        ]
        if self.traversal == "bfs":
            self._frontier.extend(undiscovered)
        else:
            self._frontier.extend(reversed(undiscovered))
        self.done = not self._frontier
        return True, None


def _graph_spec(adjacency, traversal, directed, start):
    oracle = _GraphOracle(adjacency, traversal, directed, start)
    initial = oracle.state()
    observables = {
        "adjacency": _obs("object"),
        "traversal": _obs("string"),
        "start": _obs("string"),
        "directed": _obs("boolean"),
        "frontier": _obs("array", item_kind="string"),
        "visited": _obs("array", item_kind="string"),
        "last_visited": _obs("string", nullable=True),
        "step_count": _obs("number"),
        "done": _obs("boolean"),
        "initial_adjacency": _obs("object", "initial"),
        "initial_frontier": _obs("array", "initial", item_kind="string"),
        "initial_visited": _obs("array", "initial", item_kind="string"),
        "frontier_on_rejection": _obs("array", "on_rejection", item_kind="string"),
        "visited_on_rejection": _obs("array", "on_rejection", item_kind="string"),
    }
    reject_obs = list(GRAPH_STATE) + ["frontier_on_rejection", "visited_on_rejection"]
    actions = [
        _action("advance", "advance", ["尚未完成遍历"], GRAPH_STATE,
                rejection_observables=reject_obs),
        _action("reset", "reset", [], GRAPH_STATE),
    ]
    semantics = {
        "family": "graph",
        "traversal": traversal,
        "directed": directed,
        "start": start,
        "neighbor_order": "ascending",
    }
    return _spec("graph_independent_oracle", semantics, initial, actions, observables)


def _graph_plan(adjacency, traversal, directed, start, *, include_reset=False):
    oracle = _GraphOracle(adjacency, traversal, directed, start)
    steps = 0
    while not oracle.done:
        oracle.apply("advance", {})
        steps += 1
        assert steps <= 128
    actions = [{"action": "advance", "args": {}}] * (steps + 1)
    if include_reset:
        actions.append({"action": "reset", "args": {}})
        actions.extend([{"action": "advance", "args": {}}] * min(2, steps))
    return actions


# ---------------------------------------------------------------------------
# 最小差异比较与差异反例记录
# ---------------------------------------------------------------------------

def _first_diff(actual, expected, path="$"):
    if type(actual) is not type(expected):
        return (
            f"path={path} type_actual={type(actual).__name__} "
            f"type_expected={type(expected).__name__} "
            f"actual={actual!r} expected={expected!r}"
        )
    if isinstance(actual, dict):
        actual_keys = set(actual)
        expected_keys = set(expected)
        if actual_keys != expected_keys:
            return (
                f"path={path} missing={sorted(expected_keys - actual_keys)} "
                f"extra={sorted(actual_keys - expected_keys)}"
            )
        for key in sorted(actual, key=str):
            diff = _first_diff(actual[key], expected[key], f"{path}.{key}")
            if diff is not None:
                return diff
        return None
    if isinstance(actual, list):
        if len(actual) != len(expected):
            return (
                f"path={path} length_actual={len(actual)} "
                f"length_expected={len(expected)}"
            )
        for index, (left, right) in enumerate(zip(actual, expected)):
            diff = _first_diff(left, right, f"{path}[{index}]")
            if diff is not None:
                return diff
        return None
    if actual != expected:
        return f"path={path} actual={actual!r} expected={expected!r}"
    return None


def _assert_same(label, phase, actual, expected):
    diff = _first_diff(actual, expected, "$")
    assert diff is None, f"最小差异反例 label={label} phase={phase} {diff}"


def _compare_with_oracle(label, spec, actions, oracle):
    expected_initial = oracle.state()
    expected_steps = []
    expected_violations = []
    for index, item in enumerate(actions, 1):
        accepted, code = oracle.apply(item["action"], item.get("args", {}))
        expected_steps.append((accepted, code, oracle.state()))
        if code is not None:
            expected_violations.append({"code": code, "step": index})
    expected_terminal = oracle.state()

    trace = spec_mod.evaluate_teaching_spec(spec, copy.deepcopy(actions))
    contracts.validate_semantic_trace(trace, spec)
    _assert_same(label, "initial_state", trace["initial_state"], expected_initial)
    assert len(trace["steps"]) == len(actions)
    for index, (step, expected) in enumerate(zip(trace["steps"], expected_steps), 1):
        accepted, code, expected_state = expected
        action = actions[index - 1]
        phase = f"step[{index}] action={action['action']} args={action.get('args', {})}"
        assert step["index"] == index
        assert step["action"] == action["action"]
        _assert_same(label, f"{phase} accepted", step["accepted"], accepted)
        _assert_same(label, f"{phase} state", step["state"], expected_state)
        for name, value in step["observables"].items():
            _assert_same(label, f"{phase} observables.{name}",
                         value, expected_state[name])
    _assert_same(label, "violations", trace.get("violations", []), expected_violations)
    _assert_same(label, "terminal_state", trace["terminal_state"], expected_terminal)
    return trace


# ---------------------------------------------------------------------------
# 合成输入生成（固定随机种子）
# ---------------------------------------------------------------------------

def _ring_cases():
    rng = random.Random(SEED_RING)
    cases = [(
        "ring-scripted-wrap",
        3,
        [1, 2],
        [
            {"action": "push_rear", "args": {"value": 3}},
            {"action": "push_rear", "args": {"value": 4}},
            {"action": "pop_front", "args": {}},
            {"action": "push_rear", "args": {"value": 5}},
            {"action": "pop_front", "args": {}},
            {"action": "pop_front", "args": {}},
            {"action": "pop_front", "args": {}},
            {"action": "pop_front", "args": {}},
            {"action": "peek_front", "args": {}},
            {"action": "reset", "args": {}},
            {"action": "push_rear", "args": {"value": 9}},
            {"action": "peek_front", "args": {}},
            {"action": "pop_front", "args": {}},
        ],
    )]
    for index in range(RANDOM_CASES):
        capacity = rng.randint(1, 6)
        initial = [rng.randint(1, 99) for _ in range(rng.randint(0, capacity))]
        actions = []
        for _ in range(22):
            roll = rng.random()
            if roll < 0.42:
                actions.append({"action": "push_rear", "args": {"value": rng.randint(1, 99)}})
            elif roll < 0.66:
                actions.append({"action": "pop_front", "args": {}})
            elif roll < 0.82:
                actions.append({"action": "peek_front", "args": {}})
            elif roll < 0.90:
                actions.append({"action": "reset", "args": {}})
            elif roll < 0.96:
                actions.append({"action": "push_rear", "args": {"value": rng.randint(1, 99)}})
            else:
                actions.append({"action": "pop_front", "args": {}})
        cases.append((f"ring-rand-{index:02d}", capacity, initial, actions))
    return cases


def _shared_cases():
    rng = random.Random(SEED_SHARED)
    cases = [(
        "shared-scripted-edge",
        3,
        [],
        [],
        [
            {"action": "pop_a", "args": {}},
            {"action": "push_a", "args": {"value": "A"}},
            {"action": "push_b", "args": {"value": "B"}},
            {"action": "push_a", "args": {"value": "C"}},
            {"action": "push_b", "args": {"value": "D"}},
            {"action": "peek_a", "args": {}},
            {"action": "peek_b", "args": {}},
            {"action": "pop_a", "args": {}},
            {"action": "pop_b", "args": {}},
            {"action": "peek_a", "args": {}},
            {"action": "reset", "args": {}},
            {"action": "push_a", "args": {"value": "E"}},
            {"action": "peek_b", "args": {}},
        ],
    )]
    for index in range(RANDOM_CASES):
        capacity = rng.randint(1, 6)
        size_a = rng.randint(0, min(capacity, 3))
        size_b = rng.randint(0, capacity - size_a)
        initial_a = [f"a{j}" for j in range(size_a)]
        initial_b = [f"b{j}" for j in range(size_b)]
        actions = []
        for step in range(22):
            roll = rng.random()
            value = f"v{step}"
            if roll < 0.40:
                actions.append({"action": "push_a", "args": {"value": value}})
            elif roll < 0.62:
                actions.append({"action": "push_b", "args": {"value": value}})
            elif roll < 0.74:
                actions.append({"action": "pop_a", "args": {}})
            elif roll < 0.86:
                actions.append({"action": "pop_b", "args": {}})
            elif roll < 0.92:
                actions.append({"action": "peek_a", "args": {}})
            elif roll < 0.97:
                actions.append({"action": "peek_b", "args": {}})
            else:
                actions.append({"action": "reset", "args": {}})
        cases.append((f"shared-rand-{index:02d}", capacity, initial_a, initial_b, actions))
    return cases


def _queue_cases():
    rng = random.Random(SEED_QUEUE)
    cases = [(
        "queue-scripted-transfer",
        4,
        ["A", "B"],
        ["C"],
        [
            {"action": "peek_front", "args": {}},
            {"action": "dequeue", "args": {}},
            {"action": "dequeue", "args": {}},
            {"action": "peek_front", "args": {}},
            {"action": "enqueue", "args": {"value": "D"}},
            {"action": "dequeue", "args": {}},
            {"action": "dequeue", "args": {}},
            {"action": "dequeue", "args": {}},
            {"action": "peek_front", "args": {}},
            {"action": "reset", "args": {}},
            {"action": "dequeue", "args": {}},
        ],
    ), (
        "queue-scripted-empty",
        2,
        [],
        [],
        [
            {"action": "dequeue", "args": {}},
            {"action": "peek_front", "args": {}},
            {"action": "enqueue", "args": {"value": "X"}},
            {"action": "enqueue", "args": {"value": "Y"}},
            {"action": "enqueue", "args": {"value": "Z"}},
            {"action": "dequeue", "args": {}},
            {"action": "dequeue", "args": {}},
            {"action": "dequeue", "args": {}},
        ],
    )]
    for index in range(RANDOM_CASES):
        capacity = rng.randint(1, 6)
        in_size = rng.randint(0, capacity)
        out_size = rng.randint(0, capacity - in_size)
        initial_in = [f"i{j}" for j in range(in_size)]
        initial_out = [f"o{j}" for j in range(out_size)]
        actions = []
        for step in range(22):
            roll = rng.random()
            value = f"q{step}"
            if roll < 0.42:
                actions.append({"action": "enqueue", "args": {"value": value}})
            elif roll < 0.68:
                actions.append({"action": "dequeue", "args": {}})
            elif roll < 0.86:
                actions.append({"action": "peek_front", "args": {}})
            elif roll < 0.94:
                actions.append({"action": "enqueue", "args": {"value": value}})
            else:
                actions.append({"action": "reset", "args": {}})
        cases.append((f"queue-rand-{index:02d}", capacity, initial_in, initial_out, actions))
    return cases


def _sorting_cases(algorithm):
    rng = random.Random(SEED_SORTING)
    cases = [
        (f"{algorithm}-scripted-single", algorithm, [5], ["solo"],
         _sorting_plan(algorithm, [5], ["solo"], include_reset=True)),
        (f"{algorithm}-scripted-stability", algorithm, [2, 2, 1], ["a", "b", "c"],
         _sorting_plan(algorithm, [2, 2, 1], ["a", "b", "c"], include_reset=False)),
    ]
    for index in range(RANDOM_CASES):
        size = rng.randint(2, 8)
        key_max = rng.choice([1, 2, 3, 4, 6])
        keys = [rng.randint(0, key_max) for _ in range(size)]
        labels = [f"r{j}" for j in range(size)]
        include_reset = index % 3 == 0
        actions = _sorting_plan(algorithm, keys, labels, include_reset=include_reset)
        cases.append((f"{algorithm}-rand-{index:02d}", algorithm, keys, labels, actions))
    return cases


def _hash_cases():
    rng = random.Random(SEED_HASH)
    cases = [(
        "hash-scripted-full-reuse",
        3,
        [
            {"action": "insert", "args": {"key": 0, "value": "v0"}},
            {"action": "insert", "args": {"key": 1, "value": "v1"}},
            {"action": "insert", "args": {"key": 2, "value": "v2"}},
            {"action": "insert", "args": {"key": 3, "value": "v3"}},
            {"action": "delete", "args": {"key": 1}},
            {"action": "insert", "args": {"key": 3, "value": "v3b"}},
            {"action": "find", "args": {"key": 1}},
            {"action": "delete", "args": {"key": 3}},
            {"action": "insert", "args": {"key": 4, "value": "v4"}},
            {"action": "find", "args": {"key": 0}},
            {"action": "find", "args": {"key": 4}},
            {"action": "reset", "args": {}},
            {"action": "find", "args": {"key": 0}},
        ],
    ), (
        "hash-scripted-capacity-one",
        1,
        [
            {"action": "insert", "args": {"key": 0, "value": "v0"}},
            {"action": "insert", "args": {"key": 1, "value": "v1"}},
            {"action": "delete", "args": {"key": 0}},
            {"action": "insert", "args": {"key": 2, "value": "v2"}},
            {"action": "find", "args": {"key": 0}},
            {"action": "find", "args": {"key": 2}},
            {"action": "reset", "args": {}},
        ],
    )]
    for index in range(RANDOM_CASES):
        capacity = rng.randint(1, 7)
        actions = []
        if capacity == 1:
            actions.extend([
                {"action": "insert", "args": {"key": 0, "value": "v0"}},
                {"action": "insert", "args": {"key": 1, "value": "v1"}},
                {"action": "delete", "args": {"key": 0}},
                {"action": "find", "args": {"key": 1}},
                {"action": "insert", "args": {"key": 2, "value": "v2"}},
                {"action": "find", "args": {"key": 2}},
            ])
        else:
            actions.extend([
                {"action": "insert", "args": {"key": 0, "value": "v0"}},
                {"action": "insert", "args": {"key": capacity, "value": "v1"}},
                {"action": "delete", "args": {"key": 0}},
                {"action": "find", "args": {"key": capacity}},
                {"action": "insert", "args": {"key": 2 * capacity, "value": "v2"}},
                {"action": "find", "args": {"key": capacity}},
                {"action": "find", "args": {"key": 2 * capacity}},
            ])
        key_pool = [0, capacity, 2 * capacity, 1, capacity + 1, rng.randint(0, 15)]
        for step in range(14):
            op = rng.choices(
                ["insert", "find", "delete", "reset"], weights=[45, 25, 25, 5],
            )[0]
            key = rng.choice(key_pool)
            if op == "insert":
                actions.append({
                    "action": "insert",
                    "args": {"key": key, "value": f"x{step}"},
                })
            elif op in ("find", "delete"):
                actions.append({"action": op, "args": {"key": key}})
            else:
                actions.append({"action": "reset", "args": {}})
        cases.append((f"hash-rand-{index:02d}", capacity, actions))
    return cases


def _graph_cases():
    rng = random.Random(SEED_GRAPH)
    scripted = [
        ("graph-scripted-single-bfs", {"A": []}, "bfs", False, "A"),
        ("graph-scripted-single-dfs", {"A": []}, "dfs", False, "A"),
        (
            "graph-scripted-classic-bfs",
            {
                "A": ["B", "C"], "B": ["A", "D"], "C": ["A", "D", "E"],
                "D": ["B", "C", "F"], "E": ["C"], "F": ["D"],
            },
            "bfs", False, "A",
        ),
        (
            "graph-scripted-classic-dfs",
            {
                "A": ["B", "C"], "B": ["A", "D"], "C": ["A", "D", "E"],
                "D": ["B", "C", "F"], "E": ["C"], "F": ["D"],
            },
            "dfs", False, "A",
        ),
        (
            "graph-scripted-directed-bfs",
            {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": ["E"], "E": []},
            "bfs", True, "A",
        ),
        (
            "graph-scripted-directed-dfs",
            {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": ["E"], "E": []},
            "dfs", True, "A",
        ),
        (
            "graph-scripted-multicomponent",
            {"A": ["B"], "B": ["A"], "C": ["D"], "D": ["C"]},
            "bfs", False, "A",
        ),
    ]
    cases = []
    for index, (label, adjacency, traversal, directed, start) in enumerate(scripted):
        actions = _graph_plan(adjacency, traversal, directed, start,
                              include_reset=(index % 2 == 0))
        cases.append((label, adjacency, traversal, directed, start, actions))
    for index in range(RANDOM_CASES):
        size = 1 if index == 0 else rng.randint(2, 7)
        vertices = [chr(ord("A") + offset) for offset in range(size)]
        directed = index % 2 == 1
        traversal = "bfs" if (index // 2) % 2 == 0 else "dfs"
        adjacency = {vertex: set() for vertex in vertices}

        def connect(source, target):
            if source == target:
                return
            adjacency[source].add(target)
            if not directed:
                adjacency[target].add(source)

        if size > 1:
            if index % 5 == 0:
                middle = size // 2
                connect(vertices[0], vertices[1])
                connect(vertices[middle], vertices[min(middle + 1, size - 1)])
                for left in range(middle):
                    for right in range(left + 1, middle):
                        if rng.random() < 0.35:
                            connect(vertices[left], vertices[right])
                for left in range(middle, size):
                    for right in range(left + 1, size):
                        if rng.random() < 0.35:
                            connect(vertices[left], vertices[right])
            else:
                for left in range(size):
                    for right in range(left + 1, size):
                        if rng.random() < 0.35:
                            connect(vertices[left], vertices[right])
        adjacency = {
            vertex: sorted(adjacency[vertex]) for vertex in vertices
        }
        start = rng.choice(vertices)
        actions = _graph_plan(adjacency, traversal, directed, start,
                              include_reset=(index % 3 == 0))
        cases.append((
            f"graph-rand-{index:02d}-{traversal}-{'directed' if directed else 'undirected'}",
            adjacency, traversal, directed, start, actions,
        ))
    return cases


_RING_CASES = _ring_cases()
_SHARED_CASES = _shared_cases()
_QUEUE_CASES = _queue_cases()
_SORTING_CASES = {algorithm: _sorting_cases(algorithm) for algorithm in ("insertion", "selection")}
_HASH_CASES = _hash_cases()
_GRAPH_CASES = _graph_cases()


# ---------------------------------------------------------------------------
# 各类独立交叉验证测试
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("case_id", "capacity", "initial_items", "actions"),
    _RING_CASES,
    ids=[case[0] for case in _RING_CASES],
)
def test_ring_independent_oracle_matches_production(case_id, capacity, initial_items, actions):
    label = f"{case_id} capacity={capacity} initial={initial_items}"
    spec = _ring_spec(capacity, initial_items)
    oracle = _RingOracle(capacity, initial_items)
    trace = _compare_with_oracle(label, spec, actions, oracle)
    for step in trace["steps"]:
        state = step["state"]
        assert state["size"] == state["count"] == len(state["items"])
        assert len(state["items"]) <= capacity
        assert len(state["slots"]) == capacity
        assert state["tail"] == (state["head"] + state["count"]) % capacity
        reconstructed = [
            state["slots"][(state["head"] + offset) % capacity]
            for offset in range(state["count"])
        ]
        assert reconstructed == state["items"]


@pytest.mark.parametrize(
    ("case_id", "capacity", "initial_a", "initial_b", "actions"),
    _SHARED_CASES,
    ids=[case[0] for case in _SHARED_CASES],
)
def test_shared_stack_independent_oracle_matches_production(
    case_id, capacity, initial_a, initial_b, actions,
):
    label = f"{case_id} capacity={capacity} a={initial_a} b={initial_b}"
    spec = _shared_spec(capacity, initial_a, initial_b)
    oracle = _SharedOracle(capacity, initial_a, initial_b)
    trace = _compare_with_oracle(label, spec, actions, oracle)
    for step in trace["steps"]:
        state = step["state"]
        assert state["count"] == state["size_a"] + state["size_b"] <= capacity
        expected_slots = (
            state["stack_a"] + [None] * (capacity - state["count"])
            + list(reversed(state["stack_b"]))
        )
        assert state["slots"] == expected_slots
        assert state["top_a"] == state["size_a"] - 1
        assert state["top_b"] == capacity - state["size_b"]


@pytest.mark.parametrize(
    ("case_id", "capacity", "initial_in", "initial_out", "actions"),
    _QUEUE_CASES,
    ids=[case[0] for case in _QUEUE_CASES],
)
def test_queue_adapter_independent_oracle_matches_production(
    case_id, capacity, initial_in, initial_out, actions,
):
    label = f"{case_id} capacity={capacity} in={initial_in} out={initial_out}"
    spec = _queue_spec(capacity, initial_in, initial_out)
    oracle = _QueueOracle(capacity, initial_in, initial_out)
    trace = _compare_with_oracle(label, spec, actions, oracle)
    logical = deque(list(reversed(initial_out)) + list(initial_in))
    for step in trace["steps"]:
        state = step["state"]
        action = step["action"]
        if action == "reset":
            logical = deque(list(reversed(initial_out)) + list(initial_in))
        elif action == "enqueue" and step["accepted"]:
            logical.append(step["args"]["value"])
        elif action == "dequeue" and step["accepted"]:
            assert step["state"]["last_result"] == logical.popleft()
        elif action == "peek_front" and step["accepted"]:
            assert step["state"]["last_result"] == logical[0]
        assert state["items"] == list(logical)
        assert state["size"] == state["in_size"] + state["out_size"] <= capacity
        assert state["items"] == list(reversed(state["out_stack"])) + state["in_stack"]


@pytest.mark.parametrize(
    ("case_id", "algorithm", "keys", "labels", "actions"),
    _SORTING_CASES["insertion"],
    ids=[case[0] for case in _SORTING_CASES["insertion"]],
)
def test_sorting_insertion_independent_oracle_matches_production(
    case_id, algorithm, keys, labels, actions,
):
    _run_sorting_case(case_id, algorithm, keys, labels, actions)


@pytest.mark.parametrize(
    ("case_id", "algorithm", "keys", "labels", "actions"),
    _SORTING_CASES["selection"],
    ids=[case[0] for case in _SORTING_CASES["selection"]],
)
def test_sorting_selection_independent_oracle_matches_production(
    case_id, algorithm, keys, labels, actions,
):
    _run_sorting_case(case_id, algorithm, keys, labels, actions)


def _run_sorting_case(case_id, algorithm, keys, labels, actions):
    label = f"{case_id} keys={keys} labels={labels}"
    spec = _sorting_spec(algorithm, keys, labels)
    oracle = _SortingOracle(algorithm, keys, labels)
    trace = _compare_with_oracle(label, spec, actions, oracle)

    initial_pairs = list(zip(keys, labels))
    initial_counter = Counter(initial_pairs)
    sorted_keys = sorted(keys)
    stable_pairs = sorted(initial_pairs, key=lambda pair: pair[0])
    previous_compare = 0
    previous_swap = 0
    for step in trace["steps"]:
        state = step["state"]
        pairs = list(zip(state["keys"], state["labels"]))
        assert len(state["keys"]) == len(state["labels"]) == state["size"] == len(keys)
        assert Counter(pairs) == initial_counter
        expected_sorted = all(
            state["keys"][index - 1] <= state["keys"][index]
            for index in range(1, len(state["keys"]))
        )
        assert state["is_sorted"] is expected_sorted
        if step["action"] == "reset":
            previous_compare = state["compare_count"]
            previous_swap = state["swap_count"]
        else:
            assert state["compare_count"] >= previous_compare
            assert state["swap_count"] >= previous_swap
            previous_compare = state["compare_count"]
            previous_swap = state["swap_count"]
        if state["done"]:
            assert state["keys"] == sorted_keys
            if algorithm == "insertion":
                assert pairs == stable_pairs
    if case_id.endswith("scripted-stability"):
        done_states = [step["state"] for step in trace["steps"] if step["state"]["done"]]
        assert done_states
        final_pairs = list(zip(done_states[-1]["keys"], done_states[-1]["labels"]))
        if algorithm == "insertion":
            assert final_pairs == stable_pairs
        else:
            assert final_pairs != stable_pairs


@pytest.mark.parametrize(
    ("case_id", "capacity", "actions"),
    _HASH_CASES,
    ids=[case[0] for case in _HASH_CASES],
)
def test_hash_table_independent_oracle_matches_production(case_id, capacity, actions):
    label = f"{case_id} capacity={capacity}"
    spec = _hash_spec(capacity)
    oracle = _HashOracle(capacity)
    trace = _compare_with_oracle(label, spec, actions, oracle)
    for step in trace["steps"]:
        state = step["state"]
        states = state["states"]
        assert len(states) == capacity
        occupied = sum(1 for slot in states if slot == "occupied")
        tombstones = sum(1 for slot in states if slot == "tombstone")
        assert occupied == state["size"]
        assert tombstones == state["tombstone_count"]
        present_keys = [
            state["keys"][index] for index in range(capacity)
            if states[index] == "occupied"
        ]
        assert len(present_keys) == len(set(present_keys))
        for index in range(capacity):
            if states[index] == "empty" or states[index] == "tombstone":
                assert state["keys"][index] is None
                assert state["values"][index] is None
        for index in range(capacity):
            if states[index] != "occupied":
                continue
            key = state["keys"][index]
            probe = key % capacity
            found = False
            for _ in range(capacity):
                if states[probe] == "empty":
                    break
                if states[probe] == "occupied" and state["keys"][probe] == key:
                    found = True
                    break
                probe = (probe + 1) % capacity
            assert found


@pytest.mark.parametrize(
    ("case_id", "adjacency", "traversal", "directed", "start", "actions"),
    _GRAPH_CASES,
    ids=[case[0] for case in _GRAPH_CASES],
)
def test_graph_independent_oracle_matches_production(
    case_id, adjacency, traversal, directed, start, actions,
):
    label = f"{case_id} traversal={traversal} directed={directed} start={start}"
    spec = _graph_spec(adjacency, traversal, directed, start)
    oracle = _GraphOracle(adjacency, traversal, directed, start)
    trace = _compare_with_oracle(label, spec, actions, oracle)
    for step in trace["steps"]:
        state = step["state"]
        assert state["step_count"] == len(state["visited"])
        assert state["done"] is (len(state["frontier"]) == 0)
        assert not (set(state["frontier"]) & set(state["visited"]))
        assert len(state["visited"]) == len(set(state["visited"]))
        assert len(state["frontier"]) == len(set(state["frontier"]))
        for vertex in state["frontier"]:
            assert vertex in state["adjacency"]
        for vertex in state["visited"]:
            assert vertex in state["adjacency"]


def test_generators_cover_at_least_20_fixed_seed_inputs():
    counts = {
        "ring": len(_RING_CASES),
        "shared": len(_SHARED_CASES),
        "queue": len(_QUEUE_CASES),
        "sorting_insertion": len(_SORTING_CASES["insertion"]),
        "sorting_selection": len(_SORTING_CASES["selection"]),
        "hash": len(_HASH_CASES),
        "graph": len(_GRAPH_CASES),
    }
    assert all(count >= 20 for count in counts.values()), counts
    assert _ring_cases() == _RING_CASES
    assert _shared_cases() == _SHARED_CASES
    assert _queue_cases() == _QUEUE_CASES
    assert _sorting_cases("insertion") == _SORTING_CASES["insertion"]
    assert _sorting_cases("selection") == _SORTING_CASES["selection"]
    assert _hash_cases() == _HASH_CASES
    assert _graph_cases() == _GRAPH_CASES

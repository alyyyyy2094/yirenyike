"""W14 语义轨迹篡改与拒绝边界离线验证。

以 7 个扩展主题的合法合成轨迹（含接受、拒绝、复位与复位后步骤）为基础，在内存中
执行单点变异。覆盖 ring、multi_stack、sorting、hash_table、graph 五个语义族，以及
初态、步骤状态、终态、复位后状态和拒绝操作后的状态；区分共享契约拒绝、完整状态
比较拒绝、专用不变量拒绝与统一回放拒绝。不修改生产代码、夹具、清单或文档。
"""
from copy import deepcopy
from dataclasses import dataclass
import json

import pytest

from app.services import visual_teaching_spec as teaching
from app.services import visual_w14_contracts as contracts
from tools.visual_w14_extension import _load_topics

TOPIC_IDS = (
    "circular_queue",
    "shared_stack",
    "two_stack_queue",
    "sorting_stability",
    "hash_table_tombstone",
    "graph_bfs",
    "graph_dfs",
)
FAMILY_TOPICS = {
    "ring": ("circular_queue",),
    "multi_stack": ("shared_stack", "two_stack_queue"),
    "sorting": ("sorting_stability",),
    "hash_table": ("hash_table_tombstone",),
    "graph": ("graph_bfs", "graph_dfs"),
}
MUTATION_CATEGORIES = (
    "missing_field",
    "wrong_type",
    "bool_as_int",
    "null_value",
    "counter_regression",
    "order_scramble",
    "duplicate_elements",
    "inconsistent_state",
)
REQUIRED_LOCATIONS = frozenset({
    "initial", "rejected", "reset", "post_reset", "terminal",
})

_TOPIC_CACHE: dict | None = None
_TRACE_CACHE: dict = {}


def _topic(topic_id: str) -> dict:
    global _TOPIC_CACHE
    if _TOPIC_CACHE is None:
        _TOPIC_CACHE = _load_topics()[1]
    return _TOPIC_CACHE[topic_id]


def _spec(topic_id: str) -> dict:
    return _topic(topic_id)["spec"]


def _actions(topic_id: str) -> list[dict]:
    if topic_id == "circular_queue":
        return [
            {"action": "push_rear", "args": {"value": 3}},   # 1 入队后满
            {"action": "push_rear", "args": {"value": 4}},   # 2 满拒绝
            {"action": "pop_front", "args": {}},             # 3
            {"action": "pop_front", "args": {}},             # 4
            {"action": "pop_front", "args": {}},             # 5 清空
            {"action": "pop_front", "args": {}},             # 6 空拒绝
            {"action": "reset", "args": {}},                 # 7 复位
            {"action": "push_rear", "args": {"value": 4}},   # 8 复位后入队
            {"action": "pop_front", "args": {}},             # 9 终态
        ]
    if topic_id == "shared_stack":
        return [
            {"action": "push_a", "args": {"value": "C"}},    # 1
            {"action": "push_b", "args": {"value": "D"}},    # 2 双栈共享四槽满
            {"action": "push_a", "args": {"value": "E"}},    # 3 满拒绝
            {"action": "pop_a", "args": {}},                 # 4
            {"action": "pop_a", "args": {}},                 # 5 清空 A 栈
            {"action": "pop_a", "args": {}},                 # 6 空拒绝
            {"action": "reset", "args": {}},                 # 7 复位
            {"action": "push_b", "args": {"value": "E"}},    # 8 复位后入队
        ]
    if topic_id == "two_stack_queue":
        return [
            {"action": "enqueue", "args": {"value": "C"}},   # 1
            {"action": "dequeue", "args": {}},               # 2 倒换并出队
            {"action": "enqueue", "args": {"value": "D"}},   # 3
            {"action": "enqueue", "args": {"value": "E"}},   # 4 满
            {"action": "enqueue", "args": {"value": "F"}},   # 5 满拒绝
            {"action": "dequeue", "args": {}},               # 6
            {"action": "dequeue", "args": {}},               # 7
            {"action": "dequeue", "args": {}},               # 8
            {"action": "dequeue", "args": {}},               # 9 清空
            {"action": "dequeue", "args": {}},               # 10 空拒绝
            {"action": "reset", "args": {}},                 # 11 复位
            {"action": "peek_front", "args": {}},            # 12 复位后倒换
        ]
    if topic_id == "sorting_stability":
        return (
            [{"action": "advance", "args": {}} for _ in range(3)]  # 1-3 排序完成
            + [{"action": "advance", "args": {}}]                  # 4 完成后拒绝
            + [{"action": "reset", "args": {}}]                    # 5 复位
            + [{"action": "advance", "args": {}} for _ in range(3)]  # 6-8 再次完成
            + [{"action": "advance", "args": {}}]                  # 9 终态拒绝
        )
    if topic_id == "hash_table_tombstone":
        return [
            {"action": "insert", "args": {"key": 1, "value": "a"}},    # 1
            {"action": "insert", "args": {"key": 6, "value": "b"}},    # 2 探测冲突
            {"action": "find", "args": {"key": 6}},                    # 3
            {"action": "delete", "args": {"key": 1}},                  # 4 墓碑
            {"action": "find", "args": {"key": 1}},                    # 5 未找到拒绝
            {"action": "insert", "args": {"key": 11, "value": "c"}},   # 6 复用墓碑
            {"action": "insert", "args": {"key": 1, "value": "d"}},    # 7
            {"action": "insert", "args": {"key": 4, "value": "e"}},    # 8
            {"action": "insert", "args": {"key": 5, "value": "f"}},    # 9 满表
            {"action": "insert", "args": {"key": 10, "value": "g"}},   # 10 满拒绝
            {"action": "reset", "args": {}},                           # 11 复位后
            {"action": "insert", "args": {"key": 2, "value": "z"}},    # 12 终态
        ]
    if topic_id in ("graph_bfs", "graph_dfs"):
        return (
            [{"action": "advance", "args": {}} for _ in range(6)]  # 1-6 遍历完成
            + [{"action": "advance", "args": {}}]                  # 7 完成后拒绝
            + [{"action": "reset", "args": {}}]                    # 8 复位
            + [{"action": "advance", "args": {}} for _ in range(6)]  # 9-14 再次完成
            + [{"action": "advance", "args": {}}]                  # 15 终态拒绝
        )
    raise AssertionError(topic_id)


def _base(topic_id: str) -> dict:
    if topic_id not in _TRACE_CACHE:
        _TRACE_CACHE[topic_id] = teaching.evaluate_teaching_spec(
            _spec(topic_id), _actions(topic_id))
    return _TRACE_CACHE[topic_id]


def _serialized(value: dict) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=True)


def _location(trace: dict, location: str) -> tuple[dict, int | None]:
    steps = trace["steps"]
    if location == "initial":
        return trace["initial_state"], None
    if location == "terminal":
        return trace["terminal_state"], None
    if location == "rejected":
        index = next(i for i, step in enumerate(steps) if not step["accepted"])
    elif location == "reset":
        index = next(i for i, step in enumerate(steps) if step["action"] == "reset")
    elif location == "post_reset":
        reset_index = next(i for i, step in enumerate(steps) if step["action"] == "reset")
        index = reset_index + 1
        assert index < len(steps)
    elif location.startswith("step:"):
        index = int(location.split(":", 1)[1])
        assert 0 <= index < len(steps)
    else:
        raise AssertionError(location)
    return steps[index]["state"], index


def _previous_state(trace: dict, location: str, step_index: int | None) -> dict:
    if location == "initial":
        return trace["initial_state"]
    if step_index is not None:
        return trace["initial_state"] if step_index == 0 else trace["steps"][step_index - 1]["state"]
    return trace["steps"][-1]["state"] if trace["steps"] else trace["initial_state"]


def _apply_op(state: dict, op: tuple, trace: dict, step_index: int | None, location: str) -> None:
    name = op[0]
    if name == "del":
        field = op[1]
        assert field in state
        del state[field]
    elif name == "set":
        field, value = op[1], deepcopy(op[2])
        assert field in state
        state[field] = value
    elif name == "set_index":
        field, index, value = op[1], op[2], deepcopy(op[3])
        assert field in state
        state[field][index] = value
    elif name == "reverse":
        field = op[1]
        assert field in state
        state[field] = list(reversed(state[field]))
    elif name == "swap_list":
        field, left, right = op[1], op[2], op[3]
        assert field in state
        state[field][left], state[field][right] = state[field][right], state[field][left]
    elif name == "append_copy":
        field, index = op[1], op[2]
        assert field in state
        state[field].append(deepcopy(state[field][index]))
    elif name == "copy_item":
        field, source, target = op[1], op[2], op[3]
        assert field in state
        state[field][target] = deepcopy(state[field][source])
    elif name == "nested_reverse":
        field, key = op[1], op[2]
        assert field in state
        state[field][key] = list(reversed(state[field][key]))
    elif name == "regress_counter":
        field = op[1]
        previous = _previous_state(trace, location, step_index)
        before = previous.get(field)
        if type(before) is not int:
            before = state.get(field) if type(state.get(field)) is int else 0
        assert type(state.get(field)) is int
        state[field] = before - 1
    else:
        raise AssertionError(op)


def _sync_observables(trace: dict, step_index: int | None) -> None:
    if step_index is None:
        return
    step = trace["steps"][step_index]
    observables = step["observables"]
    state = step["state"]
    for key in list(observables):
        if key in state:
            observables[key] = deepcopy(state[key])
        else:
            del observables[key]


def _mutate_trace(topic_id: str, location: str, op: tuple) -> dict:
    mutated = deepcopy(_base(topic_id))
    state, step_index = _location(mutated, location)
    _apply_op(state, op, mutated, step_index, location)
    _sync_observables(mutated, step_index)
    return mutated


def _failed_codes(spec: dict, trace: dict) -> set[str]:
    return {
        row["code"]
        for row in teaching.independent_property_checks(spec, trace)
        if not row["holds"]
    }


def _replay_rule_for(spec: dict):
    family = teaching._family_of(spec)
    engine = teaching._engine_for(spec, family)
    binding = teaching._FAMILIES[family]
    replay = binding.replay
    return replay(engine) if callable(replay) else replay


def _replay_codes(spec: dict) -> set[str]:
    rule = _replay_rule_for(spec)
    codes = {rule.code}
    if rule.counter_code:
        codes.add(rule.counter_code)
    return codes


def _invariant_codes(spec: dict) -> set[str]:
    family = teaching._family_of(spec)
    engine = teaching._engine_for(spec, family)
    if family == teaching.FAMILY_LINEAR:
        codes = {"linear_size_matches_items", "linear_capacity_respected",
                 "linear_reset_restores_initial"}
        if engine.ring_mode:
            codes.add("ring_state_consistent")
        return codes
    if family == teaching.FAMILY_MULTI_STACK:
        if engine.mode == "shared":
            codes = {"multi_stack_slots_consistent", "multi_stack_capacity_respected"}
        else:
            codes = {"queue_adapter_stacks_consistent", "queue_adapter_capacity_respected"}
        codes.add("multi_stack_reset_restores_initial")
        return codes
    if family == teaching.FAMILY_SORTING:
        codes = {
            "sorting_keys_labels_aligned",
            "sorting_records_preserved",
            "sorting_is_sorted_matches_keys",
            "sorting_done_means_sorted",
            "sorting_counts_valid",
            "sorting_reset_restores_initial",
        }
        if engine.algorithm == "insertion":
            codes.add("sorting_stable_preserves_equal_order")
        return codes
    if family == teaching.FAMILY_HASH_TABLE:
        return {
            "hash_slots_valid",
            "hash_size_tombstones_consistent",
            "hash_occupied_keys_unique",
            "hash_present_keys_findable",
            "hash_probes_valid",
            "hash_reset_restores_initial",
        }
    if family == teaching.FAMILY_GRAPH:
        return {
            "graph_adjacency_valid",
            "graph_frontier_visited_disjoint",
            "graph_visited_count_matches_step",
            "graph_done_means_no_frontier",
            "graph_visited_order_connected",
            "graph_frontier_reachable",
            "graph_reset_restores_initial",
        }
    raise AssertionError(family)


STATE_COMPARE_CODES = frozenset({
    "initial_state_matches_expected",
    "step_state_matches_expected",
    "terminal_state_matches_expected",
})
STRUCTURE_CODES = frozenset({
    "trace_structure_valid",
    "trace_step_structure_valid",
    "trace_action_declared",
    "trace_action_valid",
})


def _classify(spec: dict, trace: dict) -> tuple[set[str], set[str]]:
    layers: set[str] = set()
    try:
        contracts.validate_semantic_trace(trace, spec)
    except ValueError:
        layers.add("shared_contract")
    failed = _failed_codes(spec, trace)
    invariants = _invariant_codes(spec)
    replay = _replay_codes(spec)
    if failed & STATE_COMPARE_CODES:
        layers.add("full_state_compare")
    if failed & invariants:
        layers.add("specialized_invariant")
    if failed & replay:
        layers.add("unified_replay")
    if failed & STRUCTURE_CODES:
        layers.add("trace_structure")
    if failed - (STATE_COMPARE_CODES | invariants | replay | STRUCTURE_CODES):
        layers.add("other")
    return layers, failed


@dataclass(frozen=True)
class Mutation:
    case_id: str
    family: str
    topic_id: str
    location: str
    category: str
    op: tuple


MUTATION_CASES = (
    # ring：循环队列 ring 存储模式
    Mutation("ring_missing_initial_count", "ring", "circular_queue", "initial", "missing_field", ("del", "count")),
    Mutation("ring_missing_rejected_slots", "ring", "circular_queue", "rejected", "missing_field", ("del", "slots")),
    Mutation("ring_missing_reset_head", "ring", "circular_queue", "reset", "missing_field", ("del", "head")),
    Mutation("ring_wrong_initial_items_str", "ring", "circular_queue", "initial", "wrong_type", ("set", "items", "12")),
    Mutation("ring_wrong_post_reset_slots_dict", "ring", "circular_queue", "post_reset", "wrong_type", ("set", "slots", {"0": 1})),
    Mutation("ring_wrong_terminal_tail_str", "ring", "circular_queue", "terminal", "wrong_type", ("set", "tail", "0")),
    Mutation("ring_bool_initial_head_true", "ring", "circular_queue", "initial", "bool_as_int", ("set", "head", True)),
    Mutation("ring_bool_step_count_true", "ring", "circular_queue", "step:3", "bool_as_int", ("set", "count", True)),
    Mutation("ring_bool_terminal_tail_false", "ring", "circular_queue", "terminal", "bool_as_int", ("set", "tail", False)),
    Mutation("ring_null_initial_slots", "ring", "circular_queue", "initial", "null_value", ("set", "slots", None)),
    Mutation("ring_null_step_items", "ring", "circular_queue", "step:2", "null_value", ("set", "items", None)),
    Mutation("ring_null_terminal_last_result", "ring", "circular_queue", "terminal", "null_value", ("set", "last_result", None)),
    Mutation("ring_counter_rejected_wrap", "ring", "circular_queue", "rejected", "counter_regression", ("regress_counter", "wrap_count")),
    Mutation("ring_counter_step_wrap", "ring", "circular_queue", "step:4", "counter_regression", ("regress_counter", "wrap_count")),
    Mutation("ring_counter_terminal_wrap", "ring", "circular_queue", "terminal", "counter_regression", ("regress_counter", "wrap_count")),
    Mutation("ring_order_initial_items", "ring", "circular_queue", "initial", "order_scramble", ("reverse", "items")),
    Mutation("ring_order_step_slots", "ring", "circular_queue", "step:0", "order_scramble", ("reverse", "slots")),
    Mutation("ring_order_terminal_items", "ring", "circular_queue", "terminal", "order_scramble", ("reverse", "items")),
    Mutation("ring_dup_initial_slots", "ring", "circular_queue", "initial", "duplicate_elements", ("append_copy", "slots", 0)),
    Mutation("ring_dup_step_items", "ring", "circular_queue", "step:2", "duplicate_elements", ("append_copy", "items", 0)),
    Mutation("ring_dup_reset_items", "ring", "circular_queue", "reset", "duplicate_elements", ("append_copy", "items", 0)),
    Mutation("ring_inconsistent_initial_tail", "ring", "circular_queue", "initial", "inconsistent_state", ("set", "tail", 0)),
    Mutation("ring_inconsistent_step_size", "ring", "circular_queue", "step:0", "inconsistent_state", ("set", "size", 2)),
    Mutation("ring_inconsistent_terminal_slots", "ring", "circular_queue", "terminal", "inconsistent_state", ("set_index", "slots", 2, None)),

    # multi_stack：共享栈与双栈队列适配器
    Mutation("mm_missing_shared_initial_size_b", "multi_stack", "shared_stack", "initial", "missing_field", ("del", "size_b")),
    Mutation("mm_missing_queue_rejected_out_stack", "multi_stack", "two_stack_queue", "rejected", "missing_field", ("del", "out_stack")),
    Mutation("mm_missing_shared_post_reset_top_b", "multi_stack", "shared_stack", "post_reset", "missing_field", ("del", "top_b")),
    Mutation("mm_wrong_shared_initial_stack_a_str", "multi_stack", "shared_stack", "initial", "wrong_type", ("set", "stack_a", "A")),
    Mutation("mm_wrong_queue_step_out_stack_dict", "multi_stack", "two_stack_queue", "step:1", "wrong_type", ("set", "out_stack", {"0": "C"})),
    Mutation("mm_wrong_shared_terminal_slots_int", "multi_stack", "shared_stack", "terminal", "wrong_type", ("set", "slots", 4)),
    Mutation("mm_bool_shared_initial_size_a_true", "multi_stack", "shared_stack", "initial", "bool_as_int", ("set", "size_a", True)),
    Mutation("mm_bool_queue_reset_transfer_false", "multi_stack", "two_stack_queue", "reset", "bool_as_int", ("set", "transfer_count", False)),
    Mutation("mm_bool_shared_step_top_a_false", "multi_stack", "shared_stack", "step:3", "bool_as_int", ("set", "top_a", False)),
    Mutation("mm_null_shared_initial_slots", "multi_stack", "shared_stack", "initial", "null_value", ("set", "slots", None)),
    Mutation("mm_null_queue_step_items", "multi_stack", "two_stack_queue", "step:0", "null_value", ("set", "items", None)),
    Mutation("mm_null_shared_step_last_result", "multi_stack", "shared_stack", "step:3", "null_value", ("set", "last_result", None)),
    Mutation("mm_counter_queue_step_transfer", "multi_stack", "two_stack_queue", "step:5", "counter_regression", ("regress_counter", "transfer_count")),
    Mutation("mm_counter_queue_rejected_transfer", "multi_stack", "two_stack_queue", "rejected", "counter_regression", ("regress_counter", "transfer_count")),
    Mutation("mm_counter_queue_terminal_transfer", "multi_stack", "two_stack_queue", "terminal", "counter_regression", ("regress_counter", "transfer_count")),
    Mutation("mm_order_shared_initial_slots", "multi_stack", "shared_stack", "initial", "order_scramble", ("reverse", "slots")),
    Mutation("mm_order_queue_step_out_stack", "multi_stack", "two_stack_queue", "step:1", "order_scramble", ("reverse", "out_stack")),
    Mutation("mm_order_shared_rejected_stack_b", "multi_stack", "shared_stack", "rejected", "order_scramble", ("reverse", "stack_b")),
    Mutation("mm_dup_shared_initial_stack_a", "multi_stack", "shared_stack", "initial", "duplicate_elements", ("append_copy", "stack_a", 0)),
    Mutation("mm_dup_queue_step_in_stack", "multi_stack", "two_stack_queue", "step:0", "duplicate_elements", ("append_copy", "in_stack", 0)),
    Mutation("mm_dup_shared_reset_stack_a", "multi_stack", "shared_stack", "reset", "duplicate_elements", ("append_copy", "stack_a", 0)),
    Mutation("mm_inconsistent_shared_initial_top_b", "multi_stack", "shared_stack", "initial", "inconsistent_state", ("set", "top_b", 2)),
    Mutation("mm_inconsistent_queue_step_in_size", "multi_stack", "two_stack_queue", "step:2", "inconsistent_state", ("set", "in_size", 2)),
    Mutation("mm_inconsistent_shared_post_reset_top_a", "multi_stack", "shared_stack", "post_reset", "inconsistent_state", ("set", "top_a", 1)),

    # sorting：选择排序稳定性反例
    Mutation("sorting_missing_initial_labels", "sorting", "sorting_stability", "initial", "missing_field", ("del", "labels")),
    Mutation("sorting_missing_step_is_sorted", "sorting", "sorting_stability", "step:0", "missing_field", ("del", "is_sorted")),
    Mutation("sorting_missing_reset_algorithm", "sorting", "sorting_stability", "reset", "missing_field", ("del", "algorithm")),
    Mutation("sorting_wrong_initial_keys_str", "sorting", "sorting_stability", "initial", "wrong_type", ("set", "keys", "221")),
    Mutation("sorting_wrong_step_cursor_str", "sorting", "sorting_stability", "step:0", "wrong_type", ("set", "cursor", "2")),
    Mutation("sorting_wrong_post_reset_done_str", "sorting", "sorting_stability", "post_reset", "wrong_type", ("set", "done", "true")),
    Mutation("sorting_bool_initial_pass_index_false", "sorting", "sorting_stability", "initial", "bool_as_int", ("set", "pass_index", False)),
    Mutation("sorting_bool_step_swap_true", "sorting", "sorting_stability", "step:2", "bool_as_int", ("set", "swap_count", True)),
    Mutation("sorting_bool_terminal_swap_true", "sorting", "sorting_stability", "terminal", "bool_as_int", ("set", "swap_count", True)),
    Mutation("sorting_null_initial_keys", "sorting", "sorting_stability", "initial", "null_value", ("set", "keys", None)),
    Mutation("sorting_null_step_last_action", "sorting", "sorting_stability", "step:0", "null_value", ("set", "last_action", None)),
    Mutation("sorting_null_reset_min_index", "sorting", "sorting_stability", "reset", "null_value", ("set", "min_index", None)),
    Mutation("sorting_counter_step_compare", "sorting", "sorting_stability", "step:1", "counter_regression", ("regress_counter", "compare_count")),
    Mutation("sorting_counter_step_swap", "sorting", "sorting_stability", "step:2", "counter_regression", ("regress_counter", "swap_count")),
    Mutation("sorting_counter_terminal_compare", "sorting", "sorting_stability", "terminal", "counter_regression", ("regress_counter", "compare_count")),
    Mutation("sorting_order_initial_labels", "sorting", "sorting_stability", "initial", "order_scramble", ("reverse", "labels")),
    Mutation("sorting_order_step_keys", "sorting", "sorting_stability", "step:1", "order_scramble", ("reverse", "keys")),
    Mutation("sorting_order_rejected_labels", "sorting", "sorting_stability", "rejected", "order_scramble", ("reverse", "labels")),
    Mutation("sorting_dup_initial_labels", "sorting", "sorting_stability", "initial", "duplicate_elements", ("append_copy", "labels", 0)),
    Mutation("sorting_dup_step_keys", "sorting", "sorting_stability", "step:1", "duplicate_elements", ("append_copy", "keys", 0)),
    Mutation("sorting_dup_reset_labels", "sorting", "sorting_stability", "reset", "duplicate_elements", ("copy_item", "labels", 0, 1)),
    Mutation("sorting_inconsistent_initial_is_sorted", "sorting", "sorting_stability", "initial", "inconsistent_state", ("set", "is_sorted", True)),
    Mutation("sorting_inconsistent_step_done_true", "sorting", "sorting_stability", "step:1", "inconsistent_state", ("set", "done", True)),
    Mutation("sorting_inconsistent_step_counts", "sorting", "sorting_stability", "step:2", "inconsistent_state", ("set", "swap_count", 5)),

    # hash_table：线性探测与墓碑复用
    Mutation("hash_missing_initial_states", "hash_table", "hash_table_tombstone", "initial", "missing_field", ("del", "states")),
    Mutation("hash_missing_step_probes", "hash_table", "hash_table_tombstone", "step:3", "missing_field", ("del", "probes")),
    Mutation("hash_missing_post_reset_last_action", "hash_table", "hash_table_tombstone", "post_reset", "missing_field", ("del", "last_action")),
    Mutation("hash_wrong_initial_keys_dict", "hash_table", "hash_table_tombstone", "initial", "wrong_type", ("set", "keys", {})),
    Mutation("hash_wrong_step_probes_str", "hash_table", "hash_table_tombstone", "step:1", "wrong_type", ("set", "probes", "12")),
    Mutation("hash_wrong_terminal_states_str", "hash_table", "hash_table_tombstone", "terminal", "wrong_type", ("set", "states", "empty")),
    Mutation("hash_bool_initial_size_false", "hash_table", "hash_table_tombstone", "initial", "bool_as_int", ("set", "size", False)),
    Mutation("hash_bool_step_tombstone_true", "hash_table", "hash_table_tombstone", "step:3", "bool_as_int", ("set", "tombstone_count", True)),
    Mutation("hash_bool_terminal_size_true", "hash_table", "hash_table_tombstone", "terminal", "bool_as_int", ("set", "size", True)),
    Mutation("hash_null_initial_capacity", "hash_table", "hash_table_tombstone", "initial", "null_value", ("set", "capacity", None)),
    Mutation("hash_null_rejected_last_action", "hash_table", "hash_table_tombstone", "rejected", "null_value", ("set", "last_action", None)),
    Mutation("hash_null_reset_states", "hash_table", "hash_table_tombstone", "reset", "null_value", ("set", "states", None)),
    Mutation("hash_counter_step_find_probe", "hash_table", "hash_table_tombstone", "step:2", "counter_regression", ("regress_counter", "probe_count")),
    Mutation("hash_counter_step_insert_probe", "hash_table", "hash_table_tombstone", "step:5", "counter_regression", ("regress_counter", "probe_count")),
    Mutation("hash_counter_terminal_probe", "hash_table", "hash_table_tombstone", "terminal", "counter_regression", ("regress_counter", "probe_count")),
    Mutation("hash_order_step_keys", "hash_table", "hash_table_tombstone", "step:1", "order_scramble", ("reverse", "keys")),
    Mutation("hash_order_step_probes", "hash_table", "hash_table_tombstone", "step:5", "order_scramble", ("reverse", "probes")),
    Mutation("hash_order_step_full_keys", "hash_table", "hash_table_tombstone", "step:8", "order_scramble", ("reverse", "keys")),
    Mutation("hash_dup_initial_keys", "hash_table", "hash_table_tombstone", "initial", "duplicate_elements", ("append_copy", "keys", 0)),
    Mutation("hash_dup_step_keys", "hash_table", "hash_table_tombstone", "step:1", "duplicate_elements", ("copy_item", "keys", 1, 2)),
    Mutation("hash_dup_step_probes", "hash_table", "hash_table_tombstone", "step:5", "duplicate_elements", ("append_copy", "probes", 0)),
    Mutation("hash_inconsistent_initial_size", "hash_table", "hash_table_tombstone", "initial", "inconsistent_state", ("set", "size", 1)),
    Mutation("hash_inconsistent_step_states_empty", "hash_table", "hash_table_tombstone", "step:3", "inconsistent_state", ("set_index", "states", 1, "empty")),
    Mutation("hash_inconsistent_step_unfindable", "hash_table", "hash_table_tombstone", "step:5", "inconsistent_state", ("set_index", "keys", 1, 0)),

    # graph：BFS 与 DFS 图遍历
    Mutation("graph_missing_initial_visited", "graph", "graph_bfs", "initial", "missing_field", ("del", "visited")),
    Mutation("graph_missing_dfs_step_frontier", "graph", "graph_dfs", "step:2", "missing_field", ("del", "frontier")),
    Mutation("graph_missing_reset_adjacency", "graph", "graph_bfs", "reset", "missing_field", ("del", "adjacency")),
    Mutation("graph_wrong_initial_frontier_str", "graph", "graph_bfs", "initial", "wrong_type", ("set", "frontier", "A")),
    Mutation("graph_wrong_dfs_step_visited_dict", "graph", "graph_dfs", "step:3", "wrong_type", ("set", "visited", {})),
    Mutation("graph_wrong_post_reset_visited_str", "graph", "graph_bfs", "post_reset", "wrong_type", ("set", "visited", "A")),
    Mutation("graph_bool_initial_step_count_false", "graph", "graph_bfs", "initial", "bool_as_int", ("set", "step_count", False)),
    Mutation("graph_bool_dfs_step_step_count_true", "graph", "graph_dfs", "step:2", "bool_as_int", ("set", "step_count", True)),
    Mutation("graph_bool_terminal_step_count_true", "graph", "graph_bfs", "terminal", "bool_as_int", ("set", "step_count", True)),
    Mutation("graph_null_initial_adjacency", "graph", "graph_bfs", "initial", "null_value", ("set", "adjacency", None)),
    Mutation("graph_null_dfs_step_visited", "graph", "graph_dfs", "step:2", "null_value", ("set", "visited", None)),
    Mutation("graph_null_terminal_frontier", "graph", "graph_bfs", "terminal", "null_value", ("set", "frontier", None)),
    Mutation("graph_counter_dfs_step_count", "graph", "graph_dfs", "step:2", "counter_regression", ("regress_counter", "step_count")),
    Mutation("graph_counter_rejected_step_count", "graph", "graph_bfs", "rejected", "counter_regression", ("regress_counter", "step_count")),
    Mutation("graph_counter_terminal_step_count", "graph", "graph_bfs", "terminal", "counter_regression", ("regress_counter", "step_count")),
    Mutation("graph_order_initial_adjacency_unsorted", "graph", "graph_bfs", "initial", "order_scramble", ("nested_reverse", "adjacency", "A")),
    Mutation("graph_order_step_frontier", "graph", "graph_bfs", "step:1", "order_scramble", ("reverse", "frontier")),
    Mutation("graph_order_dfs_step_visited", "graph", "graph_dfs", "step:3", "order_scramble", ("swap_list", "visited", 2, 3)),
    Mutation("graph_dup_initial_frontier", "graph", "graph_bfs", "initial", "duplicate_elements", ("append_copy", "frontier", 0)),
    Mutation("graph_dup_dfs_step_visited", "graph", "graph_dfs", "step:2", "duplicate_elements", ("append_copy", "visited", 0)),
    Mutation("graph_dup_reset_frontier", "graph", "graph_bfs", "reset", "duplicate_elements", ("append_copy", "frontier", 0)),
    Mutation("graph_inconsistent_initial_done_true", "graph", "graph_bfs", "initial", "inconsistent_state", ("set", "done", True)),
    Mutation("graph_inconsistent_dfs_step_intersect", "graph", "graph_dfs", "step:2", "inconsistent_state", ("set", "frontier", ["C", "D"])),
    Mutation("graph_inconsistent_terminal_done_false", "graph", "graph_bfs", "terminal", "inconsistent_state", ("set", "done", False)),
)


def test_mutation_table_balance_and_coverage():
    assert len(MUTATION_CASES) == 120
    assert len({case.case_id for case in MUTATION_CASES}) == len(MUTATION_CASES)
    for family in FAMILY_TOPICS:
        family_cases = [case for case in MUTATION_CASES if case.family == family]
        assert len(family_cases) >= 15
        for category in MUTATION_CATEGORIES:
            matched = [case for case in family_cases if case.category == category]
            assert len(matched) == 3, (family, category)
        locations = {case.location for case in family_cases}
        assert REQUIRED_LOCATIONS <= locations
        assert any(location.startswith("step:") for location in locations)
        topics = {case.topic_id for case in family_cases}
        assert topics == set(FAMILY_TOPICS[family])
    for category in MUTATION_CATEGORIES:
        assert sum(case.category == category for case in MUTATION_CASES) == 15


@pytest.mark.parametrize("case", MUTATION_CASES, ids=[case.case_id for case in MUTATION_CASES])
def test_state_single_point_mutation_is_rejected_by_semantic_layers(case: Mutation):
    spec = _spec(case.topic_id)
    original = _base(case.topic_id)
    mutated = _mutate_trace(case.topic_id, case.location, case.op)

    assert _serialized(mutated) != _serialized(original)
    contracts.validate_semantic_trace(mutated, spec)
    layers, failed = _classify(spec, mutated)
    assert "shared_contract" not in layers
    assert "trace_structure" not in layers
    assert "full_state_compare" in layers
    assert failed
    assert layers <= {"full_state_compare", "specialized_invariant", "unified_replay", "other"}


def test_shared_contract_does_not_catch_state_value_mutations():
    for case in MUTATION_CASES:
        spec = _spec(case.topic_id)
        mutated = _mutate_trace(case.topic_id, case.location, case.op)
        contracts.validate_semantic_trace(mutated, spec)
        assert _failed_codes(spec, mutated)


def test_legal_control_traces_are_not_rejected():
    for topic_id in TOPIC_IDS:
        spec = _spec(topic_id)
        trace = _base(topic_id)
        contracts.validate_semantic_trace(trace, spec)
        checks = teaching.independent_property_checks(spec, trace)
        assert all(row["holds"] for row in checks), (topic_id, [r for r in checks if not r["holds"]])
        accepted = [step["accepted"] for step in trace["steps"]]
        assert True in accepted and False in accepted
        assert any(step["action"] == "reset" for step in trace["steps"])
        assert trace["violations"]


def test_legal_extension_preflight_traces_are_not_rejected():
    _, extension_topics, _ = _load_topics()
    for topic_id, topic in extension_topics.items():
        trace = teaching.evaluate_teaching_spec(topic["spec"], topic["preflight_actions"])
        contracts.validate_semantic_trace(trace, topic["spec"])
        checks = teaching.independent_property_checks(topic["spec"], trace)
        assert all(row["holds"] for row in checks), (topic_id, [r for r in checks if not r["holds"]])


def test_legal_violations_truncation_is_not_false_rejected():
    spec = _spec("circular_queue")
    actions = [{"action": "push_rear", "args": {"value": 3}}] + [
        {"action": "push_rear", "args": {"value": 4}} for _ in range(33)
    ]
    trace = teaching.evaluate_teaching_spec(spec, actions)
    assert trace["violations"][0] == {"code": "violations_truncated", "step": None}
    assert len(trace["violations"]) == teaching.MAX_VIOLATIONS
    contracts.validate_semantic_trace(trace, spec)
    checks = teaching.independent_property_checks(spec, trace)
    assert all(row["holds"] for row in checks), [r for r in checks if not r["holds"]]


def test_legal_reset_counter_drop_is_not_false_rejected():
    for topic_id in (
        "circular_queue",
        "two_stack_queue",
        "sorting_stability",
        "hash_table_tombstone",
        "graph_bfs",
    ):
        spec = _spec(topic_id)
        trace = teaching.evaluate_teaching_spec(
            spec, _actions(topic_id) + [{"action": "reset", "args": {}}])
        contracts.validate_semantic_trace(trace, spec)
        checks = teaching.independent_property_checks(spec, trace)
        assert all(row["holds"] for row in checks), (topic_id, [r for r in checks if not r["holds"]])
        assert trace["terminal_state"] == trace["initial_state"]
        rule = _replay_rule_for(spec)
        reset_position = len(trace["steps"])
        assert not any(
            row["code"] == rule.counter_code and row["step"] == reset_position for row in checks
        )


def test_legal_empty_action_trace_is_not_rejected():
    for topic_id in TOPIC_IDS:
        spec = _spec(topic_id)
        trace = teaching.evaluate_teaching_spec(spec, [])
        contracts.validate_semantic_trace(trace, spec)
        checks = teaching.independent_property_checks(spec, trace)
        assert all(row["holds"] for row in checks), (topic_id, [r for r in checks if not r["holds"]])


def test_legal_absent_empty_violations_field_is_not_false_rejected():
    topic = _topic("circular_queue")
    trace = teaching.evaluate_teaching_spec(topic["spec"], topic["preflight_actions"])
    assert trace["violations"] == []
    del trace["violations"]
    contracts.validate_semantic_trace(trace, topic["spec"])
    checks = teaching.independent_property_checks(topic["spec"], trace)
    assert all(row["holds"] for row in checks)


def test_missing_violations_on_rejection_trace_is_rejected():
    spec = _spec("circular_queue")
    mutated = deepcopy(_base("circular_queue"))
    del mutated["violations"]
    contracts.validate_semantic_trace(mutated, spec)
    failed = _failed_codes(spec, mutated)
    assert "step_violation_matches" in failed


def test_rejection_layers_are_distinguishable():
    ring_spec = _spec("circular_queue")
    structural = deepcopy(_base("circular_queue"))
    del structural["steps"]
    layers, _ = _classify(ring_spec, structural)
    assert {"shared_contract", "trace_structure"} == layers

    state_only = _mutate_trace(
        "circular_queue", "terminal", ("regress_counter", "wrap_count"))
    layers, failed = _classify(ring_spec, state_only)
    assert layers == {"full_state_compare"}, failed

    invariant_only = _mutate_trace(
        "circular_queue", "reset", ("set", "head", 99))
    layers, failed = _classify(ring_spec, invariant_only)
    assert layers == {"full_state_compare", "specialized_invariant"}, failed

    sorting_spec = _spec("sorting_stability")
    replay_only = _mutate_trace(
        "sorting_stability", "step:0", ("set", "cursor", "2"))
    layers, failed = _classify(sorting_spec, replay_only)
    assert layers == {"full_state_compare", "unified_replay"}, failed

    all_layers = _mutate_trace(
        "circular_queue", "step:2", ("reverse", "items"))
    layers, failed = _classify(ring_spec, all_layers)
    assert layers == {"full_state_compare", "specialized_invariant", "unified_replay"}, failed

    hash_spec = _spec("hash_table_tombstone")
    counter_only = _mutate_trace(
        "hash_table_tombstone", "step:2", ("regress_counter", "probe_count"))
    layers, failed = _classify(hash_spec, counter_only)
    assert layers == {"full_state_compare", "unified_replay"}, failed


def test_step_observables_mismatch_is_caught_by_observables_check():
    spec = _spec("circular_queue")
    mutated = deepcopy(_base("circular_queue"))
    observables = mutated["steps"][0]["observables"]
    key = next(iter(observables))
    observables[key] = "__wrong_observable__"
    contracts.validate_semantic_trace(mutated, spec)
    layers, failed = _classify(spec, mutated)
    assert "step_observables_match_state" in failed
    assert layers == {"other"}, failed


def test_every_state_field_mutation_is_rejected():
    for topic_id in TOPIC_IDS:
        spec = _spec(topic_id)
        base = _base(topic_id)
        locations = [("initial", base["initial_state"]), ("terminal", base["terminal_state"])]
        for index, step in enumerate(base["steps"]):
            locations.append((f"step:{index}", step["state"]))
        for location, state in locations:
            for field in list(state):
                mutated = _mutate_trace(topic_id, location, ("set", field, "__invalid_state_value__"))
                failed = _failed_codes(spec, mutated)
                assert failed, (topic_id, location, field)
                assert "step_observables_match_state" not in failed, (topic_id, location, field)


def test_reject_observables_projection_omission():
    """最小反例：删除步骤 observables 中的必需字段（或全部置空）应被拒绝。"""
    for topic_id in TOPIC_IDS:
        spec = _spec(topic_id)
        mutated = deepcopy(_base(topic_id))
        observables = mutated["steps"][0]["observables"]
        key = next(iter(observables))
        del observables[key]
        assert _serialized(mutated) != _serialized(_base(topic_id))
        contracts.validate_semantic_trace(mutated, spec)

        assert "step_observables_match_state" in _failed_codes(spec, mutated), (topic_id, key)

    spec = _spec("circular_queue")
    emptied = deepcopy(_base("circular_queue"))
    for step in emptied["steps"]:
        step["observables"] = {}
    contracts.validate_semantic_trace(emptied, spec)
    assert "step_observables_match_state" in _failed_codes(spec, emptied)


def test_reject_extra_unselected_observable():
    """最小反例：向步骤 observables 增加未选中但与 state 同值的字段应被拒绝。"""
    for topic_id in TOPIC_IDS:
        spec = _spec(topic_id)
        mutated = deepcopy(_base(topic_id))
        found = None
        for step in mutated["steps"]:
            for key in step["state"]:
                if key not in step["observables"]:
                    found = (step, key)
                    break
            if found:
                break
        assert found is not None, topic_id
        step, key = found
        step["observables"][key] = deepcopy(step["state"][key])
        assert _serialized(mutated) != _serialized(_base(topic_id))
        contracts.validate_semantic_trace(mutated, spec)

        assert "step_observables_match_state" in _failed_codes(spec, mutated), (topic_id, key)


def test_reject_violation_list_duplicates_and_unscoped_entries():
    """最小反例：重复违规项与 step=null 的任意违规码应被拒绝。"""
    for topic_id in TOPIC_IDS:
        spec = _spec(topic_id)
        base = _base(topic_id)
        assert base["violations"]

        duplicated = deepcopy(base)
        duplicated["violations"].append(deepcopy(duplicated["violations"][0]))
        contracts.validate_semantic_trace(duplicated, spec)
        assert "step_violation_matches" in _failed_codes(spec, duplicated), topic_id

        unscoped = deepcopy(base)
        unscoped["violations"].append({"code": "unexpected", "step": None})
        contracts.validate_semantic_trace(unscoped, spec)
        assert "step_violation_matches" in _failed_codes(spec, unscoped), topic_id


def test_reject_truncated_marker_masks_missing_violation():
    """最小反例：删掉真实违规并追加 violations_truncated 占位应被拒绝。"""
    spec = _spec("circular_queue")
    mutated = deepcopy(_base("circular_queue"))
    del mutated["violations"][0]
    mutated["violations"].append({"code": "violations_truncated", "step": None})
    contracts.validate_semantic_trace(mutated, spec)
    checks = teaching.independent_property_checks(spec, mutated)
    assert any(not r["holds"] and r["code"] == "step_violation_matches" for r in checks)


def _apply_contract_op(trace: dict, op: tuple) -> None:
    name = op[0]
    if name == "del_top":
        del trace[op[1]]
    elif name == "set_top":
        trace[op[1]] = deepcopy(op[2])
    elif name == "del_step":
        del trace["steps"][op[1]][op[2]]
    elif name == "set_step":
        trace["steps"][op[1]][op[2]] = deepcopy(op[3])
    elif name == "swap_steps":
        trace["steps"][op[1]], trace["steps"][op[2]] = trace["steps"][op[2]], trace["steps"][op[1]]
    elif name == "append_last_step":
        trace["steps"].append(deepcopy(trace["steps"][-1]))
    elif name == "del_violation":
        del trace["violations"][op[1]][op[2]]
    elif name == "set_violation":
        trace["violations"][op[1]][op[2]] = deepcopy(op[3])
    elif name == "add_top":
        trace[op[1]] = deepcopy(op[2])
    elif name == "add_step":
        trace["steps"][op[1]][op[2]] = deepcopy(op[3])
    elif name == "add_violation":
        trace["violations"][op[1]][op[2]] = deepcopy(op[3])
    elif name == "inflate_terminal":
        key = next(iter(trace["terminal_state"]))
        trace["terminal_state"][key] = ["x" * 500] * 40
    elif name == "nonfinite_terminal":
        key = next(k for k, v in trace["terminal_state"].items() if type(v) is int)
        trace["terminal_state"][key] = float("nan")
    else:
        raise AssertionError(op)


CONTRACT_CASES = (
    ("contract_missing_terminal_state", "missing_field", ("del_top", "terminal_state")),
    ("contract_missing_step_state", "missing_field", ("del_step", 0, "state")),
    ("contract_missing_violation_code", "missing_field", ("del_violation", 0, "code")),
    ("contract_missing_step_observables", "missing_field", ("del_step", 0, "observables")),
    ("contract_wrong_schema_int", "wrong_type", ("set_top", "schema", 1)),
    ("contract_wrong_digest_int", "wrong_type", ("set_top", "spec_digest", 123)),
    ("contract_wrong_step_index_str", "wrong_type", ("set_step", 0, "index", "1")),
    ("contract_wrong_step_args_list", "wrong_type", ("set_step", 0, "args", [])),
    ("contract_wrong_state_list", "wrong_type", ("set_step", 0, "state", [])),
    ("contract_wrong_observables_list", "wrong_type", ("set_step", 0, "observables", [])),
    ("contract_wrong_violations_dict", "wrong_type", ("set_top", "violations", {})),
    ("contract_wrong_violation_code_int", "wrong_type", ("set_violation", 0, "code", 5)),
    ("contract_wrong_action_name_space", "wrong_type", ("set_step", 0, "action", "Push Rear")),
    ("contract_bool_step_accepted_int", "bool_as_int", ("set_step", 0, "accepted", 1)),
    ("contract_bool_step_index_true", "bool_as_int", ("set_step", 1, "index", True)),
    ("contract_bool_violation_step_true", "bool_as_int", ("set_violation", 0, "step", True)),
    ("contract_null_digest", "null_value", ("set_top", "spec_digest", None)),
    ("contract_null_initial_state", "null_value", ("set_top", "initial_state", None)),
    ("contract_null_step_accepted", "null_value", ("set_step", 0, "accepted", None)),
    ("contract_null_violations", "null_value", ("set_top", "violations", None)),
    ("contract_null_step_state", "null_value", ("set_step", 0, "state", None)),
    ("contract_order_swap_steps", "order_scramble", ("swap_steps", 0, 1)),
    ("contract_order_duplicate_step_index", "order_scramble", ("set_step", 1, "index", 1)),
    ("contract_dup_step_entry", "duplicate_elements", ("append_last_step",)),
    ("contract_extra_top_key", "inconsistent_state", ("add_top", "extra_field", 1)),
    ("contract_extra_step_key", "inconsistent_state", ("add_step", 0, "extra_field", 1)),
    ("contract_extra_violation_key", "inconsistent_state", ("add_violation", 0, "extra_field", 1)),
    ("contract_oversize_terminal_state", "inconsistent_state", ("inflate_terminal",)),
    ("contract_nonfinite_terminal_state", "inconsistent_state", ("nonfinite_terminal",)),
)


@pytest.mark.parametrize(
    "topic_id",
    TOPIC_IDS,
)
@pytest.mark.parametrize(
    "case_id,category,op",
    CONTRACT_CASES,
    ids=[item[0] for item in CONTRACT_CASES],
)
def test_shared_contract_rejects_structural_tampering(topic_id, case_id, category, op):
    assert category in MUTATION_CATEGORIES
    spec = _spec(topic_id)
    mutated = deepcopy(_base(topic_id))
    _apply_contract_op(mutated, op)
    with pytest.raises(ValueError):
        contracts.validate_semantic_trace(mutated, spec)
    layers, _ = _classify(spec, mutated)
    assert "shared_contract" in layers

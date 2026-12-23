"""W14-AE 规格精简、初态推导与泛化边界独立验证。

固定种子验证同族输入边界。
测试内自建独立状态机与手算初态，不依赖生产引擎生成参考答案。
字段四类口径：
1. 必填 required_seed：新变体必须提供的精简入口字段（七模板合计 9 项，83 项中的其余为派生或默认）。
2. 可推导 derived：由入口字段与语义唯一决定，derive_spec 自动重建，手填不一致会被拒绝。
3. 有默认值 defaulted：可省略取固定默认；其中 last_result 与 transfer_count 支持显式非默认值。
4. 不可省略 hard_required：实际省略会抛 ValueError 的入口字段子集；线性结构及双栈须显式传入序列，空序列合法。
"""
from __future__ import annotations

import copy
import json
import random

import pytest

from app.services import visual_teaching_spec as vts
from tools import visual_w14_extension as ext

FROZEN, EXTENSION, _ = ext._load_topics()
TEMPLATES = {**FROZEN, **EXTENSION}
SEVEN = (
    "circular_queue",
    "shared_stack",
    "two_stack_queue",
    "sorting_stability",
    "hash_table_tombstone",
    "graph_bfs",
    "graph_dfs",
)
EXTRA = ("editable_tree_alt", "recursion_factorial", "tournament_tree")
FROZEN_EXTRA = ("deque_endpoints", "recursion_call_return", "editable_binary_tree", "stack_lifo")
ALL_TEMPLATE_IDS = tuple(sorted(TEMPLATES))
GRAPH_FAMILY = "graph"

FIELD_CATEGORIES = {
    "circular_queue": {
        "required_seed": ["items"],
        "hard_required": ["items"],
        "derived": ["size", "initial_items", "slots", "head", "tail", "count"],
        "defaulted": {"last_result": None, "wrap_count": 0},
    },
    "shared_stack": {
        "required_seed": ["stack_a", "stack_b"],
        "hard_required": ["stack_a", "stack_b"],
        "derived": [
            "slots", "size_a", "size_b", "count", "top_a", "top_b",
            "initial_slots", "initial_stack_a", "initial_stack_b",
        ],
        "defaulted": {"last_result": None},
    },
    "two_stack_queue": {
        "required_seed": ["in_stack", "out_stack"],
        "hard_required": ["in_stack", "out_stack"],
        "derived": [
            "items", "size", "in_size", "out_size", "count",
            "initial_in_stack", "initial_out_stack",
        ],
        "defaulted": {"transfer_count": 0, "last_result": None},
    },
    "sorting_stability": {
        "required_seed": ["keys", "labels"],
        "hard_required": ["keys", "labels"],
        "derived": [
            "size", "algorithm", "done", "is_sorted", "pass_index", "cursor",
            "min_index", "initial_keys", "initial_labels",
        ],
        "defaulted": {"compare_count": 0, "swap_count": 0, "last_action": "init"},
    },
    "hash_table_tombstone": {
        "required_seed": [],
        "hard_required": [],
        "derived": [
            "capacity", "states", "keys", "values", "size", "tombstone_count",
            "initial_states", "initial_keys", "initial_values",
        ],
        "defaulted": {"last_result": None, "last_action": "init", "probes": [], "probe_count": 0},
    },
    "graph_bfs": {
        "required_seed": ["adjacency"],
        "hard_required": ["adjacency"],
        "derived": [
            "traversal", "start", "directed", "frontier", "visited", "step_count",
            "done", "initial_adjacency", "initial_frontier", "initial_visited",
        ],
        "defaulted": {"last_visited": None},
    },
    "graph_dfs": {
        "required_seed": ["adjacency"],
        "hard_required": ["adjacency"],
        "derived": [
            "traversal", "start", "directed", "frontier", "visited", "step_count",
            "done", "initial_adjacency", "initial_frontier", "initial_visited",
        ],
        "defaulted": {"last_visited": None},
    },
    "editable_tree_alt": {
        "required_seed": ["root", "nodes"],
        "hard_required": ["root", "nodes"],
        "derived": [
            "node_count", "preorder", "inorder", "postorder",
            "initial_root", "initial_nodes", "initial_node_count",
        ],
        "defaulted": {"last_deleted": None},
    },
    "recursion_factorial": {
        "required_seed": [],
        "hard_required": [],
        "derived": [
            "input_value", "call_stack", "current", "phase", "last_return",
            "last_return_from", "finished", "initial_value", "initial_operation",
        ],
        "defaulted": {},
    },
    "tournament_tree": {
        "required_seed": ["leaves"],
        "hard_required": ["leaves"],
        "derived": ["winner_value", "winner_index", "initial_leaves"],
        "defaulted": {},
    },
}


def action(name, **args):
    return {"action": name, "args": args}


def _spec(base):
    return TEMPLATES[base]["spec"]


def _merged_semantics(base, semantics):
    merged = copy.deepcopy(_spec(base)["semantics"])
    merged.update(copy.deepcopy(semantics))
    return merged


def _compact_seed(base, spec=None):
    spec = spec or _spec(base)
    initial = spec["initial_state"]
    if base in ("circular_queue", "deque_endpoints", "stack_lifo"):
        return {"items": copy.deepcopy(initial["items"])}
    if base == "shared_stack":
        return {
            "stack_a": copy.deepcopy(initial["stack_a"]),
            "stack_b": copy.deepcopy(initial["stack_b"]),
        }
    if base == "two_stack_queue":
        return {
            "in_stack": copy.deepcopy(initial["in_stack"]),
            "out_stack": copy.deepcopy(initial["out_stack"]),
        }
    if base == "sorting_stability":
        return {"keys": copy.deepcopy(initial["keys"]),
                "labels": copy.deepcopy(initial["labels"])}
    if base == "hash_table_tombstone":
        return {}
    if base in ("graph_bfs", "graph_dfs"):
        return {"adjacency": copy.deepcopy(initial["adjacency"])}
    if base in ("editable_tree_alt", "editable_binary_tree"):
        return {"root": initial["root"], "nodes": copy.deepcopy(initial["nodes"])}
    if base in ("recursion_factorial", "recursion_call_return"):
        return {}
    if base == "tournament_tree":
        return {"leaves": copy.deepcopy(initial["leaves"])}
    raise AssertionError(f"未覆盖模板：{base}")


def _traversals(root, nodes):
    pre, mid, post = [], [], []

    def walk(node):
        if node is None:
            return
        pre.append(node)
        pair = nodes[node]
        walk(pair["left"])
        mid.append(node)
        walk(pair["right"])
        post.append(node)

    walk(root)
    return pre, mid, post


def _full_initial(base, semantics, compact):
    """独立计算模板全部初态字段，不调用生产引擎。"""
    spec = _spec(base)
    merged = _merged_semantics(base, semantics)
    family = merged.get("family")
    initial = {}
    if family == "linear_sequence":
        if base == "circular_queue":
            capacity = merged["capacity"]
            items = copy.deepcopy(compact.get("items", compact.get("initial_items", [])))
            result = copy.deepcopy(compact["last_result"]) if "last_result" in compact else None
            initial = {
                "items": copy.deepcopy(items),
                "size": len(items),
                "last_result": result,
                "initial_items": copy.deepcopy(items),
                "slots": copy.deepcopy(items) + [None] * (capacity - len(items)),
                "head": 0,
                "tail": len(items) % capacity,
                "count": len(items),
                "wrap_count": 0,
            }
        else:
            items = copy.deepcopy(compact.get("items", compact.get("initial_items", [])))
            result = copy.deepcopy(compact["last_result"]) if "last_result" in compact else None
            initial = {
                "items": copy.deepcopy(items),
                "size": len(items),
                "last_result": result,
                "initial_items": copy.deepcopy(items),
            }
    elif family == "multi_stack":
        if base == "shared_stack":
            capacity = merged["capacity"]
            stack_a = copy.deepcopy(compact.get("stack_a", []))
            stack_b = copy.deepcopy(compact.get("stack_b", []))
            gap = capacity - len(stack_a) - len(stack_b)
            slots = copy.deepcopy(stack_a) + [None] * gap + list(reversed(copy.deepcopy(stack_b)))
            initial = {
                "stack_a": copy.deepcopy(stack_a),
                "stack_b": copy.deepcopy(stack_b),
                "slots": copy.deepcopy(slots),
                "size_a": len(stack_a),
                "size_b": len(stack_b),
                "count": len(stack_a) + len(stack_b),
                "top_a": len(stack_a) - 1,
                "top_b": capacity - len(stack_b),
                "last_result": copy.deepcopy(compact.get("last_result")),
                "initial_slots": copy.deepcopy(slots),
                "initial_stack_a": copy.deepcopy(stack_a),
                "initial_stack_b": copy.deepcopy(stack_b),
            }
        else:
            in_stack = copy.deepcopy(compact.get("in_stack", []))
            out_stack = copy.deepcopy(compact.get("out_stack", []))
            items = list(reversed(copy.deepcopy(out_stack))) + copy.deepcopy(in_stack)
            initial = {
                "in_stack": copy.deepcopy(in_stack),
                "out_stack": copy.deepcopy(out_stack),
                "items": items,
                "size": len(in_stack) + len(out_stack),
                "in_size": len(in_stack),
                "out_size": len(out_stack),
                "count": len(in_stack) + len(out_stack),
                "transfer_count": compact.get("transfer_count", 0),
                "last_result": copy.deepcopy(compact.get("last_result")),
                "initial_in_stack": copy.deepcopy(in_stack),
                "initial_out_stack": copy.deepcopy(out_stack),
            }
    elif family == "sorting":
        keys = copy.deepcopy(compact["keys"])
        labels = copy.deepcopy(compact["labels"])
        size = len(keys)
        algorithm = merged["algorithm"]
        done = size <= 1
        is_sorted = all(keys[index] >= keys[index - 1] for index in range(1, size))
        if algorithm == "insertion":
            start = 1 if size > 1 else size
            pass_index, cursor, min_index = start, start, -1
        else:
            pass_index = 0
            cursor = 1 if size > 1 else 0
            min_index = 0
        initial = {
            "keys": keys,
            "labels": labels,
            "size": size,
            "algorithm": algorithm,
            "done": done,
            "is_sorted": is_sorted,
            "compare_count": 0,
            "swap_count": 0,
            "last_action": "init",
            "pass_index": pass_index,
            "cursor": cursor,
            "min_index": min_index,
            "initial_keys": copy.deepcopy(keys),
            "initial_labels": copy.deepcopy(labels),
        }
    elif family == "hash_table":
        capacity = merged["capacity"]
        initial = {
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
    elif family == "graph":
        raw = compact["adjacency"]
        adjacency = {vertex: copy.deepcopy(raw[vertex]) for vertex in sorted(raw)}
        traversal = merged["traversal"]
        start = merged["start"]
        directed = merged["directed"]
        initial = {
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
    elif family == "tree":
        root = compact.get("root", compact.get("initial_root"))
        nodes = copy.deepcopy(compact.get("nodes", compact.get("initial_nodes")))
        preorder, inorder, postorder = _traversals(root, nodes)
        last_deleted = copy.deepcopy(compact["last_deleted"]) if "last_deleted" in compact else None
        initial = {
            "root": root,
            "nodes": copy.deepcopy(nodes),
            "node_count": len(nodes),
            "preorder": preorder,
            "inorder": inorder,
            "postorder": postorder,
            "last_deleted": last_deleted,
            "initial_root": root,
            "initial_nodes": copy.deepcopy(nodes),
            "initial_node_count": len(nodes),
        }
    elif family == "recursion":
        start = merged.get("start_value")
        if start is None:
            start = compact.get("input_value", compact.get("initial_value"))
        initial = {
            "input_value": start,
            "call_stack": [],
            "current": None,
            "phase": "idle",
            "last_return": None,
            "last_return_from": None,
            "finished": False,
            "initial_value": start,
            "initial_operation": merged["operation"],
        }
    elif family == "tournament_tree":
        leaves = copy.deepcopy(compact["leaves"])
        winner = max(leaves)
        initial = {
            "leaves": leaves,
            "winner_value": winner,
            "winner_index": leaves.index(winner),
            "initial_leaves": copy.deepcopy(leaves),
        }
    else:
        raise AssertionError(f"未覆盖语义族：{family}")
    return {name: copy.deepcopy(initial[name]) for name in spec["initial_state"]}


def _ref_result(initial_render, step_rows):
    violations = [
        {"code": row["code"], "step": index}
        for index, row in enumerate(step_rows, 1)
        if row["code"] is not None
    ]
    return {
        "initial_state": copy.deepcopy(initial_render),
        "steps": step_rows,
        "terminal_state": copy.deepcopy(step_rows[-1]["state"]) if step_rows else copy.deepcopy(initial_render),
        "violations": violations,
    }


def _sim_ring(sem, initial, actions):
    capacity = sem["capacity"]
    initial_items = copy.deepcopy(initial["items"])
    initial_result = copy.deepcopy(initial["last_result"])
    init_model = {
        "items": copy.deepcopy(initial["items"]),
        "result": initial_result,
        "slots": copy.deepcopy(initial["slots"]),
        "head": initial["head"],
        "tail": initial["tail"],
        "count": initial["count"],
        "wrap": initial["wrap_count"],
    }
    model = copy.deepcopy(init_model)

    def render(m):
        items = copy.deepcopy(m["items"])
        return {
            "items": items,
            "size": len(items),
            "last_result": copy.deepcopy(m["result"]),
            "items_on_rejection": copy.deepcopy(items),
            "initial_items": copy.deepcopy(initial_items),
            "slots": copy.deepcopy(m["slots"]),
            "head": m["head"],
            "tail": m["tail"],
            "count": m["count"],
            "wrap_count": m["wrap"],
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        elif name == "push_rear":
            value = args["value"]
            if model["count"] >= capacity:
                accepted, code = False, "capacity_full"
            else:
                model["slots"][model["tail"]] = copy.deepcopy(value)
                if model["tail"] == capacity - 1:
                    model["wrap"] += 1
                model["tail"] = (model["tail"] + 1) % capacity
                model["count"] += 1
                model["items"] = [
                    copy.deepcopy(model["slots"][(model["head"] + offset) % capacity])
                    for offset in range(model["count"])
                ]
        elif name == "pop_front":
            if model["count"] == 0:
                accepted, code = False, "empty_removal_rejected"
            else:
                value = copy.deepcopy(model["slots"][model["head"]])
                model["slots"][model["head"]] = None
                if model["head"] == capacity - 1:
                    model["wrap"] += 1
                model["head"] = (model["head"] + 1) % capacity
                model["count"] -= 1
                model["result"] = value
                model["items"] = [
                    copy.deepcopy(model["slots"][(model["head"] + offset) % capacity])
                    for offset in range(model["count"])
                ]
        elif name == "peek_front":
            if model["count"] == 0:
                accepted, code = False, "empty_removal_rejected"
            else:
                model["result"] = copy.deepcopy(model["slots"][model["head"]])
        else:
            raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_shared(sem, initial, actions):
    capacity = sem["capacity"]
    init_model = {
        "slots": copy.deepcopy(initial["slots"]),
        "size_a": initial["size_a"],
        "size_b": initial["size_b"],
        "result": copy.deepcopy(initial["last_result"]),
    }
    model = copy.deepcopy(init_model)

    def render(m):
        slots = copy.deepcopy(m["slots"])
        size_a, size_b = m["size_a"], m["size_b"]
        stack_a = copy.deepcopy(slots[:size_a])
        stack_b = list(reversed(copy.deepcopy(slots[capacity - size_b:]))) if size_b else []
        result = copy.deepcopy(m["result"])
        return {
            "slots": slots,
            "stack_a": stack_a,
            "stack_b": stack_b,
            "size_a": size_a,
            "size_b": size_b,
            "count": size_a + size_b,
            "top_a": size_a - 1,
            "top_b": capacity - size_b,
            "last_result": result,
            "slots_on_rejection": copy.deepcopy(slots),
            "stack_a_on_rejection": copy.deepcopy(stack_a),
            "stack_b_on_rejection": copy.deepcopy(stack_b),
            "initial_slots": copy.deepcopy(initial["initial_slots"]),
            "initial_stack_a": copy.deepcopy(initial["initial_stack_a"]),
            "initial_stack_b": copy.deepcopy(initial["initial_stack_b"]),
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        else:
            verb, side = name.split("_")
            if verb == "push":
                value = args["value"]
                if model["size_a"] + model["size_b"] >= capacity:
                    accepted, code = False, "capacity_full"
                elif side == "a":
                    model["slots"][model["size_a"]] = copy.deepcopy(value)
                    model["size_a"] += 1
                else:
                    model["slots"][capacity - model["size_b"] - 1] = copy.deepcopy(value)
                    model["size_b"] += 1
            else:
                size = model["size_a"] if side == "a" else model["size_b"]
                if size == 0:
                    accepted, code = False, "empty_removal_rejected"
                else:
                    index = model["size_a"] - 1 if side == "a" else capacity - model["size_b"]
                    value = copy.deepcopy(model["slots"][index])
                    model["result"] = value
                    if verb == "pop":
                        model["slots"][index] = None
                        if side == "a":
                            model["size_a"] -= 1
                        else:
                            model["size_b"] -= 1
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_queue(sem, initial, actions):
    capacity = sem["capacity"]
    init_model = {
        "in_stack": copy.deepcopy(initial["in_stack"]),
        "out_stack": copy.deepcopy(initial["out_stack"]),
        "result": copy.deepcopy(initial["last_result"]),
        "transfer_count": initial["transfer_count"],
    }
    model = copy.deepcopy(init_model)

    def render(m):
        in_stack = copy.deepcopy(m["in_stack"])
        out_stack = copy.deepcopy(m["out_stack"])
        items = list(reversed(copy.deepcopy(out_stack))) + copy.deepcopy(in_stack)
        result = copy.deepcopy(m["result"])
        return {
            "in_stack": in_stack,
            "out_stack": out_stack,
            "items": items,
            "size": len(in_stack) + len(out_stack),
            "in_size": len(in_stack),
            "out_size": len(out_stack),
            "count": len(in_stack) + len(out_stack),
            "transfer_count": m["transfer_count"],
            "last_result": result,
            "items_on_rejection": copy.deepcopy(items),
            "in_stack_on_rejection": copy.deepcopy(in_stack),
            "out_stack_on_rejection": copy.deepcopy(out_stack),
            "initial_in_stack": copy.deepcopy(initial["initial_in_stack"]),
            "initial_out_stack": copy.deepcopy(initial["initial_out_stack"]),
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        elif name == "enqueue":
            if len(model["in_stack"]) + len(model["out_stack"]) >= capacity:
                accepted, code = False, "capacity_full"
            else:
                model["in_stack"].append(copy.deepcopy(args["value"]))
        else:
            if not model["out_stack"] and not model["in_stack"]:
                accepted, code = False, "empty_removal_rejected"
            else:
                if not model["out_stack"]:
                    while model["in_stack"]:
                        model["out_stack"].append(model["in_stack"].pop())
                        model["transfer_count"] += 1
                if name == "peek_front":
                    model["result"] = copy.deepcopy(model["out_stack"][-1])
                elif name == "dequeue":
                    model["result"] = copy.deepcopy(model["out_stack"].pop())
                else:
                    raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_sorting(sem, initial, actions):
    algorithm = sem["algorithm"]
    init_keys = copy.deepcopy(initial["keys"])
    init_labels = copy.deepcopy(initial["labels"])
    n = len(init_keys)
    if algorithm == "insertion":
        start = 1 if n > 1 else n
        initial_model = {
            "keys": copy.deepcopy(init_keys), "labels": copy.deepcopy(init_labels),
            "i": start, "j": start, "done": n <= 1,
            "compare_count": 0, "swap_count": 0, "last_action": "init",
        }
    else:
        initial_model = {
            "keys": copy.deepcopy(init_keys), "labels": copy.deepcopy(init_labels),
            "i": 0, "scan": 1 if n > 1 else 0, "min_index": 0, "done": n <= 1,
            "compare_count": 0, "swap_count": 0, "last_action": "init",
        }
    model = copy.deepcopy(initial_model)

    def render(m):
        keys = copy.deepcopy(m["keys"])
        labels = copy.deepcopy(m["labels"])
        is_sorted = all(keys[index] >= keys[index - 1] for index in range(1, len(keys)))
        pass_index = m["i"]
        cursor = m["j"] if algorithm == "insertion" else m["scan"]
        min_index = -1 if algorithm == "insertion" else m["min_index"]
        return {
            "keys": keys,
            "labels": labels,
            "size": len(keys),
            "algorithm": algorithm,
            "done": m["done"],
            "is_sorted": is_sorted,
            "compare_count": m["compare_count"],
            "swap_count": m["swap_count"],
            "last_action": m["last_action"],
            "pass_index": pass_index,
            "cursor": cursor,
            "min_index": min_index,
            "keys_on_rejection": copy.deepcopy(keys),
            "labels_on_rejection": copy.deepcopy(labels),
            "initial_keys": copy.deepcopy(init_keys),
            "initial_labels": copy.deepcopy(init_labels),
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(initial_model)
        elif name == "advance":
            if model["done"]:
                accepted, code = False, "already_finished"
            else:
                keys = copy.deepcopy(model["keys"])
                labels = copy.deepcopy(model["labels"])
                compare_count = model["compare_count"] + 1
                swap_count = model["swap_count"]
                if algorithm == "insertion":
                    pass_index = model["i"]
                    cursor = model["j"]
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
                        done = pass_index >= n
                    else:
                        done = False
                    model = {
                        "keys": keys, "labels": labels, "i": pass_index, "j": cursor,
                        "done": done, "compare_count": compare_count,
                        "swap_count": swap_count, "last_action": last_action,
                    }
                else:
                    pass_index = model["i"]
                    cursor = model["scan"]
                    min_index = model["min_index"]
                    if keys[cursor] < keys[min_index]:
                        min_index = cursor
                    cursor += 1
                    if cursor >= n:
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
                        done = pass_index >= n - 1
                    else:
                        last_action = "compare"
                        done = False
                    model = {
                        "keys": keys, "labels": labels, "i": pass_index, "scan": cursor,
                        "min_index": min_index, "done": done, "compare_count": compare_count,
                        "swap_count": swap_count, "last_action": last_action,
                    }
        else:
            raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_hash(sem, initial, actions):
    capacity = sem["capacity"]
    init_model = {
        "states": copy.deepcopy(initial["states"]),
        "keys": copy.deepcopy(initial["keys"]),
        "values": copy.deepcopy(initial["values"]),
        "size": initial["size"],
        "tombstone_count": initial["tombstone_count"],
        "last_result": copy.deepcopy(initial["last_result"]),
        "last_action": initial["last_action"],
        "probes": copy.deepcopy(initial["probes"]),
        "probe_count": initial["probe_count"],
    }
    model = copy.deepcopy(init_model)

    def render(m):
        states = copy.deepcopy(m["states"])
        keys = copy.deepcopy(m["keys"])
        values = copy.deepcopy(m["values"])
        result = copy.deepcopy(m["last_result"])
        return {
            "capacity": capacity,
            "states": states,
            "keys": keys,
            "values": values,
            "size": m["size"],
            "tombstone_count": m["tombstone_count"],
            "last_result": result,
            "last_action": m["last_action"],
            "probes": copy.deepcopy(m["probes"]),
            "probe_count": m["probe_count"],
            "states_on_rejection": copy.deepcopy(states),
            "keys_on_rejection": copy.deepcopy(keys),
            "values_on_rejection": copy.deepcopy(values),
            "initial_states": copy.deepcopy(initial["initial_states"]),
            "initial_keys": copy.deepcopy(initial["initial_keys"]),
            "initial_values": copy.deepcopy(initial["initial_values"]),
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        elif name == "insert":
            key, value = args["key"], args["value"]
            visited, first_tombstone = [], None
            index = key % capacity
            placed = False
            for _ in range(capacity):
                visited.append(index)
                slot_state = model["states"][index]
                if slot_state == "occupied":
                    if model["keys"][index] == key:
                        model["values"][index] = copy.deepcopy(value)
                        model["last_result"] = copy.deepcopy(value)
                        model["last_action"] = "update"
                        model["probes"] = visited
                        model["probe_count"] += len(visited)
                        placed = True
                        break
                elif slot_state == "tombstone":
                    if first_tombstone is None:
                        first_tombstone = index
                else:
                    target = first_tombstone if first_tombstone is not None else index
                    if first_tombstone is not None:
                        model["tombstone_count"] -= 1
                    model["states"][target] = "occupied"
                    model["keys"][target] = key
                    model["values"][target] = copy.deepcopy(value)
                    model["size"] += 1
                    model["last_result"] = copy.deepcopy(value)
                    model["last_action"] = "insert"
                    model["probes"] = visited
                    model["probe_count"] += len(visited)
                    placed = True
                    break
                index = (index + 1) % capacity
            if not placed:
                if first_tombstone is not None:
                    model["states"][first_tombstone] = "occupied"
                    model["keys"][first_tombstone] = key
                    model["values"][first_tombstone] = copy.deepcopy(value)
                    model["size"] += 1
                    model["tombstone_count"] -= 1
                    model["last_result"] = copy.deepcopy(value)
                    model["last_action"] = "insert"
                    model["probes"] = visited
                    model["probe_count"] += len(visited)
                else:
                    accepted, code = False, "capacity_full"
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
                    old_value = copy.deepcopy(model["values"][index])
                    if name == "find":
                        model["last_result"] = old_value
                        model["last_action"] = "find"
                        model["probes"] = visited
                        model["probe_count"] += len(visited)
                    elif name == "delete":
                        model["states"][index] = "tombstone"
                        model["keys"][index] = None
                        model["values"][index] = None
                        model["size"] -= 1
                        model["tombstone_count"] += 1
                        model["last_result"] = old_value
                        model["last_action"] = "delete"
                        model["probes"] = visited
                        model["probe_count"] += len(visited)
                    else:
                        raise AssertionError(name)
                    found = True
                    break
                index = (index + 1) % capacity
            if not found:
                accepted, code = False, "key_not_found"
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_graph(sem, initial, actions):
    adjacency = {vertex: copy.deepcopy(initial["adjacency"][vertex])
                 for vertex in sorted(initial["adjacency"])}
    traversal = sem["traversal"]
    start = sem["start"]
    directed = sem["directed"]
    init_model = {
        "frontier": [start], "visited": [], "last_visited": None,
        "step_count": 0, "done": False,
    }
    model = copy.deepcopy(init_model)

    def render(m):
        frontier = copy.deepcopy(m["frontier"])
        visited = copy.deepcopy(m["visited"])
        return {
            "adjacency": copy.deepcopy(adjacency),
            "traversal": traversal,
            "start": start,
            "directed": directed,
            "frontier": frontier,
            "visited": visited,
            "last_visited": copy.deepcopy(m["last_visited"]),
            "step_count": m["step_count"],
            "done": m["done"],
            "frontier_on_rejection": copy.deepcopy(frontier),
            "visited_on_rejection": copy.deepcopy(visited),
            "initial_adjacency": copy.deepcopy(adjacency),
            "initial_frontier": [start],
            "initial_visited": [],
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        elif name == "advance":
            if model["done"]:
                accepted, code = False, "already_finished"
            else:
                frontier = copy.deepcopy(model["frontier"])
                visited = copy.deepcopy(model["visited"])
                vertex = frontier.pop(0) if traversal == "bfs" else frontier.pop()
                visited.append(vertex)
                undiscovered = [
                    neighbor for neighbor in adjacency[vertex]
                    if neighbor not in visited and neighbor not in frontier
                ]
                if traversal == "bfs":
                    frontier.extend(undiscovered)
                else:
                    for neighbor in reversed(undiscovered):
                        frontier.append(neighbor)
                model = {
                    "frontier": frontier, "visited": visited, "last_visited": vertex,
                    "step_count": model["step_count"] + 1, "done": not frontier,
                }
        else:
            raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_tree(sem, initial, actions):
    capacity = sem.get("capacity", sem.get("max_nodes", "unbounded"))
    limit = None if capacity == "unbounded" else capacity
    init_model = {
        "root": initial["root"],
        "nodes": copy.deepcopy(initial["nodes"]),
        "last_deleted": copy.deepcopy(initial["last_deleted"]),
    }
    model = copy.deepcopy(init_model)

    def render(m):
        preorder, inorder, postorder = _traversals(m["root"], m["nodes"])
        return {
            "root": m["root"],
            "nodes": copy.deepcopy(m["nodes"]),
            "node_count": len(m["nodes"]),
            "preorder": preorder,
            "inorder": inorder,
            "postorder": postorder,
            "last_deleted": copy.deepcopy(m["last_deleted"]),
            "initial_root": initial["initial_root"],
            "initial_nodes": copy.deepcopy(initial["initial_nodes"]),
            "initial_node_count": initial["initial_node_count"],
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        elif name == "insert_child":
            parent, side, label = args["parent"], args["side"], args["label"]
            nodes = copy.deepcopy(model["nodes"])
            if parent not in nodes:
                accepted, code = False, "missing_parent"
            elif label in nodes:
                accepted, code = False, "duplicate_label"
            elif nodes[parent][side] is not None:
                accepted, code = False, "slot_occupied"
            elif limit is not None and len(nodes) >= limit:
                accepted, code = False, "node_limit_reached"
            else:
                nodes[parent][side] = label
                nodes[label] = {"left": None, "right": None}
                model = {
                    "root": model["root"], "nodes": nodes,
                    "last_deleted": copy.deepcopy(model["last_deleted"]),
                }
        elif name == "delete_leaf":
            label = args["label"]
            nodes = copy.deepcopy(model["nodes"])
            if label not in nodes:
                accepted, code = False, "unknown_node"
            elif label == model["root"]:
                accepted, code = False, "delete_root_rejected"
            elif nodes[label]["left"] is not None or nodes[label]["right"] is not None:
                accepted, code = False, "non_leaf_delete_rejected"
            else:
                parent = None
                parent_side = None
                for node, pair in nodes.items():
                    if pair["left"] == label:
                        parent, parent_side = node, "left"
                        break
                    if pair["right"] == label:
                        parent, parent_side = node, "right"
                        break
                if parent is None or parent_side is None:
                    raise AssertionError("树结构非法")
                nodes[parent][parent_side] = None
                del nodes[label]
                model = {
                    "root": model["root"], "nodes": nodes, "last_deleted": label,
                }
        else:
            raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_recursion(sem, initial, actions):
    operation = sem["operation"]
    base = sem["base_case"]
    step = sem["step"]
    start = sem["start_value"]
    max_depth = sem.get("max_depth", 16)
    min_value = sem.get("min_value")
    max_value = sem.get("max_value")

    def depth(value):
        if type(value) is not int:
            return None
        if step < 0 and value < base:
            return None
        if step > 0 and value > base:
            return None
        count = 1
        current = value
        while current != base:
            current += step
            count += 1
            if step < 0 and current < base:
                return None
            if step > 0 and current > base:
                return None
            if count > 1024:
                return None
        return count

    def in_bounds(value):
        if min_value is not None and value < min_value:
            return False
        if max_value is not None and value > max_value:
            return False
        return True

    def initial_model(value=None):
        return {
            "input_value": start if value is None else value,
            "call_stack": [],
            "current": None,
            "phase": "idle",
            "last_return": None,
            "last_return_from": None,
            "finished": False,
        }

    init_model = initial_model()
    model = copy.deepcopy(init_model)

    def render(m):
        return {
            "input_value": m["input_value"],
            "call_stack": copy.deepcopy(m["call_stack"]),
            "current": copy.deepcopy(m["current"]),
            "phase": m["phase"],
            "last_return": copy.deepcopy(m["last_return"]),
            "last_return_from": copy.deepcopy(m["last_return_from"]),
            "finished": m["finished"],
            "restored_value": m["input_value"],
            "initial_value": start,
            "initial_operation": operation,
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            if "value" in args:
                value = args["value"]
                if type(value) is not int:
                    raise AssertionError("生成器不应传入非整数 reset value")
                if not in_bounds(value):
                    accepted, code = False, "parameter_out_of_range"
                else:
                    d = depth(value)
                    if d is None:
                        accepted, code = False, "parameter_out_of_range"
                    elif d > max_depth:
                        accepted, code = False, "depth_exceeded"
                    else:
                        model = initial_model(value)
            else:
                model = copy.deepcopy(init_model)
        elif name == "advance":
            if model["finished"]:
                accepted, code = False, "already_finished"
            else:
                stack = copy.deepcopy(model["call_stack"])
                phase = model["phase"]
                if phase == "idle":
                    stack = [model["input_value"]]
                    new_phase = "base" if stack[-1] == base else "descending"
                    if len(stack) > max_depth:
                        accepted, code = False, "depth_exceeded"
                    else:
                        model.update(call_stack=stack, current=stack[-1], phase=new_phase)
                elif phase == "descending":
                    nxt = stack[-1] + step
                    stack.append(nxt)
                    if len(stack) > max_depth:
                        accepted, code = False, "depth_exceeded"
                    else:
                        new_phase = "base" if nxt == base else "descending"
                        model.update(call_stack=stack, current=nxt, phase=new_phase)
                elif phase == "base":
                    stack.pop()
                    model.update(
                        call_stack=stack,
                        current=stack[-1] if stack else None,
                        last_return=base,
                        last_return_from=base,
                        phase="returning" if stack else "done",
                        finished=not stack,
                    )
                elif phase == "returning":
                    frame = stack.pop()
                    previous = model["last_return"]
                    returned = frame + previous if operation == "sum" else frame * previous
                    model.update(
                        call_stack=stack,
                        current=stack[-1] if stack else None,
                        last_return=returned,
                        last_return_from=frame,
                        phase="returning" if stack else "done",
                        finished=not stack,
                    )
                else:
                    raise AssertionError("递归状态非法")
        else:
            raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _sim_tournament(sem, initial, actions):
    min_value = sem.get("min_value")
    max_value = sem.get("max_value")
    init_model = {"leaves": copy.deepcopy(initial["leaves"])}
    model = copy.deepcopy(init_model)

    def render(m):
        leaves = copy.deepcopy(m["leaves"])
        winner = max(leaves)
        return {
            "leaves": leaves,
            "winner_value": winner,
            "winner_index": leaves.index(winner),
            "initial_leaves": copy.deepcopy(initial["initial_leaves"]),
        }

    initial_render = render(model)
    rows = []
    for raw in actions:
        name = raw["action"]
        args = raw["args"]
        code = None
        accepted = True
        if name == "reset":
            model = copy.deepcopy(init_model)
        elif name == "update_leaf":
            index, value = args["index"], args["value"]
            if not 0 <= index < len(model["leaves"]):
                accepted, code = False, "index_out_of_range"
            elif ((min_value is not None and value < min_value)
                  or (max_value is not None and value > max_value)):
                accepted, code = False, "value_out_of_range"
            else:
                leaves = copy.deepcopy(model["leaves"])
                leaves[index] = value
                model = {"leaves": leaves}
        else:
            raise AssertionError(name)
        rows.append({"state": render(model), "accepted": accepted, "code": code})
    return _ref_result(initial_render, rows)


def _reference(base, sem, full_initial, actions):
    if base == "circular_queue":
        return _sim_ring(sem, full_initial, actions)
    if base == "shared_stack":
        return _sim_shared(sem, full_initial, actions)
    if base == "two_stack_queue":
        return _sim_queue(sem, full_initial, actions)
    if base == "sorting_stability":
        return _sim_sorting(sem, full_initial, actions)
    if base == "hash_table_tombstone":
        return _sim_hash(sem, full_initial, actions)
    if base in ("graph_bfs", "graph_dfs"):
        return _sim_graph(sem, full_initial, actions)
    if base in ("editable_tree_alt", "editable_binary_tree"):
        return _sim_tree(sem, full_initial, actions)
    if base in ("recursion_factorial", "recursion_call_return"):
        return _sim_recursion(sem, full_initial, actions)
    if base == "tournament_tree":
        return _sim_tournament(sem, full_initial, actions)
    raise AssertionError(f"无独立参考：{base}")


def _full_spec(base, semantics, full_initial):
    spec = copy.deepcopy(_spec(base))
    spec["semantics"].update(copy.deepcopy(semantics))
    spec["initial_state"] = copy.deepcopy(full_initial)
    ext.contracts.validate_teaching_spec(spec)
    return spec


def _check_case(base, semantics, inputs, actions, *, expect_reset_terminal=False):
    template = _spec(base)
    full = _full_initial(base, semantics, inputs)
    spec = ext.derive_spec(template, semantics, inputs)
    assert spec["initial_state"] == full
    full_spec = _full_spec(base, semantics, full)
    assert ext.contracts.teaching_spec_digest(spec) == ext.contracts.teaching_spec_digest(full_spec)
    trace = vts.evaluate_teaching_spec(spec, actions)
    ext.contracts.validate_semantic_trace(trace, spec)
    merged = _merged_semantics(base, semantics)
    ref = _reference(base, merged, full, actions)
    assert trace["initial_state"] == ref["initial_state"]
    assert len(trace["steps"]) == len(ref["steps"])
    for index, (step, expected) in enumerate(zip(trace["steps"], ref["steps"]), 1):
        assert step["index"] == index
        assert step["accepted"] is expected["accepted"]
        assert step["state"] == expected["state"]
    assert trace["terminal_state"] == ref["terminal_state"]
    assert trace.get("violations", []) == ref["violations"]
    full_trace = vts.evaluate_teaching_spec(full_spec, actions)
    assert full_trace == trace
    checks = vts.independent_property_checks(spec, trace)
    assert all(item["holds"] for item in checks), [item for item in checks if not item["holds"]]
    if expect_reset_terminal or (actions and actions[-1]["action"] == "reset"):
        assert trace["terminal_state"] == trace["initial_state"]
        if actions:
            reset_step = trace["steps"][-1]
            assert reset_step["action"] == "reset" and reset_step["accepted"] is True
    return spec, trace, ref


# 以下为独立参考与生成器之后的测试。


def test_field_categories_partition_templates_and_total_counts():
    seven_fields = sum(len(_spec(base)["initial_state"]) for base in SEVEN)
    seven_required = sum(len(FIELD_CATEGORIES[base]["required_seed"]) for base in SEVEN)
    assert seven_fields == 83
    assert seven_required == 9
    for base, category in FIELD_CATEGORIES.items():
        fields = list(_spec(base)["initial_state"])
        grouped = (
            category["required_seed"]
            + category["derived"]
            + list(category["defaulted"])
        )
        assert sorted(grouped) == sorted(fields), base
        assert len(set(grouped)) == len(grouped), base
        assert set(category["hard_required"]) <= set(category["required_seed"]), base
        assert set(category["required_seed"]).isdisjoint(category["defaulted"]), base
        assert set(category["required_seed"]).isdisjoint(category["derived"]), base
        assert set(category["derived"]).isdisjoint(category["defaulted"]), base
    assert set(FIELD_CATEGORIES["sorting_stability"]["hard_required"]) == {"keys", "labels"}
    assert set(FIELD_CATEGORIES["graph_bfs"]["hard_required"]) == {"adjacency"}
    assert set(FIELD_CATEGORIES["editable_tree_alt"]["hard_required"]) == {"root", "nodes"}
    assert set(FIELD_CATEGORIES["tournament_tree"]["hard_required"]) == {"leaves"}


@pytest.mark.parametrize("base", ALL_TEMPLATE_IDS)
def test_compact_seed_reconstructs_independent_initial_state(base):
    template = _spec(base)
    compact = _compact_seed(base, template)
    semantics = {}
    derived = ext.derive_spec(template, semantics, compact)
    expected = _full_initial(base, semantics, compact)
    assert derived["initial_state"] == expected
    assert ext.contracts.teaching_spec_digest(derived) == ext.contracts.teaching_spec_digest(template)
    category = FIELD_CATEGORIES.get(base)
    if category:
        for field, default in category["defaulted"].items():
            assert derived["initial_state"][field] == default, (base, field)


@pytest.mark.parametrize("base", [
    "sorting_stability", "graph_bfs", "graph_dfs",
    "editable_tree_alt", "editable_binary_tree", "tournament_tree",
])
def test_strict_families_reject_missing_required_seed(base):
    template = _spec(base)
    seed = _compact_seed(base, template)
    with pytest.raises(ValueError):
        ext.derive_spec(template, {}, {})
    for key in seed:
        partial = {k: copy.deepcopy(v) for k, v in seed.items() if k != key}
        with pytest.raises(ValueError):
            ext.derive_spec(template, {}, partial)


def test_hash_and_recursion_derive_without_initial_inputs():
    for base in ("hash_table_tombstone", "recursion_factorial", "recursion_call_return"):
        template = _spec(base)
        derived = ext.derive_spec(template, {}, {})
        assert derived["initial_state"] == _full_initial(base, {}, {})
        assert ext.contracts.teaching_spec_digest(derived) == ext.contracts.teaching_spec_digest(template)


@pytest.mark.parametrize("base,seed", [
    ("circular_queue", {"items": [1, 2]}),
    ("shared_stack", {"stack_a": ["A"], "stack_b": ["B"]}),
    ("two_stack_queue", {"in_stack": ["A"], "out_stack": ["B"]}),
])
def test_missing_required_seed_is_rejected_for_linear_and_multistack(base, seed):
    template = _spec(base)
    with pytest.raises(ValueError):
        ext.derive_spec(template, {}, {})
    for key in seed:
        partial = {k: copy.deepcopy(v) for k, v in seed.items() if k != key}
        with pytest.raises(ValueError):
            ext.derive_spec(template, {}, partial)


@pytest.mark.parametrize("base,semantics,inputs", [
    ("circular_queue", {}, {"items": [1, 2], "last_result": "oops"}),
    ("circular_queue", {}, {"items": [1, 2], "size": 2.0}),
    ("shared_stack", {}, {"stack_a": ["A"], "stack_b": ["B"], "last_result": 123}),
    ("shared_stack", {}, {"stack_a": [], "stack_b": [], "last_result": True}),
    ("sorting_stability", {}, {"keys": [1], "labels": ["a"], "compare_count": 0.0}),
    ("hash_table_tombstone", {"capacity": 3}, {"size": 0.0}),
    ("editable_tree_alt", {}, {
        "root": "A", "nodes": {"A": {"left": None, "right": None}}, "last_deleted": 7,
    }),
])
def test_wrong_typed_initial_result_is_rejected(base, semantics, inputs):
    with pytest.raises(ValueError):
        ext.derive_spec(_spec(base), semantics, inputs)


def test_ring_to_list_mode_switch_with_stale_ring_fields_is_rejected():
    inputs = {
        "items": [1, 2], "slots": [1, 2, None], "head": 0,
        "tail": 2, "count": 2, "wrap_count": 0,
    }
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("circular_queue"), {"storage": "list"}, inputs)


def test_non_default_initial_results_and_transfer_count():
    spec, trace, _ = _check_case(
        "circular_queue", {"capacity": 4},
        {"items": [2, 4], "last_result": -7},
        [action("peek_front"), action("push_rear", value=9), action("pop_front"), action("reset")],
    )
    assert spec["initial_state"]["last_result"] == -7
    assert trace["terminal_state"]["last_result"] == -7

    spec, trace, _ = _check_case(
        "shared_stack", {"capacity": 4},
        {"stack_a": ["A"], "stack_b": ["B", "C"], "last_result": "top"},
        [action("peek_a"), action("pop_b"), action("push_a", value="D"), action("reset")],
    )
    assert spec["initial_state"]["last_result"] == "top"
    assert trace["terminal_state"]["last_result"] == "top"

    spec, trace, _ = _check_case(
        "two_stack_queue", {"capacity": 4},
        {"in_stack": ["A", "B"], "out_stack": ["C"], "transfer_count": 3, "last_result": "C"},
        [action("enqueue", value="D"), action("dequeue"), action("peek_front"), action("reset")],
    )
    assert spec["initial_state"]["transfer_count"] == 3
    assert trace["terminal_state"]["transfer_count"] == 3
    assert any(step["state"]["transfer_count"] > 3 for step in trace["steps"][:-1])

    with pytest.raises(ValueError):
        ext.derive_spec(_spec("two_stack_queue"), {"capacity": 4},
                        {"in_stack": ["A"], "out_stack": [], "transfer_count": -1})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("two_stack_queue"), {"capacity": 4},
                        {"in_stack": ["A"], "out_stack": [], "transfer_count": True})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("hash_table_tombstone"), {"capacity": 3}, {"last_result": "x"})


def test_empty_structures_accept_derivation_and_reject_empty_operations():
    spec, trace, _ = _check_case(
        "circular_queue", {"capacity": 3}, {"items": []},
        [action("pop_front"), action("peek_front"), action("reset")],
    )
    assert spec["initial_state"]["slots"] == [None, None, None]
    assert spec["initial_state"]["tail"] == 0 and spec["initial_state"]["count"] == 0
    assert [v["code"] for v in trace["violations"]] == ["empty_removal_rejected"] * 2

    spec, trace, _ = _check_case(
        "shared_stack", {"capacity": 2}, {"stack_a": [], "stack_b": []},
        [action("pop_a"), action("peek_b"), action("push_a", value="X"), action("pop_a"), action("reset")],
    )
    assert spec["initial_state"]["top_a"] == -1
    assert spec["initial_state"]["top_b"] == 2
    assert [v["code"] for v in trace["violations"]] == ["empty_removal_rejected"] * 2

    spec, trace, _ = _check_case(
        "two_stack_queue", {"capacity": 2}, {"in_stack": [], "out_stack": []},
        [action("dequeue"), action("peek_front"), action("enqueue", value="X"),
         action("dequeue"), action("reset")],
    )
    assert spec["initial_state"]["items"] == []
    assert [v["code"] for v in trace["violations"]] == ["empty_removal_rejected"] * 2

    spec, trace, _ = _check_case(
        "hash_table_tombstone", {"capacity": 3}, {},
        [action("find", key=0), action("delete", key=1), action("insert", key=0, value="x"),
         action("find", key=0), action("reset")],
    )
    assert spec["initial_state"]["states"] == ["empty"] * 3
    assert spec["initial_state"]["keys"] == [None] * 3
    assert [v["code"] for v in trace["violations"]] == ["key_not_found"] * 2


def test_single_element_structures_and_done_rejection():
    spec, trace, _ = _check_case(
        "sorting_stability", {"algorithm": "selection"}, {"keys": [5], "labels": ["z"]},
        [action("advance"), action("reset")],
    )
    assert spec["initial_state"]["done"] is True and spec["initial_state"]["is_sorted"] is True
    assert trace["steps"][0]["accepted"] is False
    assert trace["violations"] == [{"code": "already_finished", "step": 1}]

    spec, trace, _ = _check_case(
        "sorting_stability", {"algorithm": "insertion"}, {"keys": [5], "labels": ["z"]},
        [action("advance"), action("reset")],
    )
    assert spec["initial_state"]["done"] is True

    spec, trace, _ = _check_case(
        "graph_bfs", {"start": "A"}, {"adjacency": {"A": []}},
        [action("advance"), action("advance"), action("reset")],
    )
    assert trace["steps"][0]["state"]["visited"] == ["A"]
    assert trace["steps"][0]["state"]["done"] is True
    assert trace["violations"] == [{"code": "already_finished", "step": 2}]

    spec, trace, _ = _check_case(
        "editable_tree_alt", {},
        {"root": "R", "nodes": {"R": {"left": None, "right": None}}},
        [action("insert_child", parent="R", side="left", label="S"),
         action("delete_leaf", label="R"), action("delete_leaf", label="S"), action("reset")],
    )
    assert spec["initial_state"]["preorder"] == ["R"]
    assert spec["initial_state"]["node_count"] == 1
    assert trace["violations"] == [{"code": "delete_root_rejected", "step": 2}]

    spec, trace, _ = _check_case(
        "tournament_tree", {},
        {"leaves": [5]},
        [action("update_leaf", index=0, value=9), action("update_leaf", index=1, value=1),
         action("reset")],
    )
    assert spec["initial_state"]["winner_value"] == 5
    assert trace["steps"][0]["state"]["winner_value"] == 9
    assert trace["violations"] == [{"code": "index_out_of_range", "step": 2}]


def test_full_capacity_duplicate_elements_and_reset():
    spec, trace, _ = _check_case(
        "circular_queue", {"capacity": 4}, {"items": [1, 1, 2, 4]},
        [action("push_rear", value=5), action("pop_front"), action("peek_front"), action("reset")],
    )
    assert spec["initial_state"]["count"] == 4 and spec["initial_state"]["tail"] == 0
    assert trace["violations"] == [{"code": "capacity_full", "step": 1}]
    assert trace["steps"][1]["state"]["items"] == [1, 2, 4]
    assert trace["steps"][2]["state"]["last_result"] == 1

    spec, trace, _ = _check_case(
        "shared_stack", {"capacity": 4}, {"stack_a": ["A", "A"], "stack_b": ["B", "B"]},
        [action("push_a", value="X"), action("push_b", value="Y"), action("pop_a"),
         action("peek_b"), action("reset")],
    )
    assert spec["initial_state"]["slots"] == ["A", "A", "B", "B"]
    assert trace["violations"] == [{"code": "capacity_full", "step": 1},
                                   {"code": "capacity_full", "step": 2}]

    spec, trace, _ = _check_case(
        "two_stack_queue", {"capacity": 3}, {"in_stack": ["A", "A"], "out_stack": ["B"]},
        [action("enqueue", value="C"), action("dequeue"), action("enqueue", value="C"),
         action("peek_front"), action("reset")],
    )
    assert trace["violations"] == [{"code": "capacity_full", "step": 1}]

    spec, trace, _ = _check_case(
        "hash_table_tombstone", {"capacity": 3}, {},
        [action("insert", key=0, value="a"), action("insert", key=3, value="b"),
         action("insert", key=6, value="c"), action("insert", key=9, value="d"),
         action("delete", key=3), action("insert", key=9, value="d"),
         action("insert", key=0, value="e"), action("find", key=9), action("reset")],
    )
    assert trace["violations"] == [{"code": "capacity_full", "step": 4}]
    assert trace["steps"][5]["accepted"] is True
    assert trace["steps"][5]["state"]["size"] == 3
    assert trace["steps"][6]["state"]["size"] == 3
    assert trace["steps"][6]["state"]["last_action"] == "update"

    spec, trace, _ = _check_case(
        "editable_tree_alt", {"capacity": 3},
        {"root": "A", "nodes": {
            "A": {"left": "B", "right": "C"},
            "B": {"left": None, "right": None},
            "C": {"left": None, "right": None},
        }},
        [action("insert_child", parent="B", side="left", label="D"),
         action("insert_child", parent="C", side="left", label="B"),
         action("insert_child", parent="A", side="left", label="E"),
         action("delete_leaf", label="B"), action("delete_leaf", label="A"),
         action("delete_leaf", label="Z"), action("reset")],
    )
    assert trace["violations"] == [
        {"code": "node_limit_reached", "step": 1},
        {"code": "duplicate_label", "step": 2},
        {"code": "slot_occupied", "step": 3},
        {"code": "delete_root_rejected", "step": 5},
        {"code": "unknown_node", "step": 6},
    ]
    assert trace["steps"][3]["accepted"] is True
    assert trace["steps"][3]["state"]["last_deleted"] == "B"

    for algorithm in ("selection", "insertion"):
        _check_case(
            "sorting_stability", {"algorithm": algorithm},
            {"keys": [2, 2, 1, 2], "labels": ["a", "b", "c", "d"]},
            [action("advance") for _ in range(9)] + [action("reset")],
        )


def test_negative_values_and_recursion_bounds():
    _check_case(
        "circular_queue", {"capacity": 4}, {"items": [-3, 0, -3]},
        [action("push_rear", value=-5), action("peek_front"), action("pop_front"), action("reset")],
    )
    _check_case(
        "sorting_stability", {"algorithm": "insertion"},
        {"keys": [-1, -5, 0, -5], "labels": ["a", "b", "c", "d"]},
        [action("advance") for _ in range(10)] + [action("reset")],
    )
    spec, trace, _ = _check_case(
        "tournament_tree", {"min_value": -10, "max_value": 10},
        {"leaves": [-9, -9, 3, -10]},
        [action("update_leaf", index=1, value=-11), action("update_leaf", index=3, value=5),
         action("reset")],
    )
    assert spec["initial_state"]["winner_value"] == 3
    assert trace["violations"] == [{"code": "value_out_of_range", "step": 1}]
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("tournament_tree"), {}, {"leaves": [-1, 2]})

    spec, trace, _ = _check_case(
        "recursion_call_return",
        {"operation": "sum", "base_case": -3, "step": -1, "start_value": -1,
         "min_value": -6, "max_value": 1, "max_depth": 8},
        {"input_value": -1},
        [action("advance") for _ in range(6)]
        + [action("advance"), action("reset", value=-2), action("reset", value=2),
           action("reset")],
    )
    assert trace["steps"][5]["state"]["last_return"] == -6
    assert trace["steps"][6]["accepted"] is False
    assert trace["violations"] == [
        {"code": "already_finished", "step": 7},
        {"code": "parameter_out_of_range", "step": 9},
    ]
    assert trace["steps"][7]["state"]["input_value"] == -2

    _check_case(
        "recursion_call_return",
        {"operation": "sum", "base_case": 6, "step": 1, "start_value": 4,
         "min_value": 0, "max_value": 6, "max_depth": 8},
        {"input_value": 4},
        [action("advance") for _ in range(6)] + [action("reset")],
    )
    _check_case(
        "recursion_call_return",
        {"operation": "sum", "base_case": 0, "step": -1, "start_value": 0,
         "min_value": 0, "max_value": 6, "max_depth": 8},
        {"input_value": 0},
        [action("advance"), action("advance"), action("advance"), action("reset")],
    )


def test_graph_start_change_directed_and_disconnected():
    template = _spec("graph_bfs")
    original_digest = ext.contracts.teaching_spec_digest(template)
    spec, trace, _ = _check_case(
        "graph_bfs", {"start": "C"},
        {"adjacency": copy.deepcopy(template["initial_state"]["adjacency"])},
        [action("advance") for _ in range(8)] + [action("reset")],
    )
    assert spec["initial_state"]["start"] == "C"
    assert spec["initial_state"]["frontier"] == ["C"]
    assert trace["steps"][0]["state"]["visited"] == ["C"]
    assert ext.contracts.teaching_spec_digest(template) == original_digest

    _check_case(
        "graph_dfs", {"start": "D"},
        {"adjacency": copy.deepcopy(template["initial_state"]["adjacency"])},
        [action("advance") for _ in range(8)] + [action("reset")],
    )

    directed = {"A": ["B", "C"], "B": ["D"], "C": ["D"], "D": []}
    for base in ("graph_bfs", "graph_dfs"):
        spec, trace, _ = _check_case(
            base, {"directed": True, "start": "A"},
            {"adjacency": directed},
            [action("advance") for _ in range(6)] + [action("reset")],
        )
        assert spec["initial_state"]["directed"] is True
        assert trace["steps"][-2]["state"]["done"] is True
        assert trace["steps"][-2]["state"]["visited"] == ["A", "B", "C", "D"] if base == "graph_bfs" else True
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("graph_bfs"), {}, {"adjacency": directed})

    disconnected = {"A": ["B"], "B": ["A"], "C": ["D"], "D": ["C", "E"], "E": ["D"]}
    spec, trace, _ = _check_case(
        "graph_bfs", {"start": "A"}, {"adjacency": disconnected},
        [action("advance") for _ in range(4)] + [action("reset")],
    )
    assert trace["steps"][1]["state"]["visited"] == ["A", "B"]
    assert trace["steps"][1]["state"]["done"] is True
    assert trace["steps"][1]["state"]["frontier"] == []
    assert trace["violations"] == [{"code": "already_finished", "step": 3},
                                   {"code": "already_finished", "step": 4}]

    _check_case(
        "graph_dfs", {"start": "C"}, {"adjacency": disconnected},
        [action("advance") for _ in range(6)] + [action("reset")],
    )
    _check_case(
        "graph_bfs", {"directed": True, "start": "C"},
        {"adjacency": {"A": ["B"], "B": ["A"], "C": ["D"], "D": []}},
        [action("advance") for _ in range(4)] + [action("reset")],
    )


def test_tree_structures_traversals_and_capacity():
    balanced = {
        "A": {"left": "B", "right": "C"},
        "B": {"left": "D", "right": "E"},
        "C": {"left": "F", "right": "G"},
        "D": {"left": None, "right": None},
        "E": {"left": None, "right": None},
        "F": {"left": None, "right": None},
        "G": {"left": None, "right": None},
    }
    spec, trace, _ = _check_case(
        "editable_tree_alt", {"capacity": 8},
        {"root": "A", "nodes": balanced},
        [action("insert_child", parent="D", side="left", label="H"),
         action("delete_leaf", label="H"), action("delete_leaf", label="D"),
         action("delete_leaf", label="B"), action("reset")],
    )
    assert spec["initial_state"]["preorder"] == ["A", "B", "D", "E", "C", "F", "G"]
    assert spec["initial_state"]["inorder"] == ["D", "B", "E", "A", "F", "C", "G"]
    assert spec["initial_state"]["postorder"] == ["D", "E", "B", "F", "G", "C", "A"]
    assert trace["violations"] == [{"code": "non_leaf_delete_rejected", "step": 4}]

    skewed = {
        "R": {"left": "S", "right": None},
        "S": {"left": "T", "right": None},
        "T": {"left": None, "right": None},
    }
    _check_case(
        "editable_binary_tree", {"capacity": 6},
        {"root": "R", "nodes": skewed},
        [action("insert_child", parent="T", side="right", label="U"),
         action("delete_leaf", label="U"), action("reset")],
    )
    _check_case(
        "editable_tree_alt", {"capacity": "unbounded"},
        {"root": "R", "nodes": {"R": {"left": None, "right": None}}},
        [action("insert_child", parent="R", side="left", label="S"),
         action("delete_leaf", label="S"), action("reset")],
    )
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("editable_tree_alt"), {"capacity": 2},
                        {"root": "A", "nodes": {
                            "A": {"left": "B", "right": None},
                            "B": {"left": "C", "right": None},
                            "C": {"left": None, "right": None},
                        }})


def test_recursion_structures_sum_product_depth_and_reset():
    spec, trace, _ = _check_case(
        "recursion_factorial", {},
        {},
        [action("advance") for _ in range(8)] + [action("advance"), action("reset")],
    )
    assert trace["steps"][7]["state"]["last_return"] == 24
    assert trace["steps"][7]["state"]["finished"] is True
    assert trace["violations"] == [{"code": "already_finished", "step": 9}]

    spec, trace, _ = _check_case(
        "recursion_call_return", {},
        {},
        [action("advance") for _ in range(8)] + [action("reset")],
    )
    assert trace["steps"][7]["state"]["last_return"] == 6
    assert spec["initial_state"]["input_value"] == 3

    with pytest.raises(ValueError):
        ext.derive_spec(_spec("recursion_call_return"), {"max_depth": 3}, {})
    spec, _, _ = _check_case(
        "recursion_call_return", {"max_depth": 4},
        {}, [action("advance"), action("reset")],
    )
    assert spec["initial_state"]["input_value"] == 3
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("recursion_call_return"), {"start_value": 20, "max_value": 30}, {})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("recursion_call_return"), {"step": 0}, {})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("recursion_call_return"), {"base_case": "0"}, {})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("recursion_call_return"), {"min_value": 5, "max_value": 2}, {})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("recursion_call_return"), {"max_depth": 33}, {})


def test_tournament_structures_ties_bounds_and_full_leaves():
    spec, trace, _ = _check_case(
        "tournament_tree", {},
        {"leaves": [3, 7, 7, 1]},
        [action("update_leaf", index=1, value=8), action("update_leaf", index=2, value=1),
         action("reset")],
    )
    assert spec["initial_state"]["winner_value"] == 7
    assert spec["initial_state"]["winner_index"] == 1
    assert trace["steps"][0]["state"]["winner_value"] == 8
    assert trace["steps"][0]["state"]["winner_index"] == 1

    leaves = list(range(32))
    spec, trace, _ = _check_case(
        "tournament_tree", {},
        {"leaves": leaves},
        [action("update_leaf", index=31, value=0), action("reset")],
    )
    assert spec["initial_state"]["winner_value"] == 31
    assert spec["initial_state"]["winner_index"] == 31
    assert trace["steps"][0]["state"]["winner_value"] == 30
    assert trace["steps"][0]["state"]["winner_index"] == 30
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("tournament_tree"), {}, {"leaves": []})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("tournament_tree"), {}, {"leaves": list(range(33))})


def test_full_initial_state_inputs_are_accepted_without_override():
    for base in ALL_TEMPLATE_IDS:
        template = _spec(base)
        derived = ext.derive_spec(template, {}, copy.deepcopy(template["initial_state"]))
        assert ext.contracts.teaching_spec_digest(derived) == ext.contracts.teaching_spec_digest(template)
    ring = _spec("circular_queue")
    with pytest.raises(ValueError):
        ext.derive_spec(ring, {}, {"items": [1], "initial_items": [2]})
    tree = _spec("editable_tree_alt")
    with pytest.raises(ValueError):
        ext.derive_spec(tree, {}, {
            "root": "A", "nodes": {"A": {"left": None, "right": None}},
            "initial_root": "B",
        })
    graph = _spec("graph_bfs")
    adjacency = copy.deepcopy(graph["initial_state"]["adjacency"])
    other = {"A": ["B"], "B": ["A"]}
    with pytest.raises(ValueError):
        ext.derive_spec(graph, {}, {"adjacency": adjacency, "initial_adjacency": other})


def test_conflicting_derived_fields_are_rejected():
    seed = {
        "circular_queue": {"items": [1, 2]},
        "shared_stack": {"stack_a": ["A"], "stack_b": ["B"]},
        "two_stack_queue": {"in_stack": ["A"], "out_stack": []},
        "sorting_stability": {"keys": [2, 1], "labels": ["a", "b"]},
        "hash_table_tombstone": {},
        "graph_bfs": {"adjacency": {"A": ["B"], "B": ["A"]}},
        "graph_dfs": {"adjacency": {"A": ["B"], "B": ["A"]}},
        "editable_tree_alt": {"root": "A", "nodes": {
            "A": {"left": "B", "right": None},
            "B": {"left": None, "right": None},
        }},
        "recursion_factorial": {},
        "tournament_tree": {"leaves": [3, 1]},
    }
    conflicts = [
        ("circular_queue", {"capacity": 3}, {"size": 3}),
        ("circular_queue", {"capacity": 3}, {"slots": [1, 2, 5]}),
        ("circular_queue", {"capacity": 3}, {"head": 1}),
        ("circular_queue", {"capacity": 3}, {"tail": 1}),
        ("circular_queue", {"capacity": 3}, {"count": True}),
        ("circular_queue", {"capacity": 3}, {"wrap_count": 1}),
        ("circular_queue", {"capacity": 3}, {"unexpected": 1}),
        ("shared_stack", {"capacity": 3}, {"slots": ["A", "B", None]}),
        ("shared_stack", {"capacity": 3}, {"size_a": 2}),
        ("shared_stack", {"capacity": 3}, {"top_a": 1}),
        ("shared_stack", {"capacity": 3}, {"top_b": 1}),
        ("shared_stack", {"capacity": 3}, {"initial_slots": ["B", None, "A"]}),
        ("shared_stack", {"capacity": 3}, {"count": 1}),
        ("two_stack_queue", {"capacity": 3}, {"items": ["B", "A"]}),
        ("two_stack_queue", {"capacity": 3}, {"size": 2}),
        ("two_stack_queue", {"capacity": 3}, {"in_size": 0}),
        ("two_stack_queue", {"capacity": 3}, {"out_size": 1}),
        ("two_stack_queue", {"capacity": 3}, {"count": 0}),
        ("two_stack_queue", {"capacity": 3}, {"initial_in_stack": []}),
        ("sorting_stability", {}, {"size": 3}),
        ("sorting_stability", {}, {"algorithm": "insertion"}),
        ("sorting_stability", {}, {"done": True}),
        ("sorting_stability", {}, {"is_sorted": True}),
        ("sorting_stability", {}, {"compare_count": 1}),
        ("sorting_stability", {}, {"swap_count": 1}),
        ("sorting_stability", {}, {"last_action": "compare"}),
        ("sorting_stability", {}, {"pass_index": 1}),
        ("sorting_stability", {}, {"cursor": 2}),
        ("sorting_stability", {}, {"min_index": 1}),
        ("sorting_stability", {}, {"initial_keys": [1, 2]}),
        ("sorting_stability", {}, {"initial_labels": ["b", "a"]}),
        ("hash_table_tombstone", {"capacity": 3}, {"capacity": 4}),
        ("hash_table_tombstone", {"capacity": 3}, {"states": ["occupied", "empty", "empty"]}),
        ("hash_table_tombstone", {"capacity": 3}, {"keys": [0, None, None]}),
        ("hash_table_tombstone", {"capacity": 3}, {"values": ["x", None, None]}),
        ("hash_table_tombstone", {"capacity": 3}, {"size": 1}),
        ("hash_table_tombstone", {"capacity": 3}, {"tombstone_count": 1}),
        ("hash_table_tombstone", {"capacity": 3}, {"last_result": "x"}),
        ("hash_table_tombstone", {"capacity": 3}, {"last_action": "insert"}),
        ("hash_table_tombstone", {"capacity": 3}, {"probes": [0]}),
        ("hash_table_tombstone", {"capacity": 3}, {"probe_count": 1}),
        ("hash_table_tombstone", {"capacity": 3}, {"initial_states": ["occupied"] * 3}),
        ("graph_bfs", {}, {"start": "B"}),
        ("graph_bfs", {}, {"traversal": "dfs"}),
        ("graph_bfs", {}, {"directed": True}),
        ("graph_bfs", {}, {"frontier": ["B"]}),
        ("graph_bfs", {}, {"visited": ["A"]}),
        ("graph_bfs", {}, {"last_visited": "A"}),
        ("graph_bfs", {}, {"step_count": 1}),
        ("graph_bfs", {}, {"done": True}),
        ("graph_bfs", {}, {"initial_frontier": ["B"]}),
        ("graph_bfs", {}, {"initial_visited": ["A"]}),
        ("graph_bfs", {}, {"initial_adjacency": {"A": [], "B": ["A"]}}),
        ("editable_tree_alt", {}, {"node_count": 3}),
        ("editable_tree_alt", {}, {"preorder": ["A"]}),
        ("editable_tree_alt", {}, {"inorder": ["A", "B"]}),
        ("editable_tree_alt", {}, {"postorder": ["A"]}),
        ("editable_tree_alt", {}, {"initial_root": "B"}),
        ("editable_tree_alt", {}, {"initial_nodes": {"A": {"left": None, "right": None}}}),
        ("editable_tree_alt", {}, {"initial_node_count": 1}),
        ("recursion_factorial", {}, {"input_value": 5}),
        ("recursion_factorial", {}, {"call_stack": [4]}),
        ("recursion_factorial", {}, {"current": 4}),
        ("recursion_factorial", {}, {"phase": "descending"}),
        ("recursion_factorial", {}, {"last_return": 1}),
        ("recursion_factorial", {}, {"last_return_from": 1}),
        ("recursion_factorial", {}, {"finished": True}),
        ("recursion_factorial", {}, {"initial_value": 5}),
        ("recursion_factorial", {}, {"initial_operation": "sum"}),
        ("tournament_tree", {}, {"winner_value": 1}),
        ("tournament_tree", {}, {"winner_index": 1}),
        ("tournament_tree", {}, {"initial_leaves": [1, 3]}),
    ]
    for base, semantic_override, extra in conflicts:
        inputs = copy.deepcopy(seed[base])
        inputs.update(copy.deepcopy(extra))
        with pytest.raises(ValueError):
            ext.derive_spec(_spec(base), semantic_override, inputs)


@pytest.mark.parametrize("base", [
    "circular_queue", "hash_table_tombstone", "shared_stack", "editable_tree_alt",
])
@pytest.mark.parametrize("capacity", [0, -1, True, False, 65, "4", 1.5, None])
def test_invalid_capacity_rejected(base, capacity):
    inputs = {
        "circular_queue": {"items": []},
        "hash_table_tombstone": {},
        "shared_stack": {"stack_a": [], "stack_b": []},
        "editable_tree_alt": {"root": "A", "nodes": {"A": {"left": None, "right": None}}},
    }[base]
    with pytest.raises(ValueError):
        ext.derive_spec(_spec(base), {"capacity": capacity}, inputs)


def test_capacity_and_size_limits_boundaries():
    _check_case("circular_queue", {"capacity": 1}, {"items": []},
                [action("push_rear", value=1), action("push_rear", value=2), action("reset")])
    _check_case("circular_queue", {"capacity": 64}, {"items": list(range(64))},
                [action("push_rear", value=99), action("reset")])
    _check_case("shared_stack", {"capacity": 64}, {"stack_a": ["x"] * 64, "stack_b": []},
                [action("push_b", value="y"), action("reset")])
    _check_case("two_stack_queue", {"capacity": 64},
                {"in_stack": ["x"] * 64, "out_stack": []},
                [action("enqueue", value="y"), action("reset")])
    _check_case("hash_table_tombstone", {"capacity": 1}, {},
                [action("insert", key=5, value="a"), action("insert", key=6, value="b"), action("reset")])
    _check_case("hash_table_tombstone", {"capacity": 32}, {},
                [action("insert", key=63, value="a"), action("find", key=63), action("reset")])
    _check_case("editable_tree_alt", {"capacity": 1},
                {"root": "A", "nodes": {"A": {"left": None, "right": None}}},
                [action("insert_child", parent="A", side="left", label="B"), action("reset")])
    _check_case("sorting_stability", {"algorithm": "selection"},
                {"keys": list(range(16, 0, -1)), "labels": [f"l{i}" for i in range(16)]},
                [action("advance") for _ in range(20)] + [action("reset")])
    graph16 = {vertex: [] for vertex in list("ABCDEFGHIJKLMNOP")}
    _check_case("graph_bfs", {"start": "A"}, {"adjacency": graph16},
                [action("advance"), action("advance"), action("reset")])

    with pytest.raises(ValueError):
        ext.derive_spec(_spec("circular_queue"), {"capacity": 3}, {"items": [1, 2, 3, 4]})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("shared_stack"), {"capacity": 3},
                        {"stack_a": ["A", "B"], "stack_b": ["C", "D"]})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("two_stack_queue"), {"capacity": 3},
                        {"in_stack": ["A", "B"], "out_stack": ["C", "D"]})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("sorting_stability"), {},
                        {"keys": list(range(17)), "labels": [f"l{i}" for i in range(17)]})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("sorting_stability"), {}, {"keys": [], "labels": []})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("graph_bfs"), {"start": "A"},
                        {"adjacency": {v: [] for v in list("ABCDEFGHIJKLMNOPQ")}})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("hash_table_tombstone"), {"capacity": 33}, {})


def test_error_types_rejected():
    bad_cases = [
        ("circular_queue", {}, {"items": "12"}),
        ("circular_queue", {}, {"items": ["1"]}),
        ("circular_queue", {}, {"items": [float("inf")]}),
        ("circular_queue", {}, {"items": [float("nan")]}),
        ("shared_stack", {}, {"stack_a": "A", "stack_b": []}),
        ("shared_stack", {}, {"stack_a": [1], "stack_b": []}),
        ("shared_stack", {}, {"stack_a": ["x" * 65], "stack_b": []}),
        ("two_stack_queue", {}, {"in_stack": "A", "out_stack": []}),
        ("two_stack_queue", {}, {"in_stack": ["A"], "out_stack": [1]}),
        ("two_stack_queue", {}, {"in_stack": [], "out_stack": [], "transfer_count": 1.5}),
        ("sorting_stability", {}, {"keys": "ab", "labels": "ab"}),
        ("sorting_stability", {}, {"keys": [1], "labels": []}),
        ("sorting_stability", {}, {"keys": [float("inf")], "labels": ["a"]}),
        ("sorting_stability", {}, {"keys": [float("nan")], "labels": ["a"]}),
        ("sorting_stability", {}, {"keys": [1], "labels": [1]}),
        ("sorting_stability", {}, {"keys": [1], "labels": [""]}),
        ("sorting_stability", {}, {"keys": [1], "labels": ["x" * 65]}),
        ("hash_table_tombstone", {"hash": "mul"}, {}),
        ("hash_table_tombstone", {"collision": "chaining"}, {}),
        ("hash_table_tombstone", {"deleted": "clear"}, {}),
        ("graph_bfs", {}, {"adjacency": "A"}),
        ("graph_bfs", {}, {"adjacency": {}}),
        ("graph_bfs", {}, {"adjacency": {"A": None}}),
        ("graph_bfs", {}, {"adjacency": {1: []}}),
        ("graph_bfs", {}, {"adjacency": {"A": [1]}}),
        ("graph_bfs", {}, {"adjacency": {"A": [""]}}),
        ("graph_bfs", {}, {"adjacency": {"A": ["B"], "B": ["A", "A"]}}),
        ("graph_bfs", {}, {"adjacency": {"A": ["C", "B"], "B": ["A"], "C": ["A"]}}),
        ("graph_bfs", {}, {"adjacency": {"A": ["A"]}}),
        ("graph_bfs", {}, {"adjacency": {"A": ["B"], "B": []}}),
        ("graph_bfs", {}, {"adjacency": {"A": ["B"]}}),
        ("editable_tree_alt", {}, {"root": "A", "nodes": []}),
        ("editable_tree_alt", {}, {"root": 1, "nodes": {"A": {"left": None, "right": None}}}),
        ("editable_tree_alt", {}, {"root": "A", "nodes": {}}),
        ("editable_tree_alt", {}, {"root": "A", "nodes": {"A": {"left": None}}}),
        ("editable_tree_alt", {}, {"root": "A", "nodes": {"A": {"left": None, "right": None, "x": 1}}}),
        ("editable_tree_alt", {}, {"root": "A", "nodes": {"A": {"left": "B", "right": None}}}),
        ("editable_tree_alt", {"capacity": 10}, {
            "root": "A", "nodes": {
                "A": {"left": "B", "right": "C"},
                "B": {"left": "D", "right": None},
                "C": {"left": "D", "right": None},
                "D": {"left": None, "right": None},
            },
        }),
        ("editable_tree_alt", {"capacity": 10}, {
            "root": "A", "nodes": {
                "A": {"left": "B", "right": None},
                "B": {"left": "A", "right": None},
            },
        }),
        ("tournament_tree", {}, {"leaves": "1"}),
        ("tournament_tree", {}, {"leaves": [True]}),
        ("tournament_tree", {}, {"leaves": [float("nan")]}),
        ("tournament_tree", {}, {"leaves": [float("inf")]}),
        ("tournament_tree", {}, {"leaves": ["1"]}),
        ("tournament_tree", {}, {"leaves": [101]}),
        ("recursion_call_return", {"operation": "mul"}, {}),
        ("recursion_call_return", {"base_case": "0"}, {}),
        ("recursion_call_return", {"base_case": True}, {}),
        ("recursion_call_return", {"step": "1"}, {}),
        ("recursion_call_return", {"start_value": "3"}, {}),
        ("recursion_call_return", {"max_depth": "8"}, {}),
        ("recursion_call_return", {"max_depth": 0}, {}),
        ("recursion_call_return", {"max_depth": 33}, {}),
        ("recursion_call_return", {"min_value": "0"}, {}),
        ("recursion_call_return", {"max_value": 1.5}, {}),
        ("recursion_call_return", {"min_value": 5, "max_value": 2}, {}),
        ("tournament_tree", {"operation": "min"}, {}),
        ("tournament_tree", {"tie": "rightmost"}, {}),
        ("tournament_tree", {"min_value": 5, "max_value": 2}, {}),
        ("circular_queue", {"front": "left", "rear": "left"}, {}),
        ("circular_queue", {"front": "middle"}, {}),
        ("circular_queue", {"empty_removal": "keep"}, {}),
        ("circular_queue", {"storage": "deque"}, {}),
        ("circular_queue", {"storage": "ring", "capacity": "unbounded"}, {}),
        ("shared_stack", {"mode": "other"}, {}),
        ("shared_stack", {"elements": ["object"]}, {}),
        ("editable_tree_alt", {"tree_kind": "nary"}, {}),
        ("editable_tree_alt", {"children": ["left", "up"]}, {}),
        ("editable_tree_alt", {"traversal_fields": ["preorder", "inorder"]}, {}),
        ("graph_bfs", {"traversal": "order"}, {}),
        ("graph_bfs", {"directed": "true"}, {}),
        ("graph_bfs", {"neighbor_order": "descending"}, {}),
        ("graph_bfs", {"start": 1}, {}),
        ("graph_bfs", {"start": ""}, {}),
    ]
    for base, semantics, inputs in bad_cases:
        with pytest.raises(ValueError):
            ext.derive_spec(_spec(base), semantics, inputs)

    # 非法动作参数与引用在语义执行阶段拒绝。
    hash_spec = ext.derive_spec(_spec("hash_table_tombstone"), {"capacity": 3}, {})
    for bad_action in (
        action("insert", key=-1, value="x"),
        action("insert", key=0, value=""),
        action("insert", key=0, value="x" * 65),
        action("find", key=-2),
        action("delete", key="1"),
    ):
        with pytest.raises(ValueError):
            vts.evaluate_teaching_spec(hash_spec, [bad_action])
    sort_spec = ext.derive_spec(_spec("sorting_stability"), {}, {"keys": [1, 2], "labels": ["a", "b"]})
    with pytest.raises(ValueError):
        vts.evaluate_teaching_spec(sort_spec, [action("advance", extra=1)])
    with pytest.raises(ValueError):
        vts.evaluate_teaching_spec(sort_spec, [action("unknown")])


def test_cross_family_switch_rejected_and_same_family_allowed():
    families = [
        "linear_sequence", "multi_stack", "sorting", "hash_table",
        "graph", "tree", "recursion", "tournament_tree",
    ]
    for base in SEVEN:
        template = _spec(base)
        seed = _compact_seed(base, template)
        own = template["semantics"]["family"]
        for other in families:
            if other == own:
                continue
            with pytest.raises(ValueError, match="沿用模板语义族"):
                ext.derive_spec(template, {"family": other}, copy.deepcopy(seed))
        same = ext.derive_spec(template, {"family": own}, copy.deepcopy(seed))
        assert same["semantics"]["family"] == own
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("circular_queue"), {"family": "unknown"}, {"items": []})
    with pytest.raises(ValueError):
        ext.derive_spec(_spec("circular_queue"), {"family": 1}, {"items": []})
    # 同族语义参数切换合法：排序算法与图遍历方式。
    _check_case(
        "sorting_stability", {"algorithm": "insertion"},
        {"keys": [3, 1, 2], "labels": list("abc")},
        [action("advance") for _ in range(5)] + [action("reset")],
    )
    _check_case(
        "graph_bfs", {"traversal": "dfs", "start": "B"},
        {"adjacency": copy.deepcopy(_spec("graph_bfs")["initial_state"]["adjacency"])},
        [action("advance") for _ in range(8)] + [action("reset")],
    )


def test_template_and_call_arguments_not_mutated_and_no_cross_variant_pollution():
    for base in ALL_TEMPLATE_IDS:
        template = _spec(base)
        template_snapshot = copy.deepcopy(template)
        compact = _compact_seed(base, template)
        inputs_snapshot = copy.deepcopy(compact)
        semantics = copy.deepcopy(template["semantics"])
        semantics_snapshot = copy.deepcopy(semantics)
        first = ext.derive_spec(template, semantics, compact)
        first_snapshot = copy.deepcopy(first)
        assert template == template_snapshot
        assert compact == inputs_snapshot
        assert semantics == semantics_snapshot
        # 修改返回值及嵌套结构不得反向污染模板或调用参数。
        if "items" in first["initial_state"] and isinstance(first["initial_state"]["items"], list):
            first["initial_state"]["items"].append("mutated")
        if "stack_a" in first["initial_state"] and isinstance(first["initial_state"]["stack_a"], list):
            first["initial_state"]["stack_a"].append("mutated")
        if "nodes" in first["initial_state"] and isinstance(first["initial_state"]["nodes"], dict):
            first["initial_state"]["nodes"]["MUTATED"] = {"left": None, "right": None}
        if "adjacency" in first["initial_state"] and isinstance(first["initial_state"]["adjacency"], dict):
            first["initial_state"]["adjacency"]["MUTATED"] = []
        if "keys" in first["initial_state"] and isinstance(first["initial_state"]["keys"], list):
            first["initial_state"]["keys"].append(999)
        assert template == template_snapshot
        assert compact == inputs_snapshot
        assert semantics == semantics_snapshot
        second = ext.derive_spec(template, copy.deepcopy(semantics_snapshot), copy.deepcopy(compact))
        assert ext.contracts.teaching_spec_digest(second) == ext.contracts.teaching_spec_digest(first_snapshot)
        # 失败调用同样不得改动模板或参数。
        bad_inputs = copy.deepcopy(compact)
        bad_inputs["unexpected"] = 1
        with pytest.raises(ValueError):
            ext.derive_spec(template, semantics_snapshot, bad_inputs)
        assert template == template_snapshot
        assert semantics == semantics_snapshot

    ring = _spec("circular_queue")
    original_digest = ext.contracts.teaching_spec_digest(ring)
    first = ext.derive_spec(ring, {"capacity": 4}, {"items": [1, 2], "last_result": 9})
    second = ext.derive_spec(ring, {"capacity": 3}, {"items": [7, 8]})
    assert first["initial_state"]["items"] == [1, 2]
    assert first["initial_state"]["slots"] == [1, 2, None, None]
    assert second["initial_state"]["items"] == [7, 8]
    assert second["initial_state"]["slots"] == [7, 8, None]
    assert second["initial_state"]["last_result"] is None
    assert ext.contracts.teaching_spec_digest(ring) == original_digest
    assert ext.contracts.teaching_spec_digest(ext.derive_spec(ring, {"capacity": 4},
                                                               {"items": [1, 2], "last_result": 9})) == \
        ext.contracts.teaching_spec_digest(first)


def test_compact_and_full_seven_template_variants_equivalence():
    cases = [
        ("circular_queue", {"capacity": 5}, {"items": [3, 3, 8], "last_result": 8},
         [action("push_rear", value=4), action("peek_front"), action("pop_front"), action("reset")]),
        ("shared_stack", {"capacity": 5}, {"stack_a": ["A", "B"], "stack_b": ["C"], "last_result": "C"},
         [action("push_b", value="D"), action("pop_a"), action("peek_b"), action("reset")]),
        ("two_stack_queue", {"capacity": 5}, {"in_stack": ["A", "B"], "out_stack": ["C"], "transfer_count": 2},
         [action("enqueue", value="D"), action("dequeue"), action("peek_front"), action("reset")]),
        ("sorting_stability", {"algorithm": "insertion"},
         {"keys": [3, 1, 2, 1], "labels": ["a", "b", "c", "d"]},
         [action("advance") for _ in range(8)] + [action("reset")]),
        ("hash_table_tombstone", {"capacity": 4},
         {},
         [action("insert", key=5, value="v"), action("find", key=5), action("delete", key=5),
          action("insert", key=9, value="w"), action("reset")]),
        ("graph_bfs", {"directed": True, "start": "B"},
         {"adjacency": {"A": ["C"], "B": ["C"], "C": []}},
         [action("advance") for _ in range(4)] + [action("reset")]),
        ("graph_dfs", {"start": "B"},
         {"adjacency": {"A": ["B", "C"], "B": ["A"], "C": ["A"]}},
         [action("advance") for _ in range(5)] + [action("reset")]),
    ]
    for base, semantics, inputs, actions in cases:
        template = _spec(base)
        full_initial = _full_initial(base, semantics, inputs)
        full_spec = _full_spec(base, semantics, full_initial)
        compact_spec = ext.derive_spec(template, semantics, inputs)
        assert compact_spec["initial_state"] == full_spec["initial_state"]
        assert ext.contracts.teaching_spec_digest(compact_spec) == ext.contracts.teaching_spec_digest(full_spec)
        compact_trace = vts.evaluate_teaching_spec(compact_spec, actions)
        full_trace = vts.evaluate_teaching_spec(full_spec, actions)
        assert compact_trace == full_trace
        assert compact_trace["initial_state"] == vts.evaluate_teaching_spec(
            full_spec, [])["initial_state"]
        assert compact_trace["terminal_state"] == compact_trace["initial_state"]
        assert all(item["holds"] for item in vts.independent_property_checks(compact_spec, compact_trace))


# ------------------------- 固定种子变体生成 -------------------------


def _core_key(base, semantics, inputs):
    merged = _merged_semantics(base, semantics)
    return (
        base,
        json.dumps(merged, sort_keys=True, ensure_ascii=False),
        json.dumps(inputs, sort_keys=True, ensure_ascii=False),
    )


def _forbidden_existing_patterns():
    forbidden = set()
    for n in range(2, 14):
        labels = list("ABCDEFGHIJKLM"[:n])
        chain = {label: labels[i + 1:i + 2] for i, label in enumerate(labels)}
        forbidden.add(_core_key("circular_queue", {"capacity": n},
                                {"items": list(range(n - 1))}))
        forbidden.add(_core_key("shared_stack", {"capacity": n},
                                {"stack_a": labels[:-1], "stack_b": []}))
        forbidden.add(_core_key("hash_table_tombstone", {"capacity": n}, {}))
        forbidden.add(_core_key("sorting_stability", {},
                                {"keys": list(range(n, 0, -1)), "labels": labels}))
        forbidden.add(_core_key("graph_bfs", {"directed": True}, {"adjacency": chain}))
    return forbidden


def _build_variants():
    rng = random.Random(20261223)
    variants = []
    seen = set()
    forbidden = _forbidden_existing_patterns()

    def add(base, semantics, inputs, actions):
        key = _core_key(base, semantics, inputs)
        if key in seen or key in forbidden:
            return False
        seen.add(key)
        variants.append({
            "base": base, "semantics": copy.deepcopy(semantics),
            "inputs": copy.deepcopy(inputs), "actions": copy.deepcopy(actions),
        })
        return True

    # 环形队列：容量、空/满/重复/负数、非默认结果。
    targets = {
        "circular_queue": 18, "shared_stack": 18, "two_stack_queue": 18,
        "sorting_stability": 18, "hash_table_tombstone": 18,
        "graph": 20, "editable_tree_alt": 8, "recursion": 8, "tournament_tree": 6,
    }
    counts = {key: 0 for key in targets}
    while counts["circular_queue"] < targets["circular_queue"]:
        cap = rng.choice([1, 2, 3, 4, 5, 6, 8, 10, 12])
        length = rng.choice([0, 1, cap // 2, cap - 1, cap, rng.randint(0, cap)])
        items = [rng.randint(-5, 9) for _ in range(length)]
        inputs = {"items": items}
        if rng.random() < 0.3:
            inputs["last_result"] = rng.choice(items + [-7, 0])
        seq = [action("push_rear", value=rng.randint(-9, 9)) if rng.random() < 0.45
               else action("pop_front") if rng.random() < 0.55
               else action("peek_front") if rng.random() < 0.7
               else action("reset") for _ in range(rng.randint(3, 6))]
        seq.append(action("reset"))
        if add("circular_queue", {"capacity": cap}, inputs, seq):
            counts["circular_queue"] += 1

    while counts["shared_stack"] < targets["shared_stack"]:
        cap = rng.choice([1, 2, 3, 4, 5, 6, 7, 8])
        total = rng.choice([0, 1, cap // 2, cap - 1, cap, rng.randint(0, cap)])
        size_a = rng.randint(0, total)
        size_b = total - size_a
        pool = list("ABCDEFGH")
        stack_a = [rng.choice(pool) for _ in range(size_a)]
        stack_b = [rng.choice(pool) for _ in range(size_b)]
        inputs = {"stack_a": stack_a, "stack_b": stack_b}
        if rng.random() < 0.3:
            inputs["last_result"] = rng.choice(pool)
        seq = []
        for _ in range(rng.randint(3, 6)):
            choice = rng.random()
            if choice < 0.35:
                seq.append(action(rng.choice(["push_a", "push_b"]), value=rng.choice(pool)))
            elif choice < 0.55:
                seq.append(action("pop_a"))
            elif choice < 0.75:
                seq.append(action("pop_b"))
            elif choice < 0.9:
                seq.append(action(rng.choice(["peek_a", "peek_b"])))
            else:
                seq.append(action("reset"))
        seq.append(action("reset"))
        if add("shared_stack", {"capacity": cap}, inputs, seq):
            counts["shared_stack"] += 1

    while counts["two_stack_queue"] < targets["two_stack_queue"]:
        cap = rng.choice([1, 2, 3, 4, 5, 6, 8])
        total = rng.choice([0, 1, cap // 2, cap - 1, cap, rng.randint(0, cap)])
        in_len = rng.randint(0, total)
        out_len = total - in_len
        pool = list("ABCDEFGH")
        inputs = {
            "in_stack": [rng.choice(pool) for _ in range(in_len)],
            "out_stack": [rng.choice(pool) for _ in range(out_len)],
        }
        if rng.random() < 0.4:
            inputs["transfer_count"] = rng.randint(0, 6)
        if rng.random() < 0.3:
            inputs["last_result"] = rng.choice(pool)
        seq = []
        for _ in range(rng.randint(3, 6)):
            choice = rng.random()
            if choice < 0.4:
                seq.append(action("enqueue", value=rng.choice(pool)))
            elif choice < 0.65:
                seq.append(action("dequeue"))
            elif choice < 0.85:
                seq.append(action("peek_front"))
            else:
                seq.append(action("reset"))
        seq.append(action("reset"))
        if add("two_stack_queue", {"capacity": cap}, inputs, seq):
            counts["two_stack_queue"] += 1

    while counts["sorting_stability"] < targets["sorting_stability"]:
        algorithm = rng.choice(["selection", "insertion"])
        n = rng.choice([1, 2, 3, 4, 5, 6, 8, 10])
        keys = [rng.randint(-3, 4) for _ in range(n)]
        labels = [f"L{i}" for i in range(n)]
        seq = [action("advance") for _ in range(rng.randint(1, min(16, n * (n - 1) // 2 + 2)))]
        seq.append(action("reset"))
        if add("sorting_stability", {"algorithm": algorithm},
               {"keys": keys, "labels": labels}, seq):
            counts["sorting_stability"] += 1

    hash_capacities = [1] + list(range(14, 33))
    rng.shuffle(hash_capacities)
    for cap in hash_capacities[:targets["hash_table_tombstone"]]:
        pool = [rng.randint(0, 4 * cap) for _ in range(4)]
        seq = []
        for _ in range(rng.randint(4, 7)):
            choice = rng.random()
            if choice < 0.55:
                seq.append(action("insert", key=rng.choice(pool + [rng.randint(0, 4 * cap)]),
                                  value=rng.choice(["v0", "v1", "v2"])))
            elif choice < 0.75:
                seq.append(action("find", key=rng.choice(pool + [rng.randint(0, 4 * cap)])))
            else:
                seq.append(action("delete", key=rng.choice(pool + [rng.randint(0, 4 * cap)])))
        seq.append(action("reset"))
        if add("hash_table_tombstone", {"capacity": cap}, {}, seq):
            counts["hash_table_tombstone"] += 1
    assert counts["hash_table_tombstone"] == targets["hash_table_tombstone"]

    while counts["graph"] < targets["graph"]:
        base = rng.choice(["graph_bfs", "graph_dfs"])
        traversal = _spec(base)["semantics"]["traversal"]
        n = rng.randint(1, 8)
        vertices = list("ABCDEFGH"[:n])
        directed = rng.random() < 0.5
        adjacency = {vertex: set() for vertex in vertices}
        split = rng.random() < 0.35 and n >= 4
        group_a = vertices[:n // 2] if split else vertices
        group_b = vertices[n // 2:] if split else []
        for group in (group_a, group_b):
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    if rng.random() < 0.35:
                        u, v = group[i], group[j]
                        if directed and rng.random() < 0.5:
                            u, v = v, u
                        adjacency[u].add(v)
                        if not directed:
                            adjacency[v].add(u)
        adj = {vertex: sorted(adjacency[vertex]) for vertex in sorted(vertices)}
        start = rng.choice(vertices)
        semantics = {"traversal": traversal, "directed": directed, "start": start}
        seq = [action("advance") for _ in range(n + 2)] + [action("reset")]
        if add(base, semantics, {"adjacency": adj}, seq):
            counts["graph"] += 1

    while counts["editable_tree_alt"] < targets["editable_tree_alt"]:
        base = "editable_tree_alt"
        n = rng.randint(1, 6)
        capacity = rng.choice([max(1, n), 6, 8])
        root = "R"
        nodes = {root: {"left": None, "right": None}}
        order = [root]
        for index in range(n - 1):
            available = [
                (parent, side)
                for parent in order
                for side in ("left", "right")
                if nodes[parent][side] is None
            ]
            parent, side = rng.choice(available)
            label = f"N{index}"
            nodes[parent][side] = label
            nodes[label] = {"left": None, "right": None}
            order.append(label)
        seq = []
        labels_pool = list(nodes) + ["X1", "X2"]
        for _ in range(rng.randint(3, 5)):
            choice = rng.random()
            if choice < 0.5:
                seq.append(action(
                    "insert_child",
                    parent=rng.choice(list(nodes) + ["MISSING"]),
                    side=rng.choice(["left", "right"]),
                    label=rng.choice(labels_pool),
                ))
            elif choice < 0.85:
                seq.append(action("delete_leaf", label=rng.choice(labels_pool + ["Z9"])))
            else:
                seq.append(action("reset"))
        seq.append(action("reset"))
        semantics = {"capacity": capacity}
        inputs = {"root": root, "nodes": nodes}
        if add(base, semantics, inputs, seq):
            counts["editable_tree_alt"] += 1

    while counts["recursion"] < targets["recursion"]:
        base = rng.choice(["recursion_call_return", "recursion_factorial"])
        step = rng.choice([-1, 1])
        operation = rng.choice(["sum", "product"])
        base_case = rng.randint(0, 5)
        distance = rng.randint(0, 6) if step == -1 else rng.randint(0, 4)
        start_value = base_case + distance if step == -1 else base_case - distance
        low = min(base_case, start_value)
        high = max(base_case, start_value)
        max_depth = max(distance + 1, rng.choice([4, 8, 12]))
        semantics = {
            "operation": operation,
            "base_case": base_case,
            "step": step,
            "start_value": start_value,
            "min_value": low,
            "max_value": high,
            "max_depth": max_depth,
        }
        inputs = {} if rng.random() < 0.5 else {"input_value": start_value}
        seq = [action("advance") for _ in range(rng.randint(1, 2 * (distance + 1) + 2))]
        if rng.random() < 0.5:
            seq.append(action("reset", value=base_case))
        seq.append(action("reset"))
        if add(base, semantics, inputs, seq):
            counts["recursion"] += 1

    while counts["tournament_tree"] < targets["tournament_tree"]:
        min_value = rng.choice([-5, 0])
        max_value = 100
        length = rng.choice([1, 2, 3, 4, 5, 8])
        leaves = [rng.randint(min_value, 10) for _ in range(length)]
        seq = []
        for _ in range(rng.randint(2, 4)):
            choice = rng.random()
            if choice < 0.7:
                seq.append(action(
                    "update_leaf",
                    index=rng.choice(list(range(length)) + [length + 1]),
                    value=rng.choice([min_value - 1, max_value + 1, rng.randint(min_value, 10)]),
                ))
            else:
                seq.append(action("reset"))
        seq.append(action("reset"))
        semantics = {"min_value": min_value, "max_value": max_value}
        if add("tournament_tree", semantics, {"leaves": leaves}, seq):
            counts["tournament_tree"] += 1

    return variants


VARIANTS = _build_variants()


def test_generated_variants_are_distinct_numerous_and_avoid_existing_batch():
    assert len(VARIANTS) >= 100
    cores = [
        _core_key(item["base"], item["semantics"], item["inputs"])
        for item in VARIANTS
    ]
    assert len(set(cores)) == len(cores)
    forbidden = _forbidden_existing_patterns()
    assert set(cores).isdisjoint(forbidden)
    expected_counts = {
        "circular_queue": 18, "shared_stack": 18, "two_stack_queue": 18,
        "sorting_stability": 18, "hash_table_tombstone": 18,
        "graph": 20, "editable_tree_alt": 8, "recursion": 8, "tournament_tree": 6,
    }
    actual_counts = {}
    for item in VARIANTS:
        key = "graph" if item["base"] in ("graph_bfs", "graph_dfs") else item["base"]
        if key in ("recursion_call_return", "recursion_factorial"):
            key = "recursion"
        actual_counts[key] = actual_counts.get(key, 0) + 1
    for key, expected in expected_counts.items():
        assert actual_counts.get(key, 0) == expected, (key, actual_counts)


@pytest.mark.parametrize(
    "variant",
    VARIANTS,
    ids=[f"{item['base']}-{index:03d}" for index, item in enumerate(VARIANTS)],
)
def test_generated_variant_matches_independent_reference_and_full_spec(variant):
    base = variant["base"]
    spec, trace, ref = _check_case(
        base, variant["semantics"], variant["inputs"], variant["actions"],
    )
    # 终态与复位：每个生成变体最后一步为复位，必须完整回到初态。
    assert variant["actions"][-1]["action"] == "reset"
    assert trace["terminal_state"] == trace["initial_state"] == ref["initial_state"]
    # 轨迹摘要与契约一致。
    ext.contracts.validate_semantic_trace(trace, spec)
    assert trace["spec_digest"] == ext.contracts.teaching_spec_digest(spec)
    assert all(item["holds"] for item in vts.independent_property_checks(spec, trace))

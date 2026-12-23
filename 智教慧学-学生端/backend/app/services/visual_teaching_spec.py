"""W14-A 共享教学规格与可执行语义。

纯标准库、纯离线、零模型、零网络、零数据库、零文件写入，不执行或读取任何 HTML/浏览器输出。
用版本化 TeachingSpec 的语义约定驱动纯状态模型，独立计算教学预期、动作前置条件、完成时点与
可观察字段，并输出可通过共享契约校验的语义轨迹与独立属性检查结果。
"""
from __future__ import annotations

import copy
import math
from typing import Any

from app.services import visual_w14_contracts as contracts

MAX_STEPS = 64
MAX_VIOLATIONS = 32
MAX_LABEL = 64
MAX_TREE_NODES = 64
MAX_TOURNAMENT_LEAVES = 32
MAX_SORT_RECORDS = 16
MAX_HASH_TABLE = 32
MAX_GRAPH_VERTICES = 16

FAMILY_LINEAR = "linear_sequence"
FAMILY_TREE = "tree"
FAMILY_RECURSION = "recursion"
FAMILY_TOURNAMENT = "tournament_tree"
FAMILY_MULTI_STACK = "multi_stack"
FAMILY_SORTING = "sorting"
FAMILY_HASH_TABLE = "hash_table"
FAMILY_GRAPH = "graph"


def _fail(message: str) -> None:
    raise ValueError(message)


def _clone(value: Any) -> Any:
    return copy.deepcopy(value)


def _same_value(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return type(left) in (int, float) and type(right) in (int, float) and left == right
    if isinstance(left, list):
        return len(left) == len(right) and all(_same_value(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same_value(left[k], right[k]) for k in left)
    return left == right


def _is_int(value: Any) -> bool:
    return type(value) is int


def _is_finite_number(value: Any) -> bool:
    if type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _family_of(spec: dict) -> str:
    sem = spec["semantics"]
    family = sem.get("family")
    if family is not None:
        if family not in (FAMILY_LINEAR, FAMILY_TREE, FAMILY_RECURSION,
                          FAMILY_TOURNAMENT, FAMILY_MULTI_STACK, FAMILY_SORTING,
                          FAMILY_HASH_TABLE, FAMILY_GRAPH):
            _fail("语义族非法")
        return family
    names = {action["name"] for action in spec["actions"]}
    if "front" in sem or "rear" in sem:
        return FAMILY_LINEAR
    if "insert_child" in names or "delete_leaf" in names:
        return FAMILY_TREE
    if "algorithm" in sem:
        return FAMILY_SORTING
    if "collision" in sem:
        return FAMILY_HASH_TABLE
    if "traversal" in sem and "start" in sem:
        return FAMILY_GRAPH
    if "advance" in names:
        return FAMILY_RECURSION
    if names & {"push_a", "push_b", "enqueue"}:
        return FAMILY_MULTI_STACK
    _fail("语义族无法确定")


def _validate_args(action: dict, args: Any) -> None:
    if type(args) is not dict:
        _fail("动作参数非法")
    declared = {param["name"]: param for param in action["params"]}
    if set(args) - set(declared):
        _fail("动作参数未声明")
    for name, param in declared.items():
        if name not in args:
            if param.get("required", False):
                _fail("缺少必需参数")
            continue
        value = args[name]
        kind = param["kind"]
        if kind == "string":
            if type(value) is not str or not 1 <= len(value) <= 128:
                _fail("动作参数类型非法")
        elif kind == "number":
            if not _is_finite_number(value):
                _fail("动作参数类型非法")
        elif kind == "boolean":
            if type(value) is not bool:
                _fail("动作参数类型非法")
        elif kind == "enum":
            values = param.get("values")
            if type(value) is not str or type(values) is not list or value not in values:
                _fail("动作参数取值非法")
        else:
            _fail("动作参数类型非法")


class _LinearEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        front = sem.get("front", "left")
        rear = sem.get("rear", "right")
        if front not in ("left", "right") or rear not in ("left", "right") or front == rear:
            _fail("线性端点约定非法")
        self.front = front
        self.rear = rear
        capacity = sem.get("capacity", "unbounded")
        if capacity == "unbounded":
            self.capacity: int | None = None
        elif _is_int(capacity) and 1 <= capacity <= MAX_STEPS:
            self.capacity = capacity
        else:
            _fail("线性容量约定非法")
        if sem.get("empty_removal", "reject") != "reject":
            _fail("空删除语义不支持")
        storage = sem.get("storage", "list")
        if storage not in ("list", "ring"):
            _fail("线性存储模式非法")
        self.ring_mode = storage == "ring"
        if self.ring_mode and self.capacity is None:
            _fail("环模式必须声明容量")
        elements = sem.get("elements", ["string"])
        if type(elements) is not list or len(elements) != 1 or elements[0] not in ("string", "number", "any"):
            _fail("元素类型约定非法")
        self.element_kind = elements[0]
        initial = spec["initial_state"]
        raw_items = initial.get("items", initial.get("initial_items", []))
        if type(raw_items) is not list:
            _fail("初始线性状态非法")
        self.initial_items = [self._validate_element(item, "初始线性状态非法") for item in raw_items]
        if self.capacity is not None and len(self.initial_items) > self.capacity:
            _fail("初始状态超过容量")
        self.initial_result = self._initial_result(initial)
        self._resolve_initial()

    def _initial_result(self, initial: dict) -> Any:
        for key in ("last_result", "removed_value", "result", "last_value"):
            if key in initial:
                return _clone(initial[key])
        return None

    def _validate_element(self, value: Any, message: str) -> Any:
        if self.element_kind == "string":
            ok = type(value) is str and 1 <= len(value) <= MAX_LABEL
        elif self.element_kind == "number":
            ok = _is_finite_number(value)
        else:
            ok = value is None or (type(value) in (str, int, float, bool) and
                                   (type(value) is not float or math.isfinite(value)))
        if not ok:
            _fail(message)
        return _clone(value)

    def _parse(self, name: str) -> tuple[str, str | None] | None:
        if name == "reset":
            return ("reset", None)
        parts = name.split("_")
        if len(parts) != 2:
            return None
        verb, endpoint = parts
        if verb in ("push", "insert", "add"):
            op = "insert"
        elif verb in ("pop", "remove", "delete"):
            op = "remove"
        elif verb == "peek":
            op = "peek"
        else:
            return None
        if endpoint not in ("front", "rear", "left", "right"):
            return None
        return (op, endpoint)

    def _side(self, endpoint: str) -> str:
        if endpoint == "front":
            return self.front
        if endpoint == "rear":
            return self.rear
        return endpoint

    def _render(self, model: dict) -> dict:
        items = _clone(model["items"])
        result = _clone(model["result"])
        values = {
            "items": items,
            "size": len(items),
            "initial_items": _clone(self.initial_items),
            "result": result,
            "last_result": result,
            "removed_value": result,
            "last_value": result,
            "items_on_rejection": items,
        }
        for key in ("slots", "head", "tail", "count", "wrap_count"):
            if key in model:
                values[key] = _clone(model[key])
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def _resolve_initial(self) -> None:
        self._render(self.initial_model())

    def initial_model(self) -> dict:
        if self.ring_mode:
            capacity = self.capacity if self.capacity is not None else 0
            slots = _clone(self.initial_items) + [None] * (capacity - len(self.initial_items))
            return {
                "items": _clone(self.initial_items),
                "result": _clone(self.initial_result),
                "slots": slots,
                "head": 0,
                "tail": len(self.initial_items) % capacity,
                "count": len(self.initial_items),
                "wrap_count": 0,
            }
        return {"items": _clone(self.initial_items), "result": _clone(self.initial_result)}

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def _ring_items(self, slots: list, head: int, count: int) -> list:
        capacity = len(slots)
        return [_clone(slots[(head + offset) % capacity]) for offset in range(count)]

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        parsed = self._parse(action["name"])
        if parsed is None:
            _fail("不支持的语义动作")
        op, endpoint = parsed
        expected_kind = {"insert": "mutation", "remove": "query", "peek": "query", "reset": "reset"}[op]
        if action["kind"] != expected_kind:
            _fail("动作类型与语义不一致")
        if op == "reset":
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if self.ring_mode:
            capacity = self.capacity if self.capacity is not None else 0
            side = self._side(endpoint)
            if op == "insert":
                if set(args) != {"value"}:
                    _fail("动作参数非法")
                value = self._validate_element(args["value"], "动作参数类型非法")
                if side != self.rear:
                    _fail("环模式仅支持队尾插入")
                if model["count"] >= capacity:
                    return False, _clone(model), "capacity_full"
                slots = _clone(model["slots"])
                tail = model["tail"]
                slots[tail] = value
                next_tail = (tail + 1) % capacity
                wrap_count = model["wrap_count"] + (1 if tail == capacity - 1 else 0)
                count = model["count"] + 1
                items = self._ring_items(slots, model["head"], count)
                return True, {
                    "items": items, "result": _clone(model["result"]),
                    "slots": slots, "head": model["head"], "tail": next_tail,
                    "count": count, "wrap_count": wrap_count,
                }, None
            if args:
                _fail("动作参数非法")
            if side != self.front:
                _fail("环模式仅支持队首操作")
            if model["count"] == 0:
                return False, _clone(model), "empty_removal_rejected"
            index = model["head"]
            value = _clone(model["slots"][index])
            if op == "peek":
                return True, {
                    "items": _clone(model["items"]), "result": value,
                    "slots": _clone(model["slots"]), "head": model["head"],
                    "tail": model["tail"], "count": model["count"],
                    "wrap_count": model["wrap_count"],
                }, None
            slots = _clone(model["slots"])
            slots[index] = None
            next_head = (index + 1) % capacity
            wrap_count = model["wrap_count"] + (1 if index == capacity - 1 else 0)
            count = model["count"] - 1
            items = self._ring_items(slots, next_head, count)
            return True, {
                "items": items, "result": value,
                "slots": slots, "head": next_head, "tail": model["tail"],
                "count": count, "wrap_count": wrap_count,
            }, None
        items = _clone(model["items"])
        result = _clone(model["result"])
        if op == "insert":
            if set(args) != {"value"}:
                _fail("动作参数非法")
            value = self._validate_element(args["value"], "动作参数类型非法")
            if self.capacity is not None and len(items) >= self.capacity:
                return False, _clone(model), "capacity_full"
            side = self._side(endpoint)
            if side == "left":
                items.insert(0, value)
            else:
                items.append(value)
            return True, {"items": items, "result": result}, None
        if args:
            _fail("动作参数非法")
        if not items:
            return False, _clone(model), "empty_removal_rejected"
        side = self._side(endpoint)
        if op == "remove":
            removed = items.pop(0) if side == "left" else items.pop()
            return True, {"items": items, "result": removed}, None
        peeked = items[0] if side == "left" else items[-1]
        return True, {"items": items, "result": _clone(peeked)}, None


def _tree_pairs(nodes: Any) -> bool:
    if type(nodes) is not dict or not nodes or len(nodes) > MAX_TREE_NODES:
        return False
    for label, pair in nodes.items():
        if type(label) is not str or not 1 <= len(label) <= MAX_LABEL:
            return False
        if type(pair) is not dict or set(pair) != {"left", "right"}:
            return False
    return True


def _tree_structure_ok(root: Any, nodes: Any) -> bool:
    if not _tree_pairs(nodes):
        return False
    if type(root) is not str or root not in nodes:
        return False
    parents: dict[str, str] = {}
    for pair in nodes.values():
        for side in ("left", "right"):
            child = pair[side]
            if child is None:
                continue
            if type(child) is not str or child not in nodes:
                return False
            if child in parents:
                return False
            parents[child] = side
    if root in parents:
        return False
    seen: set[str] = set()

    def walk(node: str | None) -> bool:
        if node is None:
            return True
        if node in seen:
            return False
        seen.add(node)
        pair = nodes[node]
        return walk(pair["left"]) and walk(pair["right"])

    if not walk(root):
        return False
    return seen == set(nodes)


def _tree_traversals(root: Any, nodes: Any) -> tuple[list, list, list] | None:
    if not _tree_structure_ok(root, nodes):
        return None
    pre: list[str] = []
    mid: list[str] = []
    post: list[str] = []

    def walk(node: str | None) -> None:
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


class _TreeEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        tree_kind = sem.get("tree_kind", "binary")
        if tree_kind != "binary":
            _fail("树类型约定非法")
        capacity = sem.get("capacity", sem.get("max_nodes", "unbounded"))
        if capacity == "unbounded":
            self.capacity: int | None = None
        elif _is_int(capacity) and 1 <= capacity <= MAX_TREE_NODES:
            self.capacity = capacity
        else:
            _fail("树容量约定非法")
        if "children" in sem:
            children = sem["children"]
            if type(children) is not list or len(children) != 2 or set(children) != {"left", "right"}:
                _fail("树孩子方向约定非法")
        if "traversal_fields" in sem:
            fields = sem["traversal_fields"]
            if type(fields) is not list or set(fields) != {"preorder", "inorder", "postorder"}:
                _fail("树遍历字段约定非法")
        initial = spec["initial_state"]
        root = initial.get("root", initial.get("initial_root"))
        nodes = initial.get("nodes", initial.get("initial_nodes"))
        if not _tree_structure_ok(root, nodes):
            _fail("初始化树结构非法")
        if self.capacity is not None and len(nodes) > self.capacity:
            _fail("初始树超过容量")
        self.initial_root = root
        self.initial_nodes = _clone(nodes)
        self.initial_deleted = self._initial_deleted(initial)
        self._resolve_initial()

    def _initial_deleted(self, initial: dict) -> Any:
        for key in ("last_deleted", "deleted", "removed_label"):
            if key in initial:
                return _clone(initial[key])
        return None

    def _render(self, model: dict) -> dict:
        root = model["root"]
        nodes = _clone(model["nodes"])
        traversals = _tree_traversals(root, nodes)
        if traversals is None:
            _fail("树结构非法")
        pre, mid, post = traversals
        initial_traversals = _tree_traversals(self.initial_root, self.initial_nodes)
        assert initial_traversals is not None
        values = {
            "root": root,
            "nodes": nodes,
            "node_count": len(nodes),
            "preorder": pre,
            "inorder": mid,
            "postorder": post,
            "last_deleted": _clone(model["last_deleted"]),
            "deleted": _clone(model["last_deleted"]),
            "removed_label": _clone(model["last_deleted"]),
            "initial_root": self.initial_root,
            "initial_nodes": _clone(self.initial_nodes),
            "initial_node_count": len(self.initial_nodes),
            "initial_preorder": _clone(initial_traversals[0]),
            "initial_inorder": _clone(initial_traversals[1]),
            "initial_postorder": _clone(initial_traversals[2]),
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def _resolve_initial(self) -> None:
        self._render(self.initial_model())

    def initial_model(self) -> dict:
        return {
            "root": self.initial_root,
            "nodes": _clone(self.initial_nodes),
            "last_deleted": _clone(self.initial_deleted),
        }

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if name == "insert_child":
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"parent", "side", "label"}:
                _fail("动作参数非法")
            parent = args["parent"]
            side = args["side"]
            label = args["label"]
            if type(parent) is not str or not 1 <= len(parent) <= MAX_LABEL:
                _fail("动作参数类型非法")
            if type(side) is not str or side not in ("left", "right"):
                _fail("动作参数取值非法")
            if type(label) is not str or not 1 <= len(label) <= MAX_LABEL:
                _fail("动作参数类型非法")
            nodes = _clone(model["nodes"])
            root = model["root"]
            if parent not in nodes:
                return False, _clone(model), "missing_parent"
            if label in nodes:
                return False, _clone(model), "duplicate_label"
            if nodes[parent][side] is not None:
                return False, _clone(model), "slot_occupied"
            if self.capacity is not None and len(nodes) >= self.capacity:
                return False, _clone(model), "node_limit_reached"
            nodes[parent][side] = label
            nodes[label] = {"left": None, "right": None}
            if not _tree_structure_ok(root, nodes):
                return False, _clone(model), "cycle_detected"
            return True, {"root": root, "nodes": nodes,
                          "last_deleted": _clone(model["last_deleted"])}, None
        if name == "delete_leaf":
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"label"}:
                _fail("动作参数非法")
            label = args["label"]
            if type(label) is not str or not 1 <= len(label) <= MAX_LABEL:
                _fail("动作参数类型非法")
            nodes = model["nodes"]
            if label not in nodes:
                return False, _clone(model), "unknown_node"
            if label == model["root"]:
                return False, _clone(model), "delete_root_rejected"
            pair = nodes[label]
            if pair["left"] is not None or pair["right"] is not None:
                return False, _clone(model), "non_leaf_delete_rejected"
            parent = None
            parent_side = None
            for node, node_pair in nodes.items():
                if node_pair["left"] == label:
                    parent, parent_side = node, "left"
                    break
                if node_pair["right"] == label:
                    parent, parent_side = node, "right"
                    break
            if parent is None or parent_side is None:
                _fail("树结构非法")
            updated = _clone(model["nodes"])
            updated[parent][parent_side] = None
            del updated[label]
            if not _tree_structure_ok(model["root"], updated):
                return False, _clone(model), "cycle_detected"
            return True, {"root": model["root"], "nodes": updated,
                          "last_deleted": label}, None
        _fail("不支持的语义动作")


class _RecursionEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        operation = sem.get("operation", "sum")
        if operation not in ("sum", "product"):
            _fail("递归运算约定非法")
        base = sem.get("base_case")
        if not _is_int(base):
            _fail("递归基例约定非法")
        step = sem.get("step")
        if not _is_int(step) or step == 0:
            _fail("递归步长约定非法")
        initial = spec["initial_state"]
        start = sem.get("start_value")
        if start is None:
            start = initial.get("input_value", initial.get("initial_value"))
        if not _is_int(start):
            _fail("递归起始值约定非法")
        max_depth = sem.get("max_depth", 16)
        if not _is_int(max_depth) or not 1 <= max_depth <= 32:
            _fail("递归深度约定非法")
        min_value = sem.get("min_value")
        max_value = sem.get("max_value")
        if min_value is not None and not _is_int(min_value):
            _fail("递归下界约定非法")
        if max_value is not None and not _is_int(max_value):
            _fail("递归上界约定非法")
        if min_value is not None and max_value is not None and min_value > max_value:
            _fail("递归区间约定非法")
        self.operation = operation
        self.base = base
        self.step = step
        self.start_value = start
        self.max_depth = max_depth
        self.min_value = min_value
        self.max_value = max_value
        depth = self._depth(start)
        if depth is None or depth > max_depth or not self._in_bounds(start):
            _fail("递归语义约定非法")
        self._resolve_initial()

    def _in_bounds(self, value: int) -> bool:
        if self.min_value is not None and value < self.min_value:
            return False
        if self.max_value is not None and value > self.max_value:
            return False
        return True

    def _depth(self, value: Any) -> int | None:
        if not _is_int(value):
            return None
        if self.step < 0 and value < self.base:
            return None
        if self.step > 0 and value > self.base:
            return None
        depth = 1
        current = value
        while current != self.base:
            current += self.step
            depth += 1
            if self.step < 0 and current < self.base:
                return None
            if self.step > 0 and current > self.base:
                return None
            if depth > 1024:
                return None
        return depth

    def result_for(self, value: Any) -> int | None:
        if self._depth(value) is None:
            return None
        frames: list[int] = []
        current = value
        while True:
            frames.append(current)
            if current == self.base:
                break
            current += self.step
        result = self.base
        for frame in reversed(frames[:-1]):
            if self.operation == "sum":
                result = frame + result
            else:
                result = frame * result
        return result

    def _render(self, model: dict) -> dict:
        values = {
            "input_value": model["input_value"],
            "call_stack": _clone(model["call_stack"]),
            "current": _clone(model["current"]),
            "phase": model["phase"],
            "last_return": _clone(model["last_return"]),
            "last_return_from": _clone(model["last_return_from"]),
            "finished": model["finished"],
            "restored_value": model["input_value"],
            "initial_value": self.start_value,
            "initial_operation": self.operation,
            "callStack": _clone(model["call_stack"]),
            "inputValue": model["input_value"],
            "currentValue": _clone(model["current"]),
            "phaseName": model["phase"],
            "lastReturn": _clone(model["last_return"]),
            "lastReturnFrom": _clone(model["last_return_from"]),
            "initialValue": self.start_value,
            "initialOperation": self.operation,
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def _resolve_initial(self) -> None:
        self._render(self.initial_model())

    def initial_model(self, value: int | None = None) -> dict:
        start = self.start_value if value is None else value
        return {
            "input_value": start,
            "call_stack": [],
            "current": None,
            "phase": "idle",
            "last_return": None,
            "last_return_from": None,
            "finished": False,
        }

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "advance":
            if action["kind"] != "advance":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            if model["finished"]:
                return False, _clone(model), "already_finished"
            phase = model["phase"]
            stack = _clone(model["call_stack"])
            if phase == "idle":
                stack = [model["input_value"]]
                new_phase = "base" if stack[-1] == self.base else "descending"
                if len(stack) > self.max_depth:
                    return False, _clone(model), "depth_exceeded"
                updated = _clone(model)
                updated.update(call_stack=stack, current=stack[-1], phase=new_phase)
                return True, updated, None
            if phase == "descending":
                if not stack:
                    _fail("递归状态非法")
                nxt = stack[-1] + self.step
                stack.append(nxt)
                if len(stack) > self.max_depth:
                    return False, _clone(model), "depth_exceeded"
                new_phase = "base" if nxt == self.base else "descending"
                updated = _clone(model)
                updated.update(call_stack=stack, current=nxt, phase=new_phase)
                return True, updated, None
            if phase == "base":
                if not stack or stack[-1] != self.base:
                    _fail("递归状态非法")
                stack.pop()
                updated = _clone(model)
                updated.update(
                    call_stack=stack,
                    current=stack[-1] if stack else None,
                    last_return=self.base,
                    last_return_from=self.base,
                    phase="returning" if stack else "done",
                    finished=not stack,
                )
                return True, updated, None
            if phase == "returning":
                if not stack:
                    _fail("递归状态非法")
                frame = stack.pop()
                previous = model["last_return"]
                if not _is_int(previous):
                    _fail("递归状态非法")
                if self.operation == "sum":
                    returned = frame + previous
                else:
                    returned = frame * previous
                updated = _clone(model)
                updated.update(
                    call_stack=stack,
                    current=stack[-1] if stack else None,
                    last_return=returned,
                    last_return_from=frame,
                    phase="returning" if stack else "done",
                    finished=not stack,
                )
                return True, updated, None
            _fail("递归状态非法")
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if set(args) - {"value"}:
                _fail("动作参数非法")
            if "value" in args:
                value = args["value"]
                if not _is_int(value):
                    _fail("动作参数类型非法")
                if not self._in_bounds(value):
                    return False, _clone(model), "parameter_out_of_range"
                depth = self._depth(value)
                if depth is None:
                    return False, _clone(model), "parameter_out_of_range"
                if depth > self.max_depth:
                    return False, _clone(model), "depth_exceeded"
            else:
                value = self.start_value
            return True, self.initial_model(value), None
        _fail("不支持的语义动作")


class _TournamentEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        if sem.get("operation", "max") != "max":
            _fail("锦标赛运算约定非法")
        if sem.get("tie", "leftmost") != "leftmost":
            _fail("锦标赛同值约定非法")
        self.min_value = sem.get("min_value")
        self.max_value = sem.get("max_value")
        if self.min_value is not None and not _is_finite_number(self.min_value):
            _fail("锦标赛下界非法")
        if self.max_value is not None and not _is_finite_number(self.max_value):
            _fail("锦标赛上界非法")
        if (self.min_value is not None and self.max_value is not None
                and self.min_value > self.max_value):
            _fail("锦标赛区间非法")
        initial = spec["initial_state"]
        leaves = initial.get("leaves", initial.get("initial_leaves"))
        if type(leaves) is not list or not 1 <= len(leaves) <= MAX_TOURNAMENT_LEAVES:
            _fail("锦标赛初始叶值非法")
        self.initial_leaves = [self._validate_value(item) for item in leaves]
        self._resolve_initial()

    def _validate_value(self, value: Any) -> int | float:
        if not _is_finite_number(value):
            _fail("锦标赛叶值非法")
        if self.min_value is not None and value < self.min_value:
            _fail("锦标赛叶值低于下界")
        if self.max_value is not None and value > self.max_value:
            _fail("锦标赛叶值高于上界")
        return value

    def _winner(self, leaves: list[Any]) -> tuple[Any, int]:
        value = max(leaves)
        return value, leaves.index(value)

    def _render(self, model: dict) -> dict:
        leaves = _clone(model["leaves"])
        winner_value, winner_index = self._winner(leaves)
        values = {
            "leaves": leaves,
            "winner_value": winner_value,
            "winner_index": winner_index,
            "initial_leaves": _clone(self.initial_leaves),
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def _resolve_initial(self) -> None:
        self._render(self.initial_model())

    def initial_model(self) -> dict:
        return {"leaves": _clone(self.initial_leaves)}

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if name == "update_leaf":
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"index", "value"}:
                _fail("动作参数非法")
            index = args["index"]
            value = args["value"]
            if not _is_int(index) or not _is_finite_number(value):
                _fail("动作参数类型非法")
            leaves = _clone(model["leaves"])
            if not 0 <= index < len(leaves):
                return False, _clone(model), "index_out_of_range"
            if self.min_value is not None and value < self.min_value:
                return False, _clone(model), "value_out_of_range"
            if self.max_value is not None and value > self.max_value:
                return False, _clone(model), "value_out_of_range"
            leaves[index] = value
            return True, {"leaves": leaves}, None
        _fail("不支持的语义动作")


class _MultiStackEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        self.mode = sem.get("mode")
        if self.mode not in ("shared", "queue_adapter"):
            _fail("多栈模式非法")
        capacity = sem.get("capacity")
        if not _is_int(capacity) or not 1 <= capacity <= MAX_STEPS:
            _fail("多栈容量约定非法")
        self.capacity = capacity
        elements = sem.get("elements", ["string"])
        if type(elements) is not list or len(elements) != 1 or elements[0] not in ("string", "number", "any"):
            _fail("元素类型约定非法")
        self.element_kind = elements[0]
        initial = spec["initial_state"]
        self.initial_result = self._initial_result(initial)
        if self.mode == "shared":
            raw_a = initial.get("stack_a", initial.get("initial_stack_a", []))
            raw_b = initial.get("stack_b", initial.get("initial_stack_b", []))
            if type(raw_a) is not list or type(raw_b) is not list:
                _fail("初始共享栈状态非法")
            self.initial_a = [self._validate_element(item) for item in raw_a]
            self.initial_b = [self._validate_element(item) for item in raw_b]
            if len(self.initial_a) + len(self.initial_b) > self.capacity:
                _fail("初始状态超过容量")
            self.initial_slots = self._shared_slots(self.initial_a, self.initial_b)
        else:
            raw_in = initial.get("in_stack", initial.get("initial_in_stack", []))
            raw_out = initial.get("out_stack", initial.get("initial_out_stack", []))
            if type(raw_in) is not list or type(raw_out) is not list:
                _fail("初始双栈状态非法")
            self.initial_in = [self._validate_element(item) for item in raw_in]
            self.initial_out = [self._validate_element(item) for item in raw_out]
            if len(self.initial_in) + len(self.initial_out) > self.capacity:
                _fail("初始状态超过容量")
            initial_transfer = initial.get("transfer_count", 0)
            if not _is_int(initial_transfer) or initial_transfer < 0:
                _fail("初始转移次数非法")
            self.initial_transfer = initial_transfer
        initial_state = self._render(self.initial_model())
        for name, value in initial_state.items():
            if name in initial and not _same_value(initial[name], value):
                _fail("初始状态与语义不一致")

    def _initial_result(self, initial: dict) -> Any:
        for key in ("last_result", "removed_value", "result", "last_value"):
            if key in initial:
                return _clone(initial[key])
        return None

    def _validate_element(self, value: Any) -> Any:
        if self.element_kind == "string":
            ok = type(value) is str and 1 <= len(value) <= MAX_LABEL
        elif self.element_kind == "number":
            ok = _is_finite_number(value)
        else:
            ok = value is None or (type(value) in (str, int, float, bool) and
                                   (type(value) is not float or math.isfinite(value)))
        if not ok:
            _fail("元素类型非法")
        return _clone(value)

    def _shared_slots(self, stack_a: list, stack_b: list) -> list:
        gap = self.capacity - len(stack_a) - len(stack_b)
        return _clone(stack_a) + [None] * gap + list(reversed(_clone(stack_b)))

    def _render(self, model: dict) -> dict:
        result = _clone(model["result"])
        if self.mode == "shared":
            slots = _clone(model["slots"])
            size_a = model["size_a"]
            size_b = model["size_b"]
            stack_a = _clone(slots[:size_a])
            stack_b = list(reversed(_clone(slots[self.capacity - size_b:]))) if size_b else []
            values = {
                "slots": slots,
                "stack_a": stack_a,
                "stack_b": stack_b,
                "size_a": size_a,
                "size_b": size_b,
                "count": size_a + size_b,
                "top_a": size_a - 1,
                "top_b": self.capacity - size_b,
                "last_result": result,
                "result": result,
                "removed_value": result,
                "slots_on_rejection": slots,
                "stack_a_on_rejection": stack_a,
                "stack_b_on_rejection": stack_b,
                "initial_slots": _clone(self.initial_slots),
                "initial_stack_a": _clone(self.initial_a),
                "initial_stack_b": _clone(self.initial_b),
            }
            return self._fill(values)
        in_stack = _clone(model["in_stack"])
        out_stack = _clone(model["out_stack"])
        items = list(reversed(_clone(out_stack))) + _clone(in_stack)
        values = {
            "in_stack": in_stack,
            "out_stack": out_stack,
            "items": items,
            "size": len(in_stack) + len(out_stack),
            "in_size": len(in_stack),
            "out_size": len(out_stack),
            "count": len(in_stack) + len(out_stack),
            "transfer_count": model["transfer_count"],
            "last_result": result,
            "result": result,
            "removed_value": result,
            "items_on_rejection": items,
            "in_stack_on_rejection": in_stack,
            "out_stack_on_rejection": out_stack,
            "initial_in_stack": _clone(self.initial_in),
            "initial_out_stack": _clone(self.initial_out),
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def initial_model(self) -> dict:
        if self.mode == "shared":
            return {
                "slots": self._shared_slots(self.initial_a, self.initial_b),
                "size_a": len(self.initial_a),
                "size_b": len(self.initial_b),
                "result": _clone(self.initial_result),
            }
        return {
            "in_stack": _clone(self.initial_in),
            "out_stack": _clone(self.initial_out),
            "result": _clone(self.initial_result),
            "transfer_count": self.initial_transfer,
        }

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if self.mode == "shared":
            return self._apply_shared(model, action, args)
        return self._apply_queue(model, action, args)

    def _apply_shared(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        parts = action["name"].split("_")
        if len(parts) != 2 or parts[1] not in ("a", "b"):
            _fail("不支持的语义动作")
        verb, side = parts
        size_a = model["size_a"]
        size_b = model["size_b"]
        if verb == "push":
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"value"}:
                _fail("动作参数非法")
            value = self._validate_element(args["value"])
            if size_a + size_b >= self.capacity:
                return False, _clone(model), "capacity_full"
            slots = _clone(model["slots"])
            if side == "a":
                slots[size_a] = value
                size_a += 1
            else:
                slots[self.capacity - size_b - 1] = value
                size_b += 1
            return True, {
                "slots": slots, "size_a": size_a, "size_b": size_b,
                "result": _clone(model["result"]),
            }, None
        if verb not in ("pop", "peek"):
            _fail("不支持的语义动作")
        if action["kind"] != "query":
            _fail("动作类型与语义不一致")
        if args:
            _fail("动作参数非法")
        size = size_a if side == "a" else size_b
        if size == 0:
            return False, _clone(model), "empty_removal_rejected"
        index = size_a - 1 if side == "a" else self.capacity - size_b
        slots = _clone(model["slots"])
        value = _clone(slots[index])
        if verb == "peek":
            return True, {
                "slots": slots, "size_a": size_a, "size_b": size_b, "result": value,
            }, None
        slots[index] = None
        if side == "a":
            size_a -= 1
        else:
            size_b -= 1
        return True, {
            "slots": slots, "size_a": size_a, "size_b": size_b, "result": value,
        }, None

    def _apply_queue(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "enqueue":
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"value"}:
                _fail("动作参数非法")
            value = self._validate_element(args["value"])
            in_stack = _clone(model["in_stack"])
            out_stack = _clone(model["out_stack"])
            if len(in_stack) + len(out_stack) >= self.capacity:
                return False, _clone(model), "capacity_full"
            in_stack.append(value)
            return True, {
                "in_stack": in_stack, "out_stack": out_stack,
                "result": _clone(model["result"]),
                "transfer_count": model["transfer_count"],
            }, None
        if name not in ("dequeue", "peek_front"):
            _fail("不支持的语义动作")
        if action["kind"] != "query":
            _fail("动作类型与语义不一致")
        if args:
            _fail("动作参数非法")
        in_stack = _clone(model["in_stack"])
        out_stack = _clone(model["out_stack"])
        transfer_count = model["transfer_count"]
        if not out_stack and not in_stack:
            return False, _clone(model), "empty_removal_rejected"
        if not out_stack:
            while in_stack:
                out_stack.append(in_stack.pop())
                transfer_count += 1
        if name == "peek_front":
            value = _clone(out_stack[-1])
            return True, {
                "in_stack": in_stack, "out_stack": out_stack,
                "result": value, "transfer_count": transfer_count,
            }, None
        value = _clone(out_stack.pop())
        return True, {
            "in_stack": in_stack, "out_stack": out_stack,
            "result": value, "transfer_count": transfer_count,
        }, None


class _SortingEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        algorithm = sem.get("algorithm")
        if algorithm not in ("insertion", "selection"):
            _fail("排序算法约定非法")
        self.algorithm = algorithm
        initial = spec["initial_state"]
        raw_keys = initial.get("keys", initial.get("initial_keys"))
        raw_labels = initial.get("labels", initial.get("initial_labels"))
        if (type(raw_keys) is not list or type(raw_labels) is not list
                or len(raw_keys) != len(raw_labels)
                or not 1 <= len(raw_keys) <= MAX_SORT_RECORDS):
            _fail("初始排序记录非法")
        self.initial_keys = [self._validate_key(item) for item in raw_keys]
        self.initial_labels = [self._validate_label(item) for item in raw_labels]
        initial_state = self._render(self.initial_model())
        for name, value in initial_state.items():
            if name in initial and not _same_value(initial[name], value):
                _fail("初始状态与语义不一致")

    def _validate_key(self, value: Any) -> int | float:
        if not _is_finite_number(value):
            _fail("排序键非法")
        return value

    def _validate_label(self, value: Any) -> str:
        if type(value) is not str or not 1 <= len(value) <= MAX_LABEL:
            _fail("排序标签非法")
        return value

    def _render(self, model: dict) -> dict:
        keys = _clone(model["keys"])
        labels = _clone(model["labels"])
        is_sorted = all(keys[index] >= keys[index - 1] for index in range(1, len(keys)))
        if self.algorithm == "insertion":
            pass_index = model["i"]
            cursor = model["j"]
            min_index = -1
        else:
            pass_index = model["i"]
            cursor = model["scan"]
            min_index = model["min_index"]
        values = {
            "keys": keys,
            "labels": labels,
            "size": len(keys),
            "algorithm": self.algorithm,
            "done": model["done"],
            "is_sorted": is_sorted,
            "compare_count": model["compare_count"],
            "swap_count": model["swap_count"],
            "last_action": model["last_action"],
            "pass_index": pass_index,
            "cursor": cursor,
            "min_index": min_index,
            "initial_keys": _clone(self.initial_keys),
            "initial_labels": _clone(self.initial_labels),
            "keys_on_rejection": keys,
            "labels_on_rejection": labels,
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def initial_model(self) -> dict:
        n = len(self.initial_keys)
        if self.algorithm == "insertion":
            start = 1 if n > 1 else n
            return {
                "keys": _clone(self.initial_keys),
                "labels": _clone(self.initial_labels),
                "i": start,
                "j": start,
                "done": n <= 1,
                "compare_count": 0,
                "swap_count": 0,
                "last_action": "init",
            }
        return {
            "keys": _clone(self.initial_keys),
            "labels": _clone(self.initial_labels),
            "i": 0,
            "scan": 1 if n > 1 else 0,
            "min_index": 0,
            "done": n <= 1,
            "compare_count": 0,
            "swap_count": 0,
            "last_action": "init",
        }

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if name != "advance":
            _fail("不支持的语义动作")
        if action["kind"] != "advance":
            _fail("动作类型与语义不一致")
        if args:
            _fail("动作参数非法")
        if model["done"]:
            return False, _clone(model), "already_finished"
        keys = _clone(model["keys"])
        labels = _clone(model["labels"])
        compare_count = model["compare_count"] + 1
        swap_count = model["swap_count"]
        n = len(keys)
        if self.algorithm == "insertion":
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
            return True, {
                "keys": keys, "labels": labels, "i": pass_index, "j": cursor,
                "done": done, "compare_count": compare_count,
                "swap_count": swap_count, "last_action": last_action,
            }, None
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
        return True, {
            "keys": keys, "labels": labels, "i": pass_index, "scan": cursor,
            "min_index": min_index, "done": done, "compare_count": compare_count,
            "swap_count": swap_count, "last_action": last_action,
        }, None


class _HashTableEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        if sem.get("hash", "mod") != "mod":
            _fail("哈希函数约定非法")
        if sem.get("collision", "linear_probe") != "linear_probe":
            _fail("冲突解决约定非法")
        if sem.get("deleted", "tombstone") != "tombstone":
            _fail("删除标记约定非法")
        capacity = sem.get("capacity")
        if not _is_int(capacity) or not 1 <= capacity <= MAX_HASH_TABLE:
            _fail("哈希容量约定非法")
        self.capacity = capacity
        initial = spec["initial_state"]
        initial_state = self._render(self.initial_model())
        for name, value in initial_state.items():
            if name in initial and not _same_value(initial[name], value):
                _fail("初始状态与语义不一致")

    def _validate_key(self, value: Any) -> int:
        if not _is_int(value) or value < 0:
            _fail("键类型非法")
        return value

    def _validate_value(self, value: Any) -> str:
        if type(value) is not str or not 1 <= len(value) <= MAX_LABEL:
            _fail("值类型非法")
        return value

    def _render(self, model: dict) -> dict:
        states = _clone(model["states"])
        keys = _clone(model["keys"])
        slot_values = _clone(model["values"])
        result = _clone(model["last_result"])
        values = {
            "capacity": self.capacity,
            "states": states,
            "keys": keys,
            "values": slot_values,
            "size": model["size"],
            "tombstone_count": model["tombstone_count"],
            "last_result": result,
            "result": result,
            "removed_value": result,
            "last_action": model["last_action"],
            "probes": _clone(model["probes"]),
            "probe_count": model["probe_count"],
            "initial_states": ["empty"] * self.capacity,
            "initial_keys": [None] * self.capacity,
            "initial_values": [None] * self.capacity,
            "states_on_rejection": states,
            "keys_on_rejection": keys,
            "values_on_rejection": slot_values,
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def initial_model(self) -> dict:
        return {
            "states": ["empty"] * self.capacity,
            "keys": [None] * self.capacity,
            "values": [None] * self.capacity,
            "size": 0,
            "tombstone_count": 0,
            "last_result": None,
            "last_action": "init",
            "probes": [],
            "probe_count": 0,
        }

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def _model_with(self, states: list, keys: list, slot_values: list, size: int,
                    tombstone_count: int, last_result: Any, last_action: str,
                    visited: list, base_probes: int) -> dict:
        return {
            "states": states,
            "keys": keys,
            "values": slot_values,
            "size": size,
            "tombstone_count": tombstone_count,
            "last_result": last_result,
            "last_action": last_action,
            "probes": list(visited),
            "probe_count": base_probes + len(visited),
        }

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if name not in ("insert", "find", "delete"):
            _fail("不支持的语义动作")
        if name == "insert":
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"key", "value"}:
                _fail("动作参数非法")
            key = self._validate_key(args["key"])
            value = self._validate_value(args["value"])
            states = _clone(model["states"])
            keys = _clone(model["keys"])
            slot_values = _clone(model["values"])
            visited: list[int] = []
            first_tombstone: int | None = None
            index = key % self.capacity
            for _ in range(self.capacity):
                visited.append(index)
                slot_state = states[index]
                if slot_state == "occupied":
                    if keys[index] == key:
                        slot_values[index] = value
                        return True, self._model_with(
                            states, keys, slot_values, model["size"],
                            model["tombstone_count"], value, "update",
                            visited, model["probe_count"]), None
                elif slot_state == "tombstone":
                    if first_tombstone is None:
                        first_tombstone = index
                else:
                    target = first_tombstone if first_tombstone is not None else index
                    tombstone_count = model["tombstone_count"]
                    if first_tombstone is not None:
                        tombstone_count -= 1
                    states[target] = "occupied"
                    keys[target] = key
                    slot_values[target] = value
                    return True, self._model_with(
                        states, keys, slot_values, model["size"] + 1,
                        tombstone_count, value, "insert",
                        visited, model["probe_count"]), None
                index = (index + 1) % self.capacity
            if first_tombstone is not None:
                states[first_tombstone] = "occupied"
                keys[first_tombstone] = key
                slot_values[first_tombstone] = value
                return True, self._model_with(
                    states, keys, slot_values, model["size"] + 1,
                    model["tombstone_count"] - 1, value, "insert",
                    visited, model["probe_count"]), None
            return False, _clone(model), "capacity_full"
        if name == "find":
            if action["kind"] != "query":
                _fail("动作类型与语义不一致")
            if set(args) != {"key"}:
                _fail("动作参数非法")
        else:
            if action["kind"] != "mutation":
                _fail("动作类型与语义不一致")
            if set(args) != {"key"}:
                _fail("动作参数非法")
        key = self._validate_key(args["key"])
        states = _clone(model["states"])
        keys = _clone(model["keys"])
        slot_values = _clone(model["values"])
        visited = []
        index = key % self.capacity
        for _ in range(self.capacity):
            visited.append(index)
            slot_state = states[index]
            if slot_state == "empty":
                return False, _clone(model), "key_not_found"
            if slot_state == "occupied" and keys[index] == key:
                old_value = _clone(slot_values[index])
                if name == "find":
                    return True, self._model_with(
                        states, keys, slot_values, model["size"],
                        model["tombstone_count"], old_value, "find",
                        visited, model["probe_count"]), None
                states[index] = "tombstone"
                keys[index] = None
                slot_values[index] = None
                return True, self._model_with(
                    states, keys, slot_values, model["size"] - 1,
                    model["tombstone_count"] + 1, old_value, "delete",
                    visited, model["probe_count"]), None
            index = (index + 1) % self.capacity
        return False, _clone(model), "key_not_found"


class _GraphEngine:
    def __init__(self, spec: dict) -> None:
        self.spec = spec
        sem = spec["semantics"]
        traversal = sem.get("traversal")
        if traversal not in ("bfs", "dfs"):
            _fail("图遍历算法约定非法")
        self.traversal = traversal
        directed = sem.get("directed", False)
        if type(directed) is not bool:
            _fail("图方向约定非法")
        self.directed = directed
        if sem.get("neighbor_order", "ascending") != "ascending":
            _fail("邻居顺序约定非法")
        start = sem.get("start")
        if type(start) is not str or not 1 <= len(start) <= MAX_LABEL:
            _fail("图起点约定非法")
        self.start = start
        initial = spec["initial_state"]
        raw_adjacency = initial.get("adjacency", initial.get("initial_adjacency"))
        self.initial_adjacency = self._normalize_adjacency(raw_adjacency)
        if self.start not in self.initial_adjacency:
            _fail("图起点不存在")
        initial_state = self._render(self.initial_model())
        for name, value in initial_state.items():
            if name in initial and not _same_value(initial[name], value):
                _fail("初始状态与语义不一致")

    def _normalize_adjacency(self, raw: Any) -> dict[str, list[str]]:
        if type(raw) is not dict or not 1 <= len(raw) <= MAX_GRAPH_VERTICES:
            _fail("图邻接表非法")
        for vertex in raw:
            if type(vertex) is not str or not 1 <= len(vertex) <= MAX_LABEL:
                _fail("图顶点非法")
        adjacency: dict[str, list[str]] = {}
        for vertex in sorted(raw):
            neighbors = raw[vertex]
            if type(neighbors) is not list or len(neighbors) > MAX_GRAPH_VERTICES:
                _fail("图邻居列表非法")
            clean: list[str] = []
            for neighbor in neighbors:
                if type(neighbor) is not str or not 1 <= len(neighbor) <= MAX_LABEL:
                    _fail("图邻居非法")
                if neighbor == vertex:
                    _fail("图不允许自环")
                if neighbor not in raw:
                    _fail("图邻居不存在")
                if neighbor in clean:
                    _fail("图邻居重复")
                clean.append(neighbor)
            if clean != sorted(clean):
                _fail("图邻居未升序")
            adjacency[vertex] = clean
        if not self.directed:
            for vertex, neighbors in adjacency.items():
                for neighbor in neighbors:
                    if vertex not in adjacency[neighbor]:
                        _fail("无向图邻接不对称")
        return adjacency

    def _render(self, model: dict) -> dict:
        frontier = _clone(model["frontier"])
        visited = _clone(model["visited"])
        values = {
            "adjacency": _clone(self.initial_adjacency),
            "traversal": self.traversal,
            "start": self.start,
            "directed": self.directed,
            "frontier": frontier,
            "visited": visited,
            "last_visited": _clone(model["last_visited"]),
            "step_count": model["step_count"],
            "done": model["done"],
            "initial_adjacency": _clone(self.initial_adjacency),
            "initial_frontier": [self.start],
            "initial_visited": [],
            "frontier_on_rejection": frontier,
            "visited_on_rejection": visited,
        }
        return self._fill(values)

    def _fill(self, values: dict) -> dict:
        state: dict[str, Any] = {}
        initial = self.spec["initial_state"]
        for name in self.spec["observables"]:
            if name in values:
                state[name] = _clone(values[name])
            elif name in initial:
                state[name] = _clone(initial[name])
            else:
                _fail("可观察字段无法计算")
        return state

    def initial_model(self) -> dict:
        return {
            "frontier": [self.start],
            "visited": [],
            "last_visited": None,
            "step_count": 0,
            "done": False,
        }

    def initial_state(self) -> dict:
        return self._render(self.initial_model())

    def apply(self, model: dict, action: dict, args: dict) -> tuple[bool, dict, str | None]:
        name = action["name"]
        if name == "reset":
            if action["kind"] != "reset":
                _fail("动作类型与语义不一致")
            if args:
                _fail("动作参数非法")
            return True, self.initial_model(), None
        if name != "advance":
            _fail("不支持的语义动作")
        if action["kind"] != "advance":
            _fail("动作类型与语义不一致")
        if args:
            _fail("动作参数非法")
        if model["done"]:
            return False, _clone(model), "already_finished"
        frontier = _clone(model["frontier"])
        visited = _clone(model["visited"])
        vertex = frontier.pop(0) if self.traversal == "bfs" else frontier.pop()
        visited.append(vertex)
        undiscovered = [
            neighbor for neighbor in self.initial_adjacency[vertex]
            if neighbor not in visited and neighbor not in frontier
        ]
        if self.traversal == "bfs":
            frontier.extend(undiscovered)
        else:
            for neighbor in reversed(undiscovered):
                frontier.append(neighbor)
        return True, {
            "frontier": frontier,
            "visited": visited,
            "last_visited": vertex,
            "step_count": model["step_count"] + 1,
            "done": not frontier,
        }, None


def _engine_for(spec: dict, family: str) -> Any:
    if family == FAMILY_LINEAR:
        return _LinearEngine(spec)
    if family == FAMILY_TREE:
        return _TreeEngine(spec)
    if family == FAMILY_TOURNAMENT:
        return _TournamentEngine(spec)
    if family == FAMILY_RECURSION:
        return _RecursionEngine(spec)
    if family == FAMILY_MULTI_STACK:
        return _MultiStackEngine(spec)
    if family == FAMILY_SORTING:
        return _SortingEngine(spec)
    if family == FAMILY_HASH_TABLE:
        return _HashTableEngine(spec)
    if family == FAMILY_GRAPH:
        return _GraphEngine(spec)
    _fail("语义族无法确定")


def _selected_observables(spec: dict, action: dict, accepted: bool, is_last: bool) -> list[str]:
    names = list(action["completion"]["observables"])
    if not accepted and "rejection" in action:
        for name in action["rejection"].get("observables", []):
            if name not in names:
                names.append(name)
    completion_timing = action["completion"]["timing"]
    for name, declaration in spec["observables"].items():
        timing = declaration["timing"]
        if timing == "terminal" and is_last and name not in names:
            names.append(name)
        elif timing == "restore" and completion_timing == "restore" and name not in names:
            names.append(name)
        elif timing == "on_rejection" and not accepted and name not in names:
            names.append(name)
    return names


def evaluate_teaching_spec(spec: dict, actions: list[dict]) -> dict:
    """按规格语义独立执行动作序列，返回通过共享契约校验的语义轨迹。"""
    contracts.validate_teaching_spec(spec)
    if type(actions) is not list or len(actions) > MAX_STEPS:
        _fail("语义动作序列非法")
    digest = contracts.teaching_spec_digest(spec)
    family = _family_of(spec)
    engine = _engine_for(spec, family)
    action_map = {action["name"]: action for action in spec["actions"]}
    initial_state = engine.initial_state()
    model = engine.initial_model()
    steps: list[dict] = []
    violations: list[dict] = []

    def record_violation(code: str, index: int) -> None:
        violations.append({"code": code, "step": index})
        if len(violations) > MAX_VIOLATIONS:
            trimmed = violations[-(MAX_VIOLATIONS - 1):]
            violations[:] = [{"code": "violations_truncated", "step": None}] + trimmed

    total = len(actions)
    for position, raw in enumerate(actions, 1):
        if type(raw) is not dict or set(raw) - {"action", "args"} or "action" not in raw:
            _fail("语义动作项非法")
        name = raw["action"]
        if type(name) is not str or name not in action_map:
            _fail("未知语义动作")
        raw_args = raw.get("args", {})
        if type(raw_args) is not dict:
            _fail("动作参数非法")
        args = _clone(raw_args)
        action = action_map[name]
        _validate_args(action, args)
        accepted, updated_model, code = engine.apply(model, action, args)
        state = engine._render(updated_model)
        selected = _selected_observables(spec, action, accepted, position == total)
        observables = {key: _clone(state[key]) for key in selected}
        steps.append({
            "index": position,
            "action": name,
            "args": _clone(args),
            "accepted": bool(accepted),
            "state": _clone(state),
            "observables": observables,
        })
        if code is not None:
            record_violation(code, position)
        model = updated_model

    terminal_state = engine._render(model)
    trace = {
        "schema": contracts.SEMANTIC_TRACE_SCHEMA,
        "spec_digest": digest,
        "initial_state": initial_state,
        "steps": steps,
        "terminal_state": terminal_state,
        "violations": violations,
    }
    contracts.validate_semantic_trace(trace, spec)
    return trace


def _observables_match_state(step: dict) -> bool:
    observables = step.get("observables")
    state = step.get("state")
    if type(observables) is not dict or type(state) is not dict:
        return False
    for key, value in observables.items():
        if key not in state or not _same_value(state[key], value):
            return False
    return True


def _ring_state_consistent(state: Any, capacity: Any) -> bool:
    if type(state) is not dict or type(capacity) is not int or capacity < 1:
        return False
    slots = state.get("slots")
    items = state.get("items")
    size = state.get("size")
    head = state.get("head")
    tail = state.get("tail")
    count = state.get("count")
    wrap_count = state.get("wrap_count")
    if type(slots) is not list or len(slots) != capacity:
        return False
    if type(head) is not int or not 0 <= head < capacity:
        return False
    if type(tail) is not int or not 0 <= tail < capacity:
        return False
    if type(count) is not int or not 0 <= count <= capacity:
        return False
    if type(wrap_count) is not int or wrap_count < 0:
        return False
    if type(items) is not list or type(size) is not int or size != count or len(items) != count:
        return False
    if sum(1 for value in slots if value is not None) != count:
        return False
    if tail != (head + count) % capacity:
        return False
    expected = [slots[(head + offset) % capacity] for offset in range(count)]
    return _same_value(items, expected)


def _linear_state_checks(state: Any, step: int | None, engine: _LinearEngine) -> list[tuple[str, bool, int | None]]:
    checks: list[tuple[str, bool, int | None]] = []
    if type(state) is not dict:
        checks = [("linear_size_matches_items", False, step),
                  ("linear_capacity_respected", False, step)]
        if engine.ring_mode:
            checks.append(("ring_state_consistent", False, step))
        return checks
    items = state.get("items")
    size = state.get("size")
    size_ok = type(items) is list and type(size) is int and size == len(items)
    checks.append(("linear_size_matches_items", size_ok, step))
    if type(items) is list:
        cap_ok = engine.capacity is None or len(items) <= engine.capacity
    else:
        cap_ok = False
    checks.append(("linear_capacity_respected", cap_ok, step))
    if engine.ring_mode:
        checks.append(("ring_state_consistent",
                       _ring_state_consistent(state, engine.capacity), step))
    return checks


def _tree_state_checks(state: Any, step: int | None, engine: _TreeEngine) -> list[tuple[str, bool, int | None]]:
    checks: list[tuple[str, bool, int | None]] = []
    if type(state) is not dict:
        return [
            ("tree_node_count_matches_nodes", False, step),
            ("tree_structure_valid", False, step),
            ("tree_traversal_covers_nodes", False, step),
            ("tree_traversals_match_structure", False, step),
            ("tree_capacity_respected", False, step),
        ]
    nodes = state.get("nodes")
    root = state.get("root")
    count = state.get("node_count")
    count_ok = type(nodes) is dict and type(count) is int and count == len(nodes)
    checks.append(("tree_node_count_matches_nodes", count_ok, step))
    structure_ok = _tree_structure_ok(root, nodes)
    checks.append(("tree_structure_valid", structure_ok, step))
    if type(nodes) is dict:
        cap_ok = engine.capacity is None or len(nodes) <= engine.capacity
    else:
        cap_ok = False
    checks.append(("tree_capacity_respected", cap_ok, step))
    preorder = state.get("preorder")
    inorder = state.get("inorder")
    postorder = state.get("postorder")
    if structure_ok and all(type(seq) is list for seq in (preorder, inorder, postorder)):
        keys = set(nodes.keys())
        cover = all(len(seq) == len(nodes) and len(set(seq)) == len(seq) and set(seq) == keys
                    for seq in (preorder, inorder, postorder))
        checks.append(("tree_traversal_covers_nodes", cover, step))
        traversals = _tree_traversals(root, nodes)
        assert traversals is not None
        matches = (_same_value(preorder, traversals[0]) and _same_value(inorder, traversals[1])
                   and _same_value(postorder, traversals[2]))
        checks.append(("tree_traversals_match_structure", matches, step))
    else:
        checks.append(("tree_traversal_covers_nodes", False, step))
        checks.append(("tree_traversals_match_structure", False, step))
    return checks


def _recursion_state_checks(state: Any, step: int | None,
                             engine: _RecursionEngine) -> list[tuple[str, bool, int | None]]:
    checks: list[tuple[str, bool, int | None]] = []
    if type(state) is not dict:
        return [
            ("recursion_call_depth_within_limit", False, step),
            ("recursion_current_matches_stack", False, step),
            ("recursion_phase_valid", False, step),
            ("recursion_base_terminates", False, step),
        ]
    stack = state.get("call_stack")
    stack_ok = type(stack) is list and all(_is_int(value) for value in stack)
    depth_ok = stack_ok and len(stack) <= engine.max_depth
    checks.append(("recursion_call_depth_within_limit", depth_ok, step))
    if stack_ok:
        expected_current = stack[-1] if stack else None
        current_ok = _same_value(state.get("current"), expected_current)
    else:
        current_ok = False
    checks.append(("recursion_current_matches_stack", current_ok, step))
    phase = state.get("phase")
    phase_ok = type(phase) is str and phase in ("idle", "descending", "base", "returning", "done")
    checks.append(("recursion_phase_valid", phase_ok, step))
    finished = state.get("finished")
    if finished is True:
        expected_result = engine.result_for(state.get("input_value"))
        terminate_ok = (
            stack_ok and stack == [] and phase == "done"
            and expected_result is not None
            and _same_value(state.get("last_return"), expected_result)
        )
    elif finished is False:
        terminate_ok = not (stack_ok and stack == [] and phase == "done")
    else:
        terminate_ok = False
    checks.append(("recursion_base_terminates", terminate_ok, step))
    return checks


def _tournament_state_checks(state: Any, step: int | None,
                             engine: _TournamentEngine) -> list[tuple[str, bool, int | None]]:
    checks: list[tuple[str, bool, int | None]] = []
    if type(state) is not dict:
        return [
            ("tournament_leaves_valid", False, step),
            ("tournament_winner_matches_leaves", False, step),
            ("tournament_tie_leftmost", False, step),
        ]
    leaves = state.get("leaves")
    valid = (
        type(leaves) is list and 1 <= len(leaves) <= MAX_TOURNAMENT_LEAVES
        and all(_is_finite_number(value) for value in leaves)
    )
    checks.append(("tournament_leaves_valid", valid, step))
    if valid:
        expected_value, expected_index = engine._winner(leaves)
        checks.append((
            "tournament_winner_matches_leaves",
            _is_finite_number(state.get("winner_value")) and state.get("winner_value") == expected_value,
            step,
        ))
        checks.append((
            "tournament_tie_leftmost",
            type(state.get("winner_index")) is int and state.get("winner_index") == expected_index,
            step,
        ))
    else:
        checks.append(("tournament_winner_matches_leaves", False, step))
        checks.append(("tournament_tie_leftmost", False, step))
    return checks


def _shared_stack_slots_consistent(state: Any, capacity: Any) -> bool:
    if type(state) is not dict or type(capacity) is not int or capacity < 1:
        return False
    slots = state.get("slots")
    stack_a = state.get("stack_a")
    stack_b = state.get("stack_b")
    size_a = state.get("size_a")
    size_b = state.get("size_b")
    count = state.get("count")
    top_a = state.get("top_a")
    top_b = state.get("top_b")
    if type(slots) is not list or len(slots) != capacity:
        return False
    if not all(type(value) is int for value in (size_a, size_b, count, top_a, top_b)):
        return False
    if size_a < 0 or size_b < 0 or size_a + size_b > capacity or count != size_a + size_b:
        return False
    if top_a != size_a - 1 or top_b != capacity - size_b:
        return False
    if type(stack_a) is not list or type(stack_b) is not list:
        return False
    if len(stack_a) != size_a or len(stack_b) != size_b:
        return False
    if any(slots[index] is None for index in range(size_a)):
        return False
    if any(slots[index] is not None for index in range(size_a, capacity - size_b)):
        return False
    if any(slots[index] is None for index in range(capacity - size_b, capacity)):
        return False
    if not _same_value(stack_a, slots[:size_a]):
        return False
    expected_b = list(reversed(slots[capacity - size_b:])) if size_b else []
    return _same_value(stack_b, expected_b)


def _queue_adapter_state_consistent(state: Any, capacity: Any) -> bool:
    if type(state) is not dict or type(capacity) is not int or capacity < 1:
        return False
    in_stack = state.get("in_stack")
    out_stack = state.get("out_stack")
    items = state.get("items")
    size = state.get("size")
    in_size = state.get("in_size")
    out_size = state.get("out_size")
    transfer_count = state.get("transfer_count")
    if not all(type(value) is list for value in (in_stack, out_stack, items)):
        return False
    if not all(type(value) is int for value in (size, in_size, out_size, transfer_count)):
        return False
    if in_size != len(in_stack) or out_size != len(out_stack):
        return False
    if size != in_size + out_size or size > capacity or transfer_count < 0:
        return False
    expected = list(reversed(out_stack)) + in_stack
    return _same_value(items, expected)


def _multi_stack_state_checks(state: Any, step: int | None, engine: _MultiStackEngine) -> list[tuple[str, bool, int | None]]:
    if type(state) is not dict:
        if engine.mode == "shared":
            return [
                ("multi_stack_slots_consistent", False, step),
                ("multi_stack_capacity_respected", False, step),
            ]
        return [
            ("queue_adapter_stacks_consistent", False, step),
            ("queue_adapter_capacity_respected", False, step),
        ]
    if engine.mode == "shared":
        slots_ok = _shared_stack_slots_consistent(state, engine.capacity)
        count = state.get("count")
        capacity_ok = type(count) is int and 0 <= count <= engine.capacity
        return [
            ("multi_stack_slots_consistent", slots_ok, step),
            ("multi_stack_capacity_respected", capacity_ok, step),
        ]
    stacks_ok = _queue_adapter_state_consistent(state, engine.capacity)
    size = state.get("size")
    items = state.get("items")
    capacity_ok = (type(size) is int and type(items) is list
                   and 0 <= size <= engine.capacity and size == len(items))
    return [
        ("queue_adapter_stacks_consistent", stacks_ok, step),
        ("queue_adapter_capacity_respected", capacity_ok, step),
    ]


def _record_multiset_equal(left_keys: Any, left_labels: Any,
                           right_keys: Any, right_labels: Any) -> bool:
    if not all(type(value) is list for value in (left_keys, left_labels, right_keys, right_labels)):
        return False
    if (len(left_keys) != len(left_labels) or len(right_keys) != len(right_labels)
            or len(left_keys) != len(right_keys)):
        return False
    remaining = [[key, label] for key, label in zip(right_keys, right_labels)]
    for key, label in zip(left_keys, left_labels):
        for index, pair in enumerate(remaining):
            if _same_value(key, pair[0]) and _same_value(label, pair[1]):
                remaining.pop(index)
                break
        else:
            return False
    return not remaining


def _sorting_stable_equal_order(initial_keys: Any, initial_labels: Any,
                                keys: Any, labels: Any) -> bool:
    if not all(type(value) is list for value in (initial_keys, initial_labels, keys, labels)):
        return False
    if (len(initial_keys) != len(initial_labels) or len(keys) != len(labels)
            or len(initial_keys) != len(keys)):
        return False
    distinct_keys: list[Any] = []
    for key in initial_keys:
        if not any(_same_value(key, existing) for existing in distinct_keys):
            distinct_keys.append(key)
    for key in distinct_keys:
        initial_order = [label for item_key, label in zip(initial_keys, initial_labels)
                         if _same_value(item_key, key)]
        current_order = [label for item_key, label in zip(keys, labels)
                         if _same_value(item_key, key)]
        if not _same_value(initial_order, current_order):
            return False
    return True


def _sorting_state_checks(state: Any, step: int | None, engine: _SortingEngine) -> list[tuple[str, bool, int | None]]:
    base_codes = [
        "sorting_keys_labels_aligned",
        "sorting_records_preserved",
        "sorting_is_sorted_matches_keys",
        "sorting_done_means_sorted",
        "sorting_counts_valid",
    ]
    if engine.algorithm == "insertion":
        base_codes.append("sorting_stable_preserves_equal_order")
    if type(state) is not dict:
        return [(code, False, step) for code in base_codes]
    keys = state.get("keys")
    labels = state.get("labels")
    size = state.get("size")
    aligned = (type(keys) is list and type(labels) is list and len(keys) == len(labels)
               and type(size) is int and size == len(keys))
    checks: list[tuple[str, bool, int | None]] = []
    checks.append(("sorting_keys_labels_aligned", aligned, step))
    initial_keys = state.get("initial_keys", engine.initial_keys)
    initial_labels = state.get("initial_labels", engine.initial_labels)
    preserved = aligned and _record_multiset_equal(
        initial_keys, initial_labels, keys, labels)
    checks.append(("sorting_records_preserved", preserved, step))
    computed_sorted = (aligned and all(keys[index] >= keys[index - 1]
                                       for index in range(1, len(keys))))
    sorted_flag_ok = (aligned and type(state.get("is_sorted")) is bool
                      and state.get("is_sorted") == computed_sorted)
    checks.append(("sorting_is_sorted_matches_keys", sorted_flag_ok, step))
    done = state.get("done")
    done_ok = (aligned and type(done) is bool and (not done or computed_sorted))
    checks.append(("sorting_done_means_sorted", done_ok, step))
    compare_count = state.get("compare_count")
    swap_count = state.get("swap_count")
    counts_ok = (aligned and type(compare_count) is int and type(swap_count) is int
                 and compare_count >= 0 and swap_count >= 0 and swap_count <= compare_count
                 and compare_count <= len(keys) * (len(keys) - 1) // 2)
    checks.append(("sorting_counts_valid", counts_ok, step))
    if engine.algorithm == "insertion":
        stable_ok = aligned and _sorting_stable_equal_order(
            initial_keys, initial_labels, keys, labels)
        checks.append(("sorting_stable_preserves_equal_order", stable_ok, step))
    return checks


def _hash_state_checks(state: Any, step: int | None, engine: _HashTableEngine) -> list[tuple[str, bool, int | None]]:
    base_codes = [
        "hash_slots_valid",
        "hash_size_tombstones_consistent",
        "hash_occupied_keys_unique",
        "hash_present_keys_findable",
        "hash_probes_valid",
    ]
    if type(state) is not dict:
        return [(code, False, step) for code in base_codes]
    capacity = engine.capacity
    states = state.get("states")
    keys = state.get("keys")
    slot_values = state.get("values")
    slots_valid = (type(states) is list and type(keys) is list and type(slot_values) is list
                   and len(states) == capacity and len(keys) == capacity
                   and len(slot_values) == capacity)
    occupied_keys: list[int] = []
    occupied_count = 0
    tombstone_slots = 0
    if slots_valid:
        for index in range(capacity):
            slot_state = states[index]
            key = keys[index]
            value = slot_values[index]
            if slot_state in ("empty", "tombstone"):
                if key is not None or value is not None:
                    slots_valid = False
                    break
                if slot_state == "tombstone":
                    tombstone_slots += 1
            elif slot_state == "occupied":
                if (not _is_int(key) or key < 0 or type(value) is not str
                        or not 1 <= len(value) <= MAX_LABEL):
                    slots_valid = False
                    break
                occupied_count += 1
                occupied_keys.append(key)
            else:
                slots_valid = False
                break
    checks: list[tuple[str, bool, int | None]] = []
    checks.append(("hash_slots_valid", slots_valid, step))
    size = state.get("size")
    tombstone_count = state.get("tombstone_count")
    size_ok = (slots_valid and type(size) is int and type(tombstone_count) is int
               and size == occupied_count and tombstone_count == tombstone_slots
               and 0 <= size + tombstone_count <= capacity)
    checks.append(("hash_size_tombstones_consistent", size_ok, step))
    unique_ok = slots_valid and len(set(occupied_keys)) == len(occupied_keys)
    checks.append(("hash_occupied_keys_unique", unique_ok, step))
    findable_ok = slots_valid

    def findable(key: int) -> bool:
        start = key % capacity
        for offset in range(capacity):
            index = (start + offset) % capacity
            if states[index] == "empty":
                return False
            if states[index] == "occupied" and keys[index] == key:
                return True
        return False

    if findable_ok:
        findable_ok = all(findable(key) for key in occupied_keys)
    checks.append(("hash_present_keys_findable", findable_ok, step))
    probes = state.get("probes")
    probe_count = state.get("probe_count")
    probes_ok = (type(probes) is list and len(probes) <= capacity
                 and all(_is_int(item) and 0 <= item < capacity for item in probes)
                 and len(set(probes)) == len(probes)
                 and type(probe_count) is int and probe_count >= 0
                 and probe_count >= len(probes))
    checks.append(("hash_probes_valid", probes_ok, step))
    return checks


def _graph_adjacency_valid(adjacency: Any, directed: bool, expected: dict[str, list[str]]) -> bool:
    if type(adjacency) is not dict or not 1 <= len(adjacency) <= MAX_GRAPH_VERTICES:
        return False
    if not _same_value(adjacency, expected):
        return False
    for vertex, neighbors in adjacency.items():
        if type(vertex) is not str or not 1 <= len(vertex) <= MAX_LABEL:
            return False
        if type(neighbors) is not list or len(neighbors) > MAX_GRAPH_VERTICES:
            return False
        if neighbors != sorted(neighbors) or len(set(neighbors)) != len(neighbors):
            return False
        for neighbor in neighbors:
            if type(neighbor) is not str or not 1 <= len(neighbor) <= MAX_LABEL:
                return False
            if neighbor == vertex or neighbor not in adjacency:
                return False
    if not directed:
        for vertex, neighbors in adjacency.items():
            for neighbor in neighbors:
                if vertex not in adjacency[neighbor]:
                    return False
    return True


def _graph_state_checks(state: Any, step: int | None, engine: _GraphEngine) -> list[tuple[str, bool, int | None]]:
    base_codes = [
        "graph_adjacency_valid",
        "graph_frontier_visited_disjoint",
        "graph_visited_count_matches_step",
        "graph_done_means_no_frontier",
        "graph_visited_order_connected",
        "graph_frontier_reachable",
    ]
    if type(state) is not dict:
        return [(code, False, step) for code in base_codes]
    checks: list[tuple[str, bool, int | None]] = []
    adjacency = state.get("adjacency")
    adjacency_ok = _graph_adjacency_valid(adjacency, engine.directed, engine.initial_adjacency)
    if adjacency_ok and "initial_adjacency" in state:
        adjacency_ok = _same_value(state.get("initial_adjacency"), adjacency)
    checks.append(("graph_adjacency_valid", adjacency_ok, step))
    frontier = state.get("frontier")
    visited = state.get("visited")
    lists_valid = (type(frontier) is list and type(visited) is list
                   and all(type(vertex) is str and vertex in engine.initial_adjacency
                           for vertex in [*frontier, *visited]))
    disjoint_ok = (lists_valid
                   and len(set(frontier)) == len(frontier)
                   and len(set(visited)) == len(visited)
                   and not (set(frontier) & set(visited)))
    checks.append(("graph_frontier_visited_disjoint", disjoint_ok, step))
    last_visited = state.get("last_visited")
    step_count = state.get("step_count")
    count_ok = (lists_valid and type(step_count) is int and step_count >= 0
                and step_count == len(visited))
    if count_ok:
        if visited:
            count_ok = (type(last_visited) is str and last_visited == visited[-1]
                        and last_visited in engine.initial_adjacency)
        else:
            count_ok = last_visited is None
    checks.append(("graph_visited_count_matches_step", count_ok, step))
    done = state.get("done")
    done_ok = (type(done) is bool and type(frontier) is list
               and done == (len(frontier) == 0))
    checks.append(("graph_done_means_no_frontier", done_ok, step))
    order_ok = lists_valid
    if order_ok and visited:
        if visited[0] != engine.start:
            order_ok = False
        else:
            for index in range(1, len(visited)):
                vertex = visited[index]
                if not any(vertex in engine.initial_adjacency[earlier]
                           for earlier in visited[:index]
                           if earlier in engine.initial_adjacency):
                    order_ok = False
                    break
    checks.append(("graph_visited_order_connected", order_ok, step))
    reachable_ok = lists_valid
    if reachable_ok:
        if not visited:
            reachable_ok = frontier == [engine.start]
        else:
            reachable_ok = all(
                any(vertex in engine.initial_adjacency[earlier] for earlier in visited
                    if earlier in engine.initial_adjacency)
                for vertex in frontier
            )
    checks.append(("graph_frontier_reachable", reachable_ok, step))
    return checks


def _family_state_checks(family: str, state: Any, step: int | None, engine: Any) -> list[tuple[str, bool, int | None]]:
    if family == FAMILY_LINEAR:
        return _linear_state_checks(state, step, engine)
    if family == FAMILY_TREE:
        return _tree_state_checks(state, step, engine)
    if family == FAMILY_TOURNAMENT:
        return _tournament_state_checks(state, step, engine)
    if family == FAMILY_MULTI_STACK:
        return _multi_stack_state_checks(state, step, engine)
    if family == FAMILY_SORTING:
        return _sorting_state_checks(state, step, engine)
    if family == FAMILY_HASH_TABLE:
        return _hash_state_checks(state, step, engine)
    if family == FAMILY_GRAPH:
        return _graph_state_checks(state, step, engine)
    return _recursion_state_checks(state, step, engine)


def independent_property_checks(spec: dict, trace: dict) -> list[dict]:
    """独立检查语义轨迹与规格不变量，不输出原值、原文或快照内容。"""
    contracts.validate_teaching_spec(spec)
    family = _family_of(spec)
    engine = _engine_for(spec, family)
    digest = contracts.teaching_spec_digest(spec)
    if type(trace) is not dict:
        return [{"code": "trace_structure_valid", "holds": False, "step": None}]
    required = {"schema", "spec_digest", "initial_state", "steps", "terminal_state"}
    allowed = required | {"violations"}
    if (set(trace) - allowed or required - set(trace)
            or trace.get("schema") != contracts.SEMANTIC_TRACE_SCHEMA
            or type(trace.get("spec_digest")) is not str
            or type(trace.get("initial_state")) is not dict
            or type(trace.get("terminal_state")) is not dict
            or type(trace.get("steps")) is not list
            or len(trace["steps"]) > 128):
        return [{"code": "trace_structure_valid", "holds": False, "step": None}]

    checks: list[dict] = []

    def add(code: str, holds: bool, step: int | None = None) -> None:
        checks.append({"code": code, "holds": bool(holds), "step": step})

    add("spec_trace_digest_matches", trace["spec_digest"] == digest)
    action_map = {action["name"]: action for action in spec["actions"]}
    model = engine.initial_model()
    expected_initial = engine.initial_state()
    add("initial_state_matches_expected", _same_value(trace["initial_state"], expected_initial))
    for code, holds, step in _family_state_checks(family, trace["initial_state"], None, engine):
        add(code, holds, step)

    previous_trace_state = trace["initial_state"]
    previous_expected_state = expected_initial
    expected_accepted_count = 0
    actual_accepted_count = 0
    rejections_preserved = True
    replay_ok = True
    violations = trace.get("violations", [])
    if type(violations) is not list:
        add("trace_violations_valid", False)
        violations = []
    violations_truncated = any(
        type(item) is dict and item.get("code") == "violations_truncated"
        for item in violations
    )

    for position, step in enumerate(trace["steps"], 1):
        if (type(step) is not dict or set(step) != {"index", "action", "args", "accepted", "state", "observables"}
                or step.get("index") != position or type(step.get("action")) is not str
                or type(step.get("args")) is not dict or type(step.get("accepted")) is not bool
                or type(step.get("state")) is not dict or type(step.get("observables")) is not dict):
            add("trace_step_structure_valid", False, position)
            replay_ok = False
            previous_trace_state = step.get("state") if type(step) is dict and type(step.get("state")) is dict else previous_trace_state
            continue
        name = step["action"]
        args = step["args"]
        accepted_actual = step["accepted"]
        if accepted_actual:
            actual_accepted_count += 1
        action = action_map.get(name)
        if action is None:
            add("trace_action_declared", False, position)
            replay_ok = False
            if not accepted_actual:
                preserved = _same_value(step["state"], previous_trace_state)
                add("rejection_preserves_state", preserved, position)
                rejections_preserved = rejections_preserved and preserved
            previous_trace_state = step["state"]
            continue
        try:
            _validate_args(action, args)
            expected_accepted, next_model, expected_code = engine.apply(model, action, _clone(args))
        except ValueError:
            add("trace_action_valid", False, position)
            replay_ok = False
            previous_trace_state = step["state"]
            continue
        if expected_accepted:
            expected_accepted_count += 1
        expected_state = engine._render(next_model)
        add("step_accepted_matches_expected", accepted_actual == expected_accepted, position)
        add("step_state_matches_expected", _same_value(step["state"], expected_state), position)
        add("step_observables_match_state", _observables_match_state(step), position)

        actual_codes = {
            item["code"] for item in violations
            if type(item) is dict and item.get("step") == position and type(item.get("code")) is str
        }
        expected_codes = {expected_code} if expected_code is not None else set()
        if violations_truncated and not actual_codes and expected_code is not None:
            violation_ok = True
        else:
            violation_ok = actual_codes == expected_codes
        add("step_violation_matches", violation_ok, position)

        if not expected_accepted or not accepted_actual:
            preserved = _same_value(step["state"], previous_trace_state)
            add("rejection_preserves_state", preserved, position)
            rejections_preserved = rejections_preserved and preserved

        if action["name"] == "reset" and accepted_actual and expected_accepted:
            state = step["state"]
            if family == FAMILY_LINEAR:
                restore_ok = _same_value(state.get("items"), engine.initial_items)
                if engine.ring_mode:
                    initial_ring = engine.initial_state()
                    restore_ok = restore_ok and all(
                        _same_value(state.get(key), initial_ring.get(key))
                        for key in ("slots", "head", "tail", "count", "wrap_count")
                    )
                add("linear_reset_restores_initial", restore_ok, position)
            elif family == FAMILY_TREE:
                restore_ok = (_same_value(state.get("nodes"), engine.initial_nodes)
                              and state.get("root") == engine.initial_root)
                add("tree_reset_restores_initial", restore_ok, position)
            elif family == FAMILY_TOURNAMENT:
                initial_tournament = engine.initial_state()
                restore_ok = all(
                    _same_value(state.get(key), initial_tournament.get(key))
                    for key in ("leaves", "winner_value", "winner_index")
                )
                add("tournament_reset_restores_initial", restore_ok, position)
            elif family == FAMILY_MULTI_STACK:
                add("multi_stack_reset_restores_initial",
                    _same_value(state, engine.initial_state()), position)
            elif family == FAMILY_SORTING:
                add("sorting_reset_restores_initial",
                    _same_value(state, engine.initial_state()), position)
            elif family == FAMILY_HASH_TABLE:
                add("hash_reset_restores_initial",
                    _same_value(state, engine.initial_state()), position)
            elif family == FAMILY_GRAPH:
                add("graph_reset_restores_initial",
                    _same_value(state, engine.initial_state()), position)
            else:
                restore_ok = (state.get("call_stack") == [] and state.get("phase") == "idle"
                              and state.get("finished") is False and state.get("last_return") is None)
                add("recursion_reset_restores_initial", restore_ok, position)

        if family == FAMILY_RECURSION and accepted_actual and expected_accepted:
            state = step["state"]
            phase = state.get("phase")
            returned_from = state.get("last_return_from")
            if phase in ("returning", "done") and returned_from is not None:
                previous_return = previous_expected_state.get("last_return")
                if _same_value(returned_from, engine.base):
                    expected_return = engine.base
                elif _is_int(returned_from) and _is_int(previous_return):
                    expected_return = (returned_from + previous_return if engine.operation == "sum"
                                       else returned_from * previous_return)
                else:
                    expected_return = None
                propagation_ok = expected_return is not None and _same_value(state.get("last_return"), expected_return)
                add("recursion_return_propagation", propagation_ok, position)

        if family == FAMILY_LINEAR:
            add("linear_items_match_semantics",
                _same_value(step["state"].get("items"), expected_state.get("items")), position)
            if engine.ring_mode and action["name"] != "reset":
                previous_wrap = previous_expected_state.get("wrap_count", 0)
                current_wrap = step["state"].get("wrap_count")
                add("ring_wrap_count_monotonic",
                    type(previous_wrap) is int and type(current_wrap) is int
                    and current_wrap >= previous_wrap, position)
        elif family == FAMILY_TREE:
            structure_matches = (_same_value(step["state"].get("nodes"), expected_state.get("nodes"))
                                 and _same_value(step["state"].get("root"), expected_state.get("root")))
            add("tree_structure_matches_semantics", structure_matches, position)
        elif family == FAMILY_TOURNAMENT:
            keys = ("leaves", "winner_value", "winner_index")
            state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                for key in keys)
            add("tournament_state_matches_semantics", state_matches, position)
        elif family == FAMILY_MULTI_STACK:
            if engine.mode == "shared":
                keys = ("slots", "stack_a", "stack_b", "size_a", "size_b",
                        "count", "top_a", "top_b", "last_result")
                state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                    for key in keys)
                add("multi_stack_state_matches_semantics", state_matches, position)
            else:
                keys = ("in_stack", "out_stack", "items", "size", "in_size",
                        "out_size", "transfer_count", "last_result")
                state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                    for key in keys)
                add("queue_adapter_state_matches_semantics", state_matches, position)
                if action["name"] != "reset":
                    previous_transfer = previous_expected_state.get("transfer_count", 0)
                    current_transfer = step["state"].get("transfer_count")
                    add("queue_adapter_transfer_count_monotonic",
                        type(previous_transfer) is int and type(current_transfer) is int
                        and current_transfer >= previous_transfer, position)
        elif family == FAMILY_SORTING:
            keys = ("keys", "labels", "size", "algorithm", "done", "is_sorted",
                    "compare_count", "swap_count", "last_action", "pass_index",
                    "cursor", "min_index")
            state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                for key in keys)
            add("sorting_state_matches_semantics", state_matches, position)
            if action["name"] != "reset":
                previous_compare = previous_expected_state.get("compare_count", 0)
                current_compare = step["state"].get("compare_count")
                previous_swap = previous_expected_state.get("swap_count", 0)
                current_swap = step["state"].get("swap_count")
                add("sorting_counts_monotonic",
                    type(previous_compare) is int and type(current_compare) is int
                    and type(previous_swap) is int and type(current_swap) is int
                    and current_compare >= previous_compare and current_swap >= previous_swap,
                    position)
        elif family == FAMILY_HASH_TABLE:
            keys = ("capacity", "states", "keys", "values", "size", "tombstone_count",
                    "last_result", "last_action", "probes", "probe_count")
            state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                for key in keys)
            add("hash_state_matches_semantics", state_matches, position)
            if action["name"] != "reset":
                previous_probes = previous_expected_state.get("probe_count", 0)
                current_probes = step["state"].get("probe_count")
                add("hash_probe_count_monotonic",
                    type(previous_probes) is int and type(current_probes) is int
                    and current_probes >= previous_probes, position)
        elif family == FAMILY_GRAPH:
            keys = ("adjacency", "traversal", "start", "directed", "frontier",
                    "visited", "last_visited", "step_count", "done")
            state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                for key in keys)
            add("graph_state_matches_semantics", state_matches, position)
            if action["name"] != "reset":
                previous_steps = previous_expected_state.get("step_count", 0)
                current_steps = step["state"].get("step_count")
                add("graph_step_count_monotonic",
                    type(previous_steps) is int and type(current_steps) is int
                    and current_steps >= previous_steps, position)
        else:
            keys = ("call_stack", "current", "phase", "last_return", "last_return_from", "finished")
            state_matches = all(_same_value(step["state"].get(key), expected_state.get(key))
                                for key in keys)
            add("recursion_state_matches_semantics", state_matches, position)
        for code, holds, label in _family_state_checks(family, step["state"], position, engine):
            add(code, holds, label)

        previous_trace_state = step["state"]
        previous_expected_state = expected_state
        model = next_model

    expected_terminal = engine._render(model)
    add("terminal_state_matches_expected", _same_value(trace["terminal_state"], expected_terminal))
    add("accepted_count_matches_expected", actual_accepted_count == expected_accepted_count)
    add("rejection_side_effects_absent", rejections_preserved)
    for code, holds, step in _family_state_checks(family, trace["terminal_state"], None, engine):
        add(code, holds, step)
    if family == FAMILY_LINEAR:
        add("linear_items_match_semantics",
            _same_value(trace["terminal_state"].get("items"), expected_terminal.get("items")))
    elif family == FAMILY_TREE:
        add("tree_structure_matches_semantics",
            _same_value(trace["terminal_state"].get("nodes"), expected_terminal.get("nodes")))
    elif family == FAMILY_TOURNAMENT:
        keys = ("leaves", "winner_value", "winner_index")
        add("tournament_state_matches_semantics",
            all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key))
                for key in keys))
    elif family == FAMILY_MULTI_STACK:
        if engine.mode == "shared":
            keys = ("slots", "stack_a", "stack_b", "size_a", "size_b",
                    "count", "top_a", "top_b", "last_result")
            add("multi_stack_state_matches_semantics",
                all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key))
                    for key in keys))
        else:
            keys = ("in_stack", "out_stack", "items", "size", "in_size",
                    "out_size", "transfer_count", "last_result")
            add("queue_adapter_state_matches_semantics",
                all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key))
                    for key in keys))
    elif family == FAMILY_SORTING:
        keys = ("keys", "labels", "size", "algorithm", "done", "is_sorted",
                "compare_count", "swap_count", "last_action", "pass_index",
                "cursor", "min_index")
        add("sorting_state_matches_semantics",
            all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key))
                for key in keys))
    elif family == FAMILY_HASH_TABLE:
        keys = ("capacity", "states", "keys", "values", "size", "tombstone_count",
                "last_result", "last_action", "probes", "probe_count")
        add("hash_state_matches_semantics",
            all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key))
                for key in keys))
    elif family == FAMILY_GRAPH:
        keys = ("adjacency", "traversal", "start", "directed", "frontier",
                "visited", "last_visited", "step_count", "done")
        add("graph_state_matches_semantics",
            all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key))
                for key in keys))
    else:
        keys = ("call_stack", "current", "phase", "last_return", "last_return_from", "finished")
        add("recursion_state_matches_semantics",
            all(_same_value(trace["terminal_state"].get(key), expected_terminal.get(key)) for key in keys))
    if not replay_ok:
        add("trace_replay_complete", False)
    return checks


def _linear_example() -> dict:
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "linear_deque",
        "source": {"origin": "clarified_default", "references": ["合成教学规格示例"]},
        "semantics": {
            "family": FAMILY_LINEAR,
            "front": "left",
            "rear": "right",
            "capacity": 4,
            "empty_removal": "reject",
            "elements": ["string"],
        },
        "initial_state": {
            "items": [],
            "size": 0,
            "last_result": None,
            "initial_items": [],
        },
        "actions": [
            {
                "name": "push_front",
                "kind": "mutation",
                "params": [{"name": "value", "kind": "string", "required": True}],
                "preconditions": ["当前容量未满"],
                "completion": {"timing": "after_action", "observables": ["items", "size"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "items_on_rejection"]},
            },
            {
                "name": "push_rear",
                "kind": "mutation",
                "params": [{"name": "value", "kind": "string", "required": True}],
                "preconditions": ["当前容量未满"],
                "completion": {"timing": "after_action", "observables": ["items", "size"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "items_on_rejection"]},
            },
            {
                "name": "pop_front",
                "kind": "query",
                "params": [],
                "preconditions": ["当前结构非空"],
                "completion": {"timing": "after_action", "observables": ["items", "size", "last_result"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "last_result", "items_on_rejection"]},
            },
            {
                "name": "pop_rear",
                "kind": "query",
                "params": [],
                "preconditions": ["当前结构非空"],
                "completion": {"timing": "after_action", "observables": ["items", "size", "last_result"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "last_result", "items_on_rejection"]},
            },
            {
                "name": "peek_front",
                "kind": "query",
                "params": [],
                "preconditions": ["当前结构非空"],
                "completion": {"timing": "after_action", "observables": ["items", "size", "last_result"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "last_result", "items_on_rejection"]},
            },
            {
                "name": "peek_rear",
                "kind": "query",
                "params": [],
                "preconditions": ["当前结构非空"],
                "completion": {"timing": "after_action", "observables": ["items", "size", "last_result"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["items", "size", "last_result", "items_on_rejection"]},
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {"timing": "restore",
                               "observables": ["items", "size", "last_result"]},
            },
        ],
        "observables": {
            "items": {"kind": "array", "item_kind": "string", "compare": "exact",
                      "timing": "after_action", "meaning": "逻辑队首到队尾顺序"},
            "size": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "last_result": {"kind": "string", "nullable": True, "compare": "exact",
                            "timing": "after_action"},
            "items_on_rejection": {"kind": "array", "item_kind": "string", "compare": "exact",
                                   "timing": "on_rejection", "meaning": "拒绝时保持不变的元素序列"},
            "initial_items": {"kind": "array", "item_kind": "string", "compare": "exact",
                              "timing": "initial"},
        },
        "invariants": [
            {"id": "size_equals_items_length", "check": "size 始终等于 items 长度",
             "observables": ["size", "items"]},
            {"id": "capacity_not_exceeded", "check": "items 长度不超过容量",
             "observables": ["items"]},
            {"id": "empty_removal_preserves_state", "check": "空结构移除被拒绝且状态保持",
             "observables": ["items", "size"]},
        ],
        "acceptance": [
            {"id": "linear_basic", "check": "按规格端点约定插入、移除、拒绝与复位均产生自洽轨迹",
             "observables": ["items", "size", "last_result"]},
        ],
        "presentation": {"front_label": "队首", "rear_label": "队尾", "show_feedback": True},
        "compatibility": {"state_schema": "linear_deque.v1"},
    }


def _tree_example() -> dict:
    nodes = {
        "A": {"left": "B", "right": "C"},
        "B": {"left": "D", "right": None},
        "C": {"left": None, "right": None},
        "D": {"left": None, "right": None},
    }
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "editable_tree",
        "source": {"origin": "clarified_default", "references": ["合成教学规格示例"]},
        "semantics": {
            "family": FAMILY_TREE,
            "tree_kind": "binary",
            "capacity": 8,
            "children": ["left", "right"],
            "traversal_fields": ["preorder", "inorder", "postorder"],
        },
        "initial_state": {
            "root": "A",
            "nodes": _clone(nodes),
            "node_count": 4,
            "preorder": ["A", "B", "D", "C"],
            "inorder": ["D", "B", "A", "C"],
            "postorder": ["D", "B", "C", "A"],
            "last_deleted": None,
            "initial_root": "A",
            "initial_nodes": _clone(nodes),
            "initial_node_count": 4,
        },
        "actions": [
            {
                "name": "insert_child",
                "kind": "mutation",
                "params": [
                    {"name": "parent", "kind": "string", "required": True},
                    {"name": "side", "kind": "enum", "values": ["left", "right"], "required": True},
                    {"name": "label", "kind": "string", "required": True},
                ],
                "preconditions": ["父节点存在且目标孩子位为空", "标签未被使用且容量未满"],
                "completion": {"timing": "after_action",
                               "observables": ["root", "nodes", "node_count",
                                               "preorder", "inorder", "postorder"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["root", "nodes", "node_count",
                                              "preorder", "inorder", "postorder"]},
            },
            {
                "name": "delete_leaf",
                "kind": "mutation",
                "params": [{"name": "label", "kind": "string", "required": True}],
                "preconditions": ["目标存在、不是根且为叶子节点"],
                "completion": {"timing": "after_action",
                               "observables": ["root", "nodes", "node_count",
                                               "preorder", "inorder", "postorder", "last_deleted"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["root", "nodes", "node_count",
                                              "preorder", "inorder", "postorder", "last_deleted"]},
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [],
                "preconditions": [],
                "completion": {"timing": "restore",
                               "observables": ["root", "nodes", "node_count",
                                               "preorder", "inorder", "postorder", "last_deleted"]},
            },
        ],
        "observables": {
            "root": {"kind": "string", "nullable": True, "compare": "exact",
                     "timing": "after_action"},
            "nodes": {"kind": "object", "compare": "exact", "timing": "after_action",
                      "meaning": "节点标签到左右孩子的映射"},
            "node_count": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "preorder": {"kind": "array", "item_kind": "string", "compare": "exact",
                         "timing": "after_action"},
            "inorder": {"kind": "array", "item_kind": "string", "compare": "exact",
                        "timing": "after_action"},
            "postorder": {"kind": "array", "item_kind": "string", "compare": "exact",
                          "timing": "after_action"},
            "last_deleted": {"kind": "string", "nullable": True, "compare": "exact",
                             "timing": "after_action"},
            "initial_root": {"kind": "string", "nullable": True, "compare": "exact",
                             "timing": "initial"},
            "initial_nodes": {"kind": "object", "compare": "exact", "timing": "initial"},
            "initial_node_count": {"kind": "number", "compare": "exact", "timing": "initial"},
        },
        "invariants": [
            {"id": "node_count_equals_nodes_length", "check": "node_count 等于 nodes 键数",
             "observables": ["node_count", "nodes"]},
            {"id": "traversals_cover_every_node", "check": "三序均覆盖每个节点且不重复",
             "observables": ["preorder", "inorder", "postorder", "nodes"]},
            {"id": "delete_rejection_preserves_structure", "check": "拒绝删除不改变树结构",
             "observables": ["root", "nodes", "node_count"]},
        ],
        "acceptance": [
            {"id": "tree_basic", "check": "按左右孩子插入、删除叶子、拒绝与复位均产生一致轨迹",
             "observables": ["root", "nodes", "preorder", "inorder", "postorder"]},
        ],
        "presentation": {"layout": "vertical", "node_style": "circle"},
        "compatibility": {"state_schema": "editable_tree.v1"},
    }


def _recursion_example() -> dict:
    return {
        "schema": contracts.TEACHING_SPEC_SCHEMA,
        "spec_version": contracts.TEACHING_SPEC_VERSION,
        "topic": "recursion_sum",
        "source": {"origin": "clarified_default", "references": ["合成教学规格示例"]},
        "semantics": {
            "family": FAMILY_RECURSION,
            "operation": "sum",
            "base_case": 0,
            "step": -1,
            "start_value": 3,
            "min_value": 0,
            "max_value": 6,
            "max_depth": 8,
        },
        "initial_state": {
            "input_value": 3,
            "call_stack": [],
            "current": None,
            "phase": "idle",
            "last_return": None,
            "last_return_from": None,
            "finished": False,
            "initial_value": 3,
            "initial_operation": "sum",
        },
        "actions": [
            {
                "name": "advance",
                "kind": "advance",
                "params": [],
                "preconditions": ["尚未到达终态"],
                "completion": {"timing": "after_action",
                               "observables": ["call_stack", "current", "phase",
                                               "last_return", "last_return_from"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["call_stack", "current", "phase",
                                              "last_return", "last_return_from", "finished"]},
            },
            {
                "name": "reset",
                "kind": "reset",
                "params": [{"name": "value", "kind": "number", "required": False}],
                "preconditions": ["value 位于允许区间且深度不超限"],
                "completion": {"timing": "restore",
                               "observables": ["input_value", "call_stack", "current",
                                               "phase", "last_return", "last_return_from",
                                               "finished", "restored_value"]},
                "rejection": {"preserves_state": True, "feedback_required": True,
                              "observables": ["input_value", "call_stack", "phase", "finished"]},
            },
        ],
        "observables": {
            "input_value": {"kind": "number", "compare": "exact", "timing": "after_action"},
            "call_stack": {"kind": "array", "item_kind": "number", "compare": "exact",
                           "timing": "after_action", "meaning": "当前活动调用栈"},
            "current": {"kind": "number", "nullable": True, "compare": "exact",
                        "timing": "after_action"},
            "phase": {"kind": "string", "compare": "exact", "timing": "after_action"},
            "last_return": {"kind": "number", "nullable": True, "compare": "exact",
                            "timing": "after_action"},
            "last_return_from": {"kind": "number", "nullable": True, "compare": "exact",
                                 "timing": "after_action"},
            "finished": {"kind": "boolean", "compare": "exact", "timing": "terminal"},
            "restored_value": {"kind": "number", "compare": "exact", "timing": "restore"},
            "initial_value": {"kind": "number", "compare": "exact", "timing": "initial"},
            "initial_operation": {"kind": "string", "compare": "exact", "timing": "initial"},
        },
        "invariants": [
            {"id": "return_value_propagates", "check": "每次返回结果等于当前帧与子结果按运算约定组合",
             "observables": ["last_return", "last_return_from", "call_stack"]},
            {"id": "base_case_terminates", "check": "到达基例后调用栈清空且结果正确",
             "observables": ["call_stack", "finished", "last_return"]},
            {"id": "call_depth_bounded", "check": "调用深度不超过约定上限",
             "observables": ["call_stack"]},
        ],
        "acceptance": [
            {"id": "recursion_basic", "check": "调用与返回逐步推进，基例终止与复位自洽",
             "observables": ["call_stack", "phase", "last_return", "last_return_from", "finished"]},
        ],
        "presentation": {"animation": "frame-stack", "highlight_return": True},
        "compatibility": {"state_schema": "recursion_sum.v1"},
    }


def example_teaching_specs() -> dict:
    """返回三份互相独立、可 JSON 序列化且通过共享契约校验的合成规格。"""
    specs = {
        "linear_deque": _linear_example(),
        "editable_tree": _tree_example(),
        "recursion_sum": _recursion_example(),
    }
    for spec in specs.values():
        contracts.validate_teaching_spec(spec)
    return specs

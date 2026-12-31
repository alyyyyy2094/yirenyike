"""R3 独立判据：先从题面冻结栈操作真值，再封装隔离证据判读。"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter

WIDTHS = (360, 390, 768, 960)
CAPACITY = 2
BASELINE = "8057b4e70110b3dbeec4c27d421b60b8df0fd4bd"
GROUPS = ("fifo_local", "fifo_shared", "stack_local", "stack_shared")
FIFO_IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}
STACK_IDS = {
    "A": "pushA",
    "B": "pushB",
    "C": "pushC",
    "P": "pop",
    "U": "back",
    "Z": "reset",
}
DISPLAY_PLACEHOLDER = "/*R3_DISPLAY*/"

STACK_PATHS = ("P", "ABCUP", "AAPP", "ABPUCP", "AZCP", "CAP", "BCUP", "APU", "AUCP")
STACK_RESTORE = {"ABCUP": 3, "ABPUCP": 3, "BCUP": 2}
ROLE_BOTTOM = "栈底"
ROLE_TOP = "栈顶"
REJECTION_HINTS = {"empty": "栈空", "full": "栈满"}

# 与首轮冻结表相同，独立列在这里，不按候选返回的行数推分母。
FIFO_SPECS = (
    ("initial", "", "initial", None),
    ("N", "N", "main", None),
    ("NN", "NN", "main", None),
    ("NNN", "NNN", "main", 2),
    ("NNNN", "NNNN", "main", 2),
    ("NNNNN", "NNNNN", "main", 2),
    ("NNNB", "NNNB", "main", 2),
    ("NF", "NF", "main", None),
    ("FB", "FB", "main", None),
    ("NNZ", "NNZ", "main", 2),
    ("F", "F", "prefix", None),
    ("restore_nn", "NN", "restore", 2),
    ("NNNBN", "NNNBN", "continuation", None),
    ("NNZN", "NNZN", "continuation", None),
)
FIFO_STATES = ("", "D", "DE", "E", "EF", "F")


def initial_state():
    return {"stack": [], "inputs": [], "index": 0, "last": ""}


def _snapshot(stack, inputs, last):
    return {
        "stack": list(stack),
        "inputs": list(inputs),
        "index": len(inputs),
        "last": last,
    }


def _replay(inputs):
    """只用成功动作历史复算栈与最后成功反馈，不读取任何页面或候选输出。"""
    stack = []
    last = ""
    for token in inputs:
        if token in ("A", "B", "C"):
            stack.append(token)
            last = "压入 " + token
        elif token == "P":
            if not stack:
                raise ValueError("历史中的弹出动作无法复算")
            letter = stack.pop()
            last = "弹出 " + letter
        else:
            raise ValueError("非成功动作不得进入历史：" + str(token))
    return _snapshot(stack, inputs, last)


def apply_token(state, token):
    """对尝试的操作返回 (next_state, rejection)；rejection 为 None/empty/full。"""
    stack = list(state["stack"])
    inputs = list(state["inputs"])
    if token in ("A", "B", "C"):
        if len(stack) >= CAPACITY:
            return _snapshot(stack, inputs, state["last"]), "full"
        stack.append(token)
        inputs.append(token)
        return _snapshot(stack, inputs, "压入 " + token), None
    if token == "P":
        if not stack:
            return _snapshot(stack, inputs, state["last"]), "empty"
        letter = stack.pop()
        inputs.append("P")
        return _snapshot(stack, inputs, "弹出 " + letter), None
    if token == "U":
        if inputs:
            return _replay(inputs[:-1]), None
        return initial_state(), None
    if token == "Z":
        return initial_state(), None
    raise ValueError("未知操作：" + str(token))


def simulate_path(path):
    state = initial_state()
    steps = []
    for position, token in enumerate(path, 1):
        state, rejection = apply_token(state, token)
        steps.append({
            "step": position,
            "op": token,
            "state": state,
            "rejected": rejection,
        })
    return steps


def stack_roles(stack):
    """按位置给出角色：最左为栈底、最右为栈顶；单元素同时标两种角色。"""
    roles = [[] for _ in stack]
    if not stack:
        return roles
    roles[0].append(ROLE_BOTTOM)
    roles[-1].append(ROLE_TOP)
    return roles


def stack_specs():
    specs = []
    for path in STACK_PATHS:
        steps = simulate_path(path)
        states = [step["state"] for step in steps]
        specs.append({
            "name": path,
            "path": path,
            "kind": "main",
            "restore_after": STACK_RESTORE.get(path),
            "ops": list(path),
            "states": states,
            "rejected": [step["rejected"] for step in steps],
            "initial": initial_state(),
            "final": states[-1] if states else initial_state(),
        })
    return specs


def stack_state_for(spec, step):
    if step == 0:
        return spec["initial"]
    return spec["states"][step - 1]


def stack_rejection_for(spec, step):
    if step <= 0:
        return None
    return spec["rejected"][step - 1]


def fifo_states():
    """独立演算固定 FIFO：入 D、入 E、出、入 F、出。"""
    queue = []
    states = [tuple()]
    for op, value in (("enq", "D"), ("enq", "E"), ("deq", None), ("enq", "F"), ("deq", None)):
        if op == "enq":
            queue.append(value)
        else:
            queue.pop(0)
        states.append(tuple(queue))
    return tuple(states)


STATE_TABLE = fifo_states()


def fifo_points(name, path, restore, width):
    index = 0
    yield f"{name}|{width}|0|initial", index
    for position, token in enumerate(path, 1):
        index = {"N": index + 1, "B": index - 1, "F": 5, "Z": 0}[token]
        yield f"{name}|{width}|{position}|click", index
        if restore == position:
            yield f"{name}|{width}|{position}|restore", index


def stack_points(spec, width):
    name = spec["name"]
    yield f"{name}|{width}|0|initial", 0
    for position in range(1, len(spec["ops"]) + 1):
        yield f"{name}|{width}|{position}|click", position
        if spec["restore_after"] == position:
            yield f"{name}|{width}|{position}|restore", position


def expected_stack_line(stack):
    return "栈：" + ("空" if not stack else "".join(stack))


def required_combinations():
    required = Counter()
    for group in GROUPS:
        specs = FIFO_SPECS if group.startswith("fifo") else STACK_PATHS
        for spec in specs:
            name = spec[0] if isinstance(spec, tuple) else spec
            for width in WIDTHS:
                required[(group, name, width)] += 1
    return required


def total_required_combinations():
    return sum(required_combinations().values())

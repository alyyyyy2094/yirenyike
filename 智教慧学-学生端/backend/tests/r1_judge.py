"""生成式 UI R1-J 独立判据：先冻结队列原题预期，再封装隔离浏览器观测。"""
from __future__ import annotations

from collections import deque

WIDTHS = (360, 390, 768, 960)
BROWSER_WIDTHS = (960, 360, 390, 768)
DEFAULT_IDS = {"N": "next", "B": "back", "F": "runAll", "Z": "reset"}

# 原题固定顺序：入队D、入队E、出队、入队F、出队。
OPERATIONS = (
    ("enqueue", "D"),
    ("enqueue", "E"),
    ("dequeue", None),
    ("enqueue", "F"),
    ("dequeue", None),
)

MAIN_PATHS = ("N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ")
PREFIX_PATHS = ("F",)
RESTORE_PATH = "NN"
CONTINUATION_PATHS = ("NNNBN", "NNZN")
ALL_SPECS = (
    ("initial", "", "initial", None),
    *((path, path, "main", 2 if len(path) >= 3 else None) for path in MAIN_PATHS),
    *((path, path, "prefix", None) for path in PREFIX_PATHS),
    ("restore_nn", RESTORE_PATH, "restore", 2),
    *((path, path, "continuation", None) for path in CONTINUATION_PATHS),
)
STATE_NAMES = ("initial", "D", "DE", "E", "EF", "F")


def fifo_states():
    """只用原题 FIFO 语义独立演算，不读取任何页面、快照或模型输出。"""
    queue = deque()
    states = [()]
    for op, value in OPERATIONS:
        if op == "enqueue":
            queue.append(value)
        else:
            queue.popleft()
        states.append(tuple(queue))
    return tuple(states)


STATE_TABLE = fifo_states()
# 出队解释依次说明移出 D、E；入队解释说明进入队尾的字母。
STEP_ACTIONS = {
    1: ("enqueue", "D"),
    2: ("enqueue", "E"),
    3: ("dequeue", "D"),
    4: ("enqueue", "F"),
    5: ("dequeue", "E"),
}


def state_at(index):
    return {
        "index": index,
        "queue": list(STATE_TABLE[index]),
        "done": index == 5,
    }


def simulate_path(path):
    """按实际历史复算路径；N/B/F/Z 只改变操作序号，队列由序号投影。"""
    index = 0
    states = []
    for token in path:
        if token == "N":
            index = min(5, index + 1)
        elif token == "B":
            index = max(0, index - 1)
        elif token == "F":
            index = 5
        elif token == "Z":
            index = 0
        else:
            raise ValueError(f"未知操作 -> {token}")
        states.append(state_at(index))
    return states


def spec_by_path(path):
    for name, spec_path, kind, restore_after in ALL_SPECS:
        if spec_path == path and kind not in ("restore",):
            return name, spec_path, kind, restore_after
    raise ValueError(path)

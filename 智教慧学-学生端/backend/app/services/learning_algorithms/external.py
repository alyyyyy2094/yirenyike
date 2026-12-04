"""外部排序：置换—选择与败者树。"""
from __future__ import annotations

import heapq
import math


def replacement_average(memory: int) -> int:
    if memory <= 0:
        raise ValueError("内存容量必须为正")
    return 2 * memory


def replacement_selection_trace(values: list[int], memory: int) -> tuple[list[list[int]], list[dict]]:
    """完整置换—选择模拟：输出各归并段及每一步的堆/待定区状态。"""
    if memory <= 0:
        raise ValueError("内存容量必须为正")
    source = list(values)
    if not source:
        return [], []
    heap: list[tuple[int, int]] = []
    pending: list[tuple[int, int]] = []
    serial = 0
    index = 0
    runs: list[list[int]] = []
    current: list[int] = []
    steps: list[dict] = []

    for _ in range(min(memory, len(source))):
        heapq.heappush(heap, (source[index], serial))
        serial += 1
        index += 1

    while heap or pending:
        if not heap:
            runs.append(current)
            steps.append({
                "phase": "run_end", "run": len(runs), "output": None,
                "current": list(current), "heap": [], "pending": [],
            })
            current = []
            heap, pending = pending, []
            heapq.heapify(heap)
            continue
        value, _ = heapq.heappop(heap)
        current.append(value)
        if index < len(source):
            new_value = source[index]
            index += 1
            target = heap if new_value >= value else pending
            heapq.heappush(target, (new_value, serial))
            serial += 1
        steps.append({
            "phase": "output", "run": len(runs) + 1, "output": value,
            "current": list(current),
            "heap": [item[0] for item in sorted(heap)],
            "pending": [item[0] for item in sorted(pending)],
        })
        if not heap:
            runs.append(current)
            steps.append({
                "phase": "run_end", "run": len(runs), "output": None,
                "current": list(current), "heap": [], "pending": [item[0] for item in sorted(pending)],
            })
            current = []
            if pending:
                heap, pending = pending, []
                heapq.heapify(heap)
    if current:
        runs.append(current)
    return runs, steps


def replacement_steps(memory: int, values: list[int] | None = None) -> list[dict]:
    """默认示例用于页面演示；也可传入任意随机输入。"""
    runs, trace = replacement_selection_trace(list(values or [4, 2, 7, 1, 5, 3]), memory)
    if trace:
        trace.append({
            "phase": "summary", "run": len(runs), "output": None,
            "current": [], "heap": [], "pending": [],
            "runs": runs, "average_run": replacement_average(memory),
        })
    return trace


def loser_comparisons(leaves: int) -> int:
    if leaves < 2 or leaves & (leaves - 1):
        raise ValueError("败者树叶子数应为不小于 2 的 2 的幂")
    return int(math.log2(leaves))


def loser_tree_trace(values: list[int], updates: list[tuple[int, int]] | None = None) -> dict:
    """完整败者树构建与逐叶更新；比较次数等于 log2(k)。"""
    leaves = list(values)
    size = len(leaves)
    if size < 2 or size & (size - 1):
        raise ValueError("败者树叶子数应为不小于 2 的 2 的幂")
    winner: list[int | None] = [None] * (2 * size)
    loser: list[int | None] = [None] * (2 * size)
    for index in range(size):
        winner[size + index] = index

    def rebuild(node: int) -> None:
        left, right = winner[2 * node], winner[2 * node + 1]
        if left is None:
            winner[node], loser[node] = right, None
        elif right is None:
            winner[node], loser[node] = left, None
        elif leaves[left] <= leaves[right]:
            winner[node], loser[node] = left, right
        else:
            winner[node], loser[node] = right, left

    for node in range(size - 1, 0, -1):
        rebuild(node)

    def snapshot(phase: str, **extra) -> dict:
        return {
            "phase": phase,
            "values": list(leaves),
            "losers": [None if item is None else {"index": item, "value": leaves[item]}
                       for item in loser[1:size]],
            "winner": None if winner[1] is None else {"index": winner[1], "value": leaves[winner[1]]},
            "comparisons": int(math.log2(size)),
            **extra,
        }

    steps = [snapshot("build")]
    applied = updates if updates is not None else [(index, leaves[index] + size - index) for index in range(size)]
    for leaf, new_value in applied:
        if not 0 <= leaf < size:
            raise ValueError("更新叶子下标越界")
        leaves[leaf] = new_value
        node = size + leaf
        while node > 1:
            node //= 2
            rebuild(node)
        steps.append(snapshot("update", updated_leaf=leaf, new_value=new_value))
    return {
        "values": list(values),
        "steps": steps,
        "winner": None if winner[1] is None else {"index": winner[1], "value": leaves[winner[1]]},
        "comparisons_per_update": int(math.log2(size)),
    }


def loser_steps(leaves: int) -> list[dict]:
    trace = loser_tree_trace([leaves - index for index in range(leaves)])
    return trace["steps"]

"""算法内核共享工具：堆调整、有序合并与素数。"""
from __future__ import annotations

import math


def sift_down(values: list[int], root: int, end: int) -> None:
    """大顶堆向下调整；``end`` 为当前堆的最后一个下标。"""
    while 2 * root + 1 <= end:
        child = 2 * root + 1
        if child + 1 <= end and values[child] < values[child + 1]:
            child += 1
        if values[root] >= values[child]:
            return
        values[root], values[child] = values[child], values[root]
        root = child


def merge_ordered(left: list[int], right: list[int]) -> list[int]:
    """合并两个非降序序列，保持相等元素的左侧优先。"""
    merged: list[int] = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged


def next_prime(value: int) -> int:
    """返回不小于 ``value`` 的最小素数。"""
    candidate = max(2, value)
    while True:
        if all(candidate % divisor for divisor in range(2, math.isqrt(candidate) + 1)):
            return candidate
        candidate += 1

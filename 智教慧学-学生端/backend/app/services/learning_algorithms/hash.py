"""散列：链地址、线性/二次探测、双重散列与再散列。"""
from __future__ import annotations

import math


def chain_buckets(size: int, keys: list[int]) -> list[list[int]]:
    """链地址法；新结点插入到对应链表头部。"""
    buckets: list[list[int]] = [[] for _ in range(size)]
    for key in keys:
        buckets[key % size].insert(0, key)
    return buckets


def chain_steps(size: int, keys: list[int]) -> list[dict]:
    buckets = chain_buckets(size, keys)
    return [{"key": key, "index": key % size, "bucket": list(buckets[key % size])} for key in keys]


def linear_probe_trace(size: int, keys: list[int], *, modulus: int | None = None) -> list[list[int]]:
    """逐次保存探测的下标，最后一个下标是该关键字实际写入的位置。"""
    divisor = size if modulus is None else modulus
    if size < 2 or not 1 <= divisor <= size or len(keys) > size or len(set(keys)) != len(keys):
        raise ValueError("线性探测需要互异关键字和足够表位")
    occupied = set()
    trace = []
    for key in keys:
        path = [key % divisor]
        while path[-1] in occupied:
            path.append((path[-1] + 1) % size)
        occupied.add(path[-1])
        trace.append(path)
    return trace


def quadratic_probe(size: int, keys: list[int]) -> list[list[int]]:
    """二次探测 H_i=(H(key)+i^2) mod size；返回每个关键字的探测路径。"""
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        path: list[int] = []
        for step in range(size):
            index = (key % size + step * step) % size
            path.append(index)
            if index not in occupied:
                break
        else:
            raise ValueError("二次探测没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def quadratic_steps(size: int, keys: list[int]) -> list[dict]:
    return [{"key": key, "path": path} for key, path in zip(keys, quadratic_probe(size, keys))]


def double_hash_probe(size: int, keys: list[int]) -> list[list[int]]:
    """双重散列 H_i=(H1+i*H2) mod size，H2=1+key mod (size-1)。"""
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        first = key % size
        step = 1 + key % (size - 1)
        path: list[int] = []
        for index in range(size):
            slot = (first + index * step) % size
            path.append(slot)
            if slot not in occupied:
                break
        else:
            raise ValueError("双重散列没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return trace


def double_steps(size: int, keys: list[int]) -> list[dict]:
    return [{"key": key, "path": path} for key, path in zip(keys, double_hash_probe(size, keys))]


def rehash_probe(size: int, keys: list[int]) -> tuple[int, list[list[int]]]:
    candidate = 2 * size + 1
    while True:
        if all(candidate % divisor for divisor in range(2, math.isqrt(candidate) + 1)):
            break
        candidate += 1
    occupied: set[int] = set()
    trace: list[list[int]] = []
    for key in keys:
        path: list[int] = []
        for step in range(candidate):
            index = (key % candidate + step) % candidate
            path.append(index)
            if index not in occupied:
                break
        else:
            raise ValueError("再散列没有得到空位")
        occupied.add(path[-1])
        trace.append(path)
    return candidate, trace


def rehash_steps(size: int, keys: list[int]) -> list[dict]:
    new_size, trace = rehash_probe(size, keys)
    return [{"key": key, "new_size": new_size, "path": path} for key, path in zip(keys, trace)]

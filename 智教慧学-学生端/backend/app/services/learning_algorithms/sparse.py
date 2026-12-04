"""稀疏矩阵、多路归并与广义表。"""
from __future__ import annotations

import random
from dataclasses import dataclass, field


def sparse_triple_table(entries: list[tuple[int, int, int]], transpose: bool = False) -> list[tuple[int, int, int]]:
    rows = [(col, row, value) for row, col, value in entries] if transpose else list(entries)
    return sorted(rows)


def cross_link(row: int, col: int) -> str:
    return f"第 {row} 行链表和第 {col} 列链表"


def sparse_steps(entries: list[tuple[int, int, int]]) -> list[dict]:
    return [{"row": row, "col": col, "value": value} for row, col, value in sparse_triple_table(entries)]


def cross_steps(row: int, col: int) -> list[dict]:
    return [{"row": row, "col": col, "links": cross_link(row, col)}]


def sparse_matrix_entries(rng: random.Random, rows: int, cols: int, count: int) -> list[tuple[int, int, int]]:
    positions = rng.sample([(row, col) for row in range(rows) for col in range(cols)], count)
    return sorted((row, col, rng.randint(1, 9)) for row, col in positions)


def multiway_order(lists: list[list[int]]) -> list[int]:
    return sorted(value for values in lists for value in values)


def multiway_steps(lists: list[list[int]]) -> list[dict]:
    return [{"lists": [list(values) for values in lists], "merged": multiway_order(lists)}]


class GeneralizedListError(ValueError):
    """输入不是合法的广义表括号表示。"""


@dataclass(frozen=True)
class GeneralizedItem:
    kind: str
    text: str
    depth: int
    items: tuple["GeneralizedItem", ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class GeneralizedList:
    text: str
    items: tuple[GeneralizedItem, ...]
    depth: int


def parse_generalized_list(text: str) -> GeneralizedList:
    """解析 ``(a,(b,c),d)`` 形式的广义表，返回顶层项和深度。"""
    compact = "".join(str(text).split())
    if not compact or compact[0] != "(":
        raise GeneralizedListError("广义表必须以左括号开始。")

    index = 0

    def parse_list() -> tuple[GeneralizedItem, ...]:
        nonlocal index
        if index >= len(compact) or compact[index] != "(":
            raise GeneralizedListError("缺少左括号。")
        index += 1
        items: list[GeneralizedItem] = []
        if index < len(compact) and compact[index] == ")":
            index += 1
            return tuple(items)
        while True:
            if index >= len(compact):
                raise GeneralizedListError("括号没有闭合。")
            if compact[index] == "(":
                start = index
                children = parse_list()
                items.append(GeneralizedItem(
                    kind="list",
                    text=compact[start:index],
                    depth=1 + max((child.depth for child in children), default=0),
                    items=children,
                ))
            else:
                start = index
                while index < len(compact) and compact[index] not in ",()":
                    index += 1
                atom = compact[start:index]
                if not atom:
                    raise GeneralizedListError("原子不能为空。")
                items.append(GeneralizedItem(kind="atom", text=atom, depth=0))
            if index >= len(compact):
                raise GeneralizedListError("括号没有闭合。")
            if compact[index] == ",":
                index += 1
                continue
            if compact[index] == ")":
                index += 1
                break
            raise GeneralizedListError(f"无法识别字符 {compact[index]!r}。")
        return tuple(items)

    items = parse_list()
    if index != len(compact):
        raise GeneralizedListError("右括号后还有多余字符。")
    depth = 1 + max((item.depth for item in items), default=0)
    return GeneralizedList(text=compact, items=items, depth=depth)


def generalized_list_trace(text: str) -> dict:
    """返回逐项演算帧；最后一帧带顶层长度和最大深度。"""
    parsed = parse_generalized_list(text)
    steps: list[dict] = []
    running_depth = 0
    for index, item in enumerate(parsed.items, 1):
        running_depth = max(running_depth, item.depth)
        steps.append({
            "index": index,
            "item": item.text,
            "kind": "原子" if item.kind == "atom" else "子表",
            "depth": item.depth,
            "length": len(parsed.items),
            "max_depth": running_depth,
            "list_depth": parsed.depth,
            "text": f"第 {index} 项是{'原子' if item.kind == 'atom' else '子表'} {item.text}。",
        })
    return {
        "algorithm": "generalized_list",
        "description": f"广义表为 {parsed.text}，原子深度记为 0。",
        "steps": steps,
        "length": len(parsed.items),
        "depth": parsed.depth,
    }

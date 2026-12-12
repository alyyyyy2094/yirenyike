"""B 树 / B+ 树插入与分裂的确定性轨迹。

只服务课堂演示和可判分练法：结点分裂、提升关键字和叶层顺序都来自同一份
内存树，不接数据库、不调用模型，也不替代课程正式判分。
"""
from __future__ import annotations

from bisect import bisect_right, insort
from dataclasses import dataclass, field


@dataclass
class Node:
    keys: list[int] = field(default_factory=list)
    children: list["Node"] = field(default_factory=list)
    leaf: bool = True


def _split(node: Node, max_keys: int, bplus: bool) -> tuple[int, Node, Node]:
    middle = len(node.keys) // 2
    if node.leaf and bplus:
        left = Node(node.keys[:middle], [], True)
        right = Node(node.keys[middle:], [], True)
        return right.keys[0], left, right
    promoted = node.keys[middle]
    left = Node(node.keys[:middle], node.children[:middle + 1], node.leaf)
    right = Node(node.keys[middle + 1:], node.children[middle + 1:], node.leaf)
    return promoted, left, right


def _insert(node: Node, key: int, max_keys: int, bplus: bool, splits: list[int]):
    if node.leaf:
        insort(node.keys, key)
    else:
        index = bisect_right(node.keys, key)
        split = _insert(node.children[index], key, max_keys, bplus, splits)
        if split is not None:
            promoted, left, right = split
            node.keys.insert(index, promoted)
            node.children[index:index + 1] = [left, right]
    if len(node.keys) <= max_keys:
        return None
    promoted, left, right = _split(node, max_keys, bplus)
    splits.append(promoted)
    return promoted, left, right


def _leaves(node: Node) -> list[int]:
    if node.leaf:
        return list(node.keys)
    result: list[int] = []
    for child in node.children:
        result.extend(_leaves(child))
    return result


def _height(node: Node) -> int:
    return 1 if node.leaf else 1 + _height(node.children[0])


def _diagram(node: Node, counter: list[int]) -> tuple[str, list[dict], list[dict]]:
    node_id = f"n{counter[0]}"
    counter[0] += 1
    label = " | ".join(str(key) for key in node.keys) or ("∅" if node.leaf else "")
    nodes = [{"id": node_id, "label": label}]
    edges = []
    for child in node.children:
        child_id, child_nodes, child_edges = _diagram(child, counter)
        nodes.extend(child_nodes)
        edges.append({"from": node_id, "to": child_id})
        edges.extend(child_edges)
    return node_id, nodes, edges


def tree_insert_trace(order: int, keys: list[int], *, bplus: bool = False) -> list[dict]:
    if order < 3:
        raise ValueError("B 树阶数至少为 3。")
    max_keys = order - 1
    root = Node()
    steps = []
    for key in keys:
        splits: list[int] = []
        split = _insert(root, key, max_keys, bplus, splits)
        if split is not None:
            promoted, left, right = split
            root = Node([promoted], [left, right], False)
        root_keys = list(root.keys)
        leaves = _leaves(root)
        root_id, nodes, edges = _diagram(root, [0])
        text = (f"插入 {key}：触发分裂，提升 {'、'.join(map(str, splits))}；"
                f"根 {root_keys or ['空']}，叶子层 {'、'.join(map(str, leaves))}。"
                if splits else
                f"插入 {key}：无分裂；根 {root_keys or ['空']}，叶子层 {'、'.join(map(str, leaves))}。")
        steps.append({
            "inserted": key, "split": bool(splits), "splits": splits,
            "root_keys": root_keys, "leaf_keys": leaves, "height": _height(root),
            "diagram": {"kind": "multiway", "root": root_id, "nodes": nodes, "edges": edges},
            "text": text,
        })
    return steps


def btree_insert_trace(order: int, keys: list[int]) -> list[dict]:
    return tree_insert_trace(order, keys, bplus=False)


def bplus_insert_trace(order: int, keys: list[int]) -> list[dict]:
    return tree_insert_trace(order, keys, bplus=True)

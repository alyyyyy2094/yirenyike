"""并查集父指针演算：find 路径压缩、union 合并根。"""
from __future__ import annotations


class UnionFindError(ValueError):
    """输入不是合法的并查集父指针数组或操作序列。"""


def _validate_parents(raw) -> list[int]:
    if not isinstance(raw, list) or not 2 <= len(raw) <= 8:
        raise UnionFindError("父指针数组长度应为 2～8。")
    parents = [int(value) for value in raw]
    for index, parent in enumerate(parents):
        if not 0 <= parent < len(parents):
            raise UnionFindError(f"parent[{index}] 越界。")
    for start in range(len(parents)):
        seen: set[int] = set()
        node = start
        while parents[node] != node:
            if node in seen:
                raise UnionFindError("父指针存在环。")
            seen.add(node)
            node = parents[node]
    return parents


def _find(parents: list[int], node: int) -> tuple[int, list[int]]:
    path = [node]
    while parents[node] != node:
        node = parents[node]
        path.append(node)
        if len(path) > len(parents):
            raise UnionFindError("父指针存在环。")
    root = node
    for item in path:
        parents[item] = root
    return root, path


def union_find_trace(payload: dict) -> dict:
    """按操作序列返回父指针快照；union 把较大根挂到较小根。"""
    parents = _validate_parents(payload.get("parents"))
    initial = list(parents)
    operations = payload.get("operations")
    if not isinstance(operations, list) or not operations:
        raise UnionFindError("需要至少一个 find 或 union 操作。")
    steps: list[dict] = []
    for raw in operations:
        if not isinstance(raw, list) or not raw:
            raise UnionFindError("操作格式应为 [\"find\", x] 或 [\"union\", a, b]。")
        name = str(raw[0]).lower()
        if name == "find":
            if len(raw) != 2:
                raise UnionFindError("find 需要一个结点。")
            node = int(raw[1])
            if not 0 <= node < len(parents):
                raise UnionFindError("find 结点越界。")
            root, path = _find(parents, node)
            steps.append({
                "operation": f"find({node})",
                "node": node,
                "path": path,
                "root": root,
                "parents": list(parents),
                "text": (f"find({node})：路径 {'→'.join(map(str, path))}，根是 {root}；"
                         f"路径压缩后 parent 为 {parents}。"),
            })
            continue
        if name == "union":
            if len(raw) != 3:
                raise UnionFindError("union 需要两个结点。")
            left, right = int(raw[1]), int(raw[2])
            if not 0 <= left < len(parents) or not 0 <= right < len(parents):
                raise UnionFindError("union 结点越界。")
            left_root, _ = _find(parents, left)
            right_root, _ = _find(parents, right)
            if left_root == right_root:
                action = f"union({left},{right})：两结点已在集合 {left_root}，不改父指针。"
            else:
                small, large = sorted((left_root, right_root))
                parents[large] = small
                action = (f"union({left},{right})：根 {left_root} 和 {right_root} "
                          f"合并，把较大根 {large} 挂到较小根 {small}。")
            steps.append({
                "operation": f"union({left},{right})",
                "left": left,
                "right": right,
                "left_root": left_root,
                "right_root": right_root,
                "parents": list(parents),
                "text": action,
            })
            continue
        raise UnionFindError(f"不支持的操作 {raw[0]!r}。")
    return {
        "algorithm": "union_find",
        "description": (f"并查集初始父指针数组 {initial}；根结点父指针指向自己，"
                        "find 做路径压缩，union 把较大根挂到较小根。"),
        "steps": steps,
    }

"""树与二叉树：遍历、线索化、AVL、B 树/B+ 树结构口径和树形图示。"""
from __future__ import annotations

import random


def random_tree(rng: random.Random, size: int) -> dict[int, list[int]]:
    children = {index: [] for index in range(1, size + 1)}
    for node in range(2, size + 1):
        children[rng.randint(1, node - 1)].append(node)
    return children


def tree_height(children: dict[int, list[int]], node: int = 1) -> int:
    if not children[node]:
        return 1
    return 1 + max(tree_height(children, child) for child in children[node])


def tree_edges(children: dict[int, list[int]]) -> str:
    parts = []
    for parent, kids in children.items():
        for child in kids:
            parts.append(f"{parent}-{child}")
    return "{" + ", ".join(parts) + "}"


class BinNode:
    __slots__ = ("value", "left", "right")

    def __init__(self, value):
        self.value = value
        self.left = None
        self.right = None


def build_bin(values: list[int], rng: random.Random) -> BinNode | None:
    if not values:
        return None
    index = rng.randrange(len(values))
    node = BinNode(values[index])
    node.left = build_bin(values[:index], rng)
    node.right = build_bin(values[index + 1:], rng)
    return node


def preorder(node) -> list[int]:
    if node is None:
        return []
    return [node.value] + preorder(node.left) + preorder(node.right)


def inorder(node) -> list[int]:
    if node is None:
        return []
    return inorder(node.left) + [node.value] + inorder(node.right)


def postorder(node) -> list[int]:
    if node is None:
        return []
    return postorder(node.left) + postorder(node.right) + [node.value]


def levelorder(node) -> list[int]:
    if node is None:
        return []
    result, queue = [], [node]
    while queue:
        current = queue.pop(0)
        result.append(current.value)
        if current.left is not None:
            queue.append(current.left)
        if current.right is not None:
            queue.append(current.right)
    return result


def tree_text(node) -> str:
    if node is None:
        return "空"
    if node.left is None and node.right is None:
        return str(node.value)
    return f"{node.value}({tree_text(node.left)},{tree_text(node.right)})"


def _parts(node):
    """兼容元组结点 ``(值, 左, 右)`` 与 ``BinNode``。"""
    if isinstance(node, tuple):
        return node[0], node[1], node[2]
    return node.value, node.left, node.right


def iterative_trace(tree, mode: str) -> tuple[list[int], list[list[int]]]:
    """返回访问序列，以及每次访问后栈中从栈底到栈顶的结点值。"""
    def value(node):
        return None if node is None else _parts(node)[0]

    def left(node):
        return None if node is None else _parts(node)[1]

    def right(node):
        return None if node is None else _parts(node)[2]

    visited: list[int] = []
    snapshots: list[list[int]] = []
    if mode == "preorder":
        stack = [tree] if tree is not None else []
        while stack:
            node = stack.pop()
            visited.append(value(node))
            snapshots.append([value(item) for item in stack])
            if right(node) is not None:
                stack.append(right(node))
            if left(node) is not None:
                stack.append(left(node))
        return visited, snapshots
    if mode == "postorder":
        stack = []
        current = tree
        last = None
        while current is not None or stack:
            while current is not None:
                stack.append(current)
                current = left(current)
            current = stack[-1]
            if right(current) is not None and right(current) is not last:
                current = right(current)
                continue
            stack.pop()
            visited.append(value(current))
            snapshots.append([value(item) for item in stack])
            last = current
            current = None
        return visited, snapshots
    stack = []
    current = tree
    while current is not None or stack:
        while current is not None:
            stack.append(current)
            current = left(current)
        current = stack.pop()
        visited.append(value(current))
        snapshots.append([value(item) for item in stack])
        current = right(current)
    return visited, snapshots


def iterative_traversal_trace(node, mode: str) -> tuple[list[int], list[list[int]]]:
    """保持 rules.ch5 的旧函数名，语义与 ``iterative_trace`` 相同。"""
    return iterative_trace(node, mode)


def threaded_inorder(tree) -> list[int]:
    return iterative_trace(tree, "inorder")[0]


def threaded_steps(tree) -> list[dict]:
    sequence = threaded_inorder(tree)
    return [{"node": node, "successor": sequence[index + 1] if index + 1 < len(sequence) else None}
            for index, node in enumerate(sequence)]


def tree_diagram_from_children(root: str, children: dict[str, tuple[str | None, str | None]]) -> dict:
    """把根/左右孩子关系转成 LearningTree 可渲染的节点-边图。"""
    nodes: list[dict] = []
    edges: list[dict] = []

    def walk(label: str, node_id: str, seen: set[str]) -> None:
        if label in seen:
            raise ValueError("二叉树存在环，不能生成图示。")
        seen.add(label)
        nodes.append({"id": node_id, "label": label})
        pair = children.get(label, (None, None))
        for bit, child in (("0", pair[0]), ("1", pair[1])):
            if child is None:
                continue
            child_id = f"{node_id}{bit}"
            edges.append({"from": node_id, "to": child_id, "label": bit})
            walk(child, child_id, seen)
        seen.remove(label)

    walk(root, "root", set())
    return {"kind": "binary_tree", "root": "root", "nodes": nodes, "edges": edges}


def tree_traversal_sequences(root: str, children: dict[str, tuple[str | None, str | None]]) -> dict:
    """返回先序/中序/后序序列和先序-中序首个差异；严格拒绝环和重复孩子。"""
    nodes = dict(children)
    labels = {root, *(node for pair in nodes.values() for node in pair if node is not None)}
    for label in labels:
        nodes.setdefault(label, (None, None))
    seen: set[str] = set()
    preorder_values: list[str] = []
    inorder_values: list[str] = []
    postorder_values: list[str] = []

    def collect(node: str | None, visiting_set: set[str]) -> None:
        if node is None:
            return
        if node in visiting_set:
            raise ValueError("二叉树存在环，不能进行遍历。")
        visiting_set.add(node)
        seen.add(node)
        left, right = nodes[node]
        preorder_values.append(node)
        collect(left, visiting_set)
        inorder_values.append(node)
        collect(right, visiting_set)
        postorder_values.append(node)
        visiting_set.remove(node)

    collect(root, set())
    if seen != labels:
        raise ValueError("存在从根节点不可达的节点。")
    first = next(
        (index for index, (a, b) in enumerate(zip(preorder_values, inorder_values)) if a != b),
        None,
    )
    return {
        "preorder": preorder_values,
        "inorder": inorder_values,
        "postorder": postorder_values,
        "first_difference": (
            {"index": first, "preorder": preorder_values[first], "inorder": inorder_values[first]}
            if first is not None else None
        ),
    }


# ---------- AVL 完整插入、旋转与树形快照 ----------

def _avl_node(value: int) -> dict:
    return {"value": value, "left": None, "right": None, "height": 1}


def _avl_height(node) -> int:
    return node["height"] if node else 0


def _avl_update(node) -> None:
    node["height"] = 1 + max(_avl_height(node["left"]), _avl_height(node["right"]))


def _avl_balance(node) -> int:
    return _avl_height(node["left"]) - _avl_height(node["right"]) if node else 0


def _avl_rotate_right(node):
    pivot = node["left"]
    node["left"] = pivot["right"]
    pivot["right"] = node
    _avl_update(node)
    _avl_update(pivot)
    return pivot


def _avl_rotate_left(node):
    pivot = node["right"]
    node["right"] = pivot["left"]
    pivot["left"] = node
    _avl_update(node)
    _avl_update(pivot)
    return pivot


def _avl_insert(node, value: int, rotations: list[str]):
    if node is None:
        return _avl_node(value)
    if value < node["value"]:
        node["left"] = _avl_insert(node["left"], value, rotations)
    elif value > node["value"]:
        node["right"] = _avl_insert(node["right"], value, rotations)
    else:
        return node
    _avl_update(node)
    balance = _avl_balance(node)
    if balance > 1 and value < node["left"]["value"]:
        rotations.append("LL")
        return _avl_rotate_right(node)
    if balance < -1 and value > node["right"]["value"]:
        rotations.append("RR")
        return _avl_rotate_left(node)
    if balance > 1 and value > node["left"]["value"]:
        rotations.append("LR")
        node["left"] = _avl_rotate_left(node["left"])
        return _avl_rotate_right(node)
    if balance < -1 and value < node["right"]["value"]:
        rotations.append("RL")
        node["right"] = _avl_rotate_right(node["right"])
        return _avl_rotate_left(node)
    return node


def avl_diagram(root) -> dict:
    nodes: list[dict] = []
    edges: list[dict] = []

    def walk(node, node_id: str) -> None:
        if node is None:
            return
        nodes.append({"id": node_id, "label": str(node["value"])})
        for bit, child in (("0", node["left"]), ("1", node["right"])):
            if child is not None:
                child_id = f"{node_id}{bit}"
                edges.append({"from": node_id, "to": child_id, "label": bit})
                walk(child, child_id)

    walk(root, "root")
    return {"kind": "rotation" if edges else "binary_tree", "root": "root", "nodes": nodes, "edges": edges}


def avl_values(root) -> list[int]:
    if root is None:
        return []
    return [*avl_values(root["left"]), root["value"], *avl_values(root["right"])]


def avl_steps(order: list[int]) -> list[dict]:
    root = None
    steps: list[dict] = []
    for value in order:
        rotations: list[str] = []
        root = _avl_insert(root, value, rotations)
        steps.append({
            "inserted": value,
            "rotations": rotations,
            "values": avl_values(root),
            "diagram": avl_diagram(root),
        })
    return steps


def avl_build(order: list[int]) -> dict | None:
    root = None
    for value in order:
        root = _avl_insert(root, value, [])
    return root


def avl_rotation(order: list[int]) -> str:
    if len(order) != 3:
        raise ValueError("AVL 旋转需要三个插入关键字")
    low, middle, high = sorted(order)
    mapping = {
        (high, middle, low): "LL",
        (low, middle, high): "RR",
        (high, low, middle): "LR",
        (low, high, middle): "RL",
    }
    return mapping.get(tuple(order), "unknown")


# ---------- B 树 / B+ 树结构口径 ----------

def btree_bound(order: int, ask: str) -> int:
    if order < 3:
        raise ValueError("B 树阶数至少为 3")
    return {
        "max_keys": order - 1,
        "min_keys": (order + 1) // 2 - 1,
        "max_children": order,
        "min_children": (order + 1) // 2,
    }[ask]


BPLUS_FACTS = {
    "B+ 树的所有关键字都出现在叶子结点": True,
    "B+ 树的非叶结点只作索引，不保存记录的完整数据": True,
    "B+ 树的叶子结点按关键字大小链接，支持顺序遍历": True,
    "B+ 树的叶子结点都在同一层": True,
    "B+ 树的非叶结点也直接存储完整记录": False,
    "B+ 树的叶子结点之间没有链接": False,
    "B+ 树不支持范围查询": False,
    "B+ 树的高度一定比同阶 B 树高": False,
}


def bplus_fact(text: str) -> bool:
    return BPLUS_FACTS[text]


def bplus_order_steps() -> list[dict]:
    """B+ 树结构事实表；完整插入/删除仍不在本轮范围。"""
    return [{"claim": text, "holds": value} for text, value in BPLUS_FACTS.items()]


def btree_order_steps(order: int) -> list[dict]:
    return [
        {"item": "关键字上限", "value": btree_bound(order, "max_keys")},
        {"item": "关键字下限", "value": btree_bound(order, "min_keys")},
        {"item": "孩子上限", "value": btree_bound(order, "max_children")},
        {"item": "孩子下限", "value": btree_bound(order, "min_children")},
    ]


def array_tree_diagram(values: list[int]) -> dict:
    nodes = [{"id": str(index + 1), "label": str(value)} for index, value in enumerate(values)]
    edges = []
    for index in range(len(values)):
        for bit, child in (("0", 2 * index + 1), ("1", 2 * index + 2)):
            if child < len(values):
                edges.append({"from": str(index + 1), "to": str(child + 1), "label": bit})
    return {"kind": "binary_tree", "root": "1" if values else None, "nodes": nodes, "edges": edges}


def space_complexity(mode: str, n: int = 0, height: int = 0) -> str:
    if mode == "tree_recursive":
        return "O(h)"
    if mode in ("graph_bfs", "graph_dfs"):
        return "O(n)"
    raise ValueError("未知的遍历空间模式")


def traversal_space_steps() -> list[dict]:
    return [
        {"mode": "递归遍历", "space": "O(h)", "note": "递归栈最大深度等于树高"},
        {"mode": "BFS 遍历", "space": "O(n)", "note": "队列最坏保存一层顶点"},
        {"mode": "DFS 非递归", "space": "O(n)", "note": "栈最坏保存一条路径"},
    ]


def binary_number_relations(n: int, k: int) -> dict:
    """完全二叉树按层编号（根为 1）的双亲/孩子关系。"""
    parent = k // 2 if k > 1 else None
    left = 2 * k if 2 * k <= n else None
    right = 2 * k + 1 if 2 * k + 1 <= n else None
    return {"parent": parent, "left": left, "right": right}


def _bst_diagram(tree: dict | None) -> dict:
    if tree is None:
        return {"kind": "binary_tree", "root": None, "nodes": [], "edges": []}
    nodes: list[dict] = []
    edges: list[dict] = []

    def walk(node: dict, node_id: str) -> None:
        nodes.append({"id": node_id, "label": str(node["key"])})
        for bit, side in (("0", "left"), ("1", "right")):
            child = node[side]
            if child is not None:
                child_id = f"{node_id}{bit}"
                edges.append({"from": node_id, "to": child_id, "label": bit})
                walk(child, child_id)

    walk(tree, "root")
    return {"kind": "binary_tree", "root": "root", "nodes": nodes, "edges": edges}


def bst_trace(values: list[int], target: int | None = None) -> dict:
    """二叉排序树：按插入序列建树（左小右大），可选 target 演示查找路径。"""
    tree: dict | None = None
    steps: list[dict] = []
    for key in values:
        if tree is None:
            tree = {"key": key, "left": None, "right": None}
            steps.append({
                "key": key, "path": [], "inserted": True, "diagram": _bst_diagram(tree),
                "text": f"插入 {key}：树为空，成为根结点。",
            })
            continue
        node = tree
        path: list[int] = []
        while True:
            path.append(node["key"])
            if key == node["key"]:
                steps.append({
                    "key": key, "path": list(path), "inserted": False, "diagram": _bst_diagram(tree),
                    "text": f"插入 {key}：沿 {' → '.join(map(str, path))} 比较，键已存在，保持不变。",
                })
                break
            side = "left" if key < node["key"] else "right"
            if node[side] is None:
                node[side] = {"key": key, "left": None, "right": None}
                direction = "左" if side == "left" else "右"
                steps.append({
                    "key": key, "path": list(path), "inserted": True, "diagram": _bst_diagram(tree),
                    "text": f"插入 {key}：沿 {' → '.join(map(str, path))} 比较，"
                            f"作为 {node['key']} 的{direction}孩子。",
                })
                break
            node = node[side]
    if target is not None and tree is not None:
        node = tree
        path = []
        found = False
        while node is not None:
            path.append(node["key"])
            if target == node["key"]:
                found = True
                steps.append({
                    "key": target, "path": list(path), "found": True, "diagram": _bst_diagram(tree),
                    "text": f"查找 {target}：沿 {' → '.join(map(str, path))} 比较，命中 {node['key']}。",
                })
                break
            symbol = "<" if target < node["key"] else ">"
            direction = "左" if target < node["key"] else "右"
            steps.append({
                "key": target, "path": list(path), "found": False, "diagram": _bst_diagram(tree),
                "text": f"查找 {target}：与 {node['key']} 比较，{target} {symbol} {node['key']}，走{direction}子树。",
            })
            node = node["left"] if target < node["key"] else node["right"]
        if not found:
            steps.append({
                "key": target, "path": list(path), "found": False, "diagram": _bst_diagram(tree),
                "text": f"查找 {target}：到达空子树，未找到。",
            })
    description = f"按 {values} 依次插入二叉排序树（左子树键更小、右子树键更大）"
    if target is not None:
        description += f"，并查找 {target}"
    return {
        "description": description + "。",
        "steps": steps,
        "diagram": _bst_diagram(tree),
    }


def binary_number_steps(n: int = 7) -> list[dict]:
    """按层编号逐点列出双亲与左右孩子；编号 k 的双亲 ⌊k/2⌋、孩子 2k/2k+1。"""
    if not 1 <= n <= 15:
        raise ValueError("完全二叉树结点数需在 1～15 之间。")
    steps = []
    for k in range(1, n + 1):
        relation = binary_number_relations(n, k)
        parent = relation["parent"] if relation["parent"] is not None else "无"
        left = relation["left"] if relation["left"] is not None else "无"
        right = relation["right"] if relation["right"] is not None else "无"
        steps.append({
            "node": k, "parent": parent, "left": left, "right": right,
            "text": f"编号 {k}：双亲 {parent}，左孩子 {left}，右孩子 {right}。",
        })
    return steps

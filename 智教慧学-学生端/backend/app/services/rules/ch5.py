"""第5章 树与二叉树：5.1～5.7 小节与遍历/哈夫曼方法规则。"""
from __future__ import annotations

import math
import random
from app.services.learning_diagrams import binary_tree_diagram
from app.services.learning_example_algorithms import huffman_trace
from app.services.learning_verification_rules import VerificationInstance, _sig
from app.services.rules.common import _concept, _distinct, _index, _make, _seq


def _random_tree(rng: random.Random, size: int) -> dict[int, list[int]]:
    children = {index: [] for index in range(1, size + 1)}
    for node in range(2, size + 1):
        children[rng.randint(1, node - 1)].append(node)
    return children


def _tree_height(children: dict[int, list[int]], node: int = 1) -> int:
    if not children[node]:
        return 1
    return 1 + max(_tree_height(children, child) for child in children[node])


def _section_5_1(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.1:{seed}")
    size = rng.randint(6, 9)
    children = _random_tree(rng, size)
    leaves = [node for node in children if not children[node]]
    degrees = {node: len(children[node]) for node in children}
    height = _tree_height(children)
    ask = rng.choice(["leaves", "degree", "height"])
    if ask == "leaves":
        correct = len(leaves)
        question = f"一棵树的结点 1～{size}，父子关系为 {_tree_edges(children)}。叶结点个数是（ ）。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size], 3)
        why = f"没有孩子的结点是 {', '.join(map(str, leaves))}，共 {correct} 个。"
    elif ask == "degree":
        correct = max(degrees.values())
        question = f"一棵树的结点 1～{size}，父子关系为 {_tree_edges(children)}。树的度是（ ）。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size - 1], 3)
        why = f"各结点度的最大值为 {correct}。"
    else:
        correct = height
        question = f"一棵树的结点 1～{size}，父子关系为 {_tree_edges(children)}。树的高度是（ ）。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size], 3)
        why = f"从根到最深叶结点的层数为 {correct}。"
    return _make(
        "section.5.1.v1", "section.5.1", question, correct, distractors,
        why, "叶结点无孩子；树的度是最大结点度；高度是最大层数。",
        {"children": children, "leaves": leaves, "height": height, "ask": ask},
        difficulty, seed,
    )


def _tree_edges(children: dict[int, list[int]]) -> str:
    parts = []
    for parent, kids in children.items():
        for child in kids:
            parts.append(f"{parent}-{child}")
    return "{" + ", ".join(parts) + "}"


def _section_5_2(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.2:{seed}")
    kind = _index(seed, 6)
    if kind == 0:
        n2 = rng.randint(5, 20)
        correct = n2 + 1
        question = f"一棵二叉树中有 {n2} 个度为 2 的结点，叶子结点个数是（ ）。"
        why = "二叉树性质：n0 = n2 + 1。"
        distractors = _distinct(correct, [n2, n2 + 2, 2 * n2], 3)
        instance = {"kind": "n0", "n2": n2}
    elif kind == 1:
        n = rng.randint(20, 200)
        correct = math.ceil(math.log2(n + 1))
        question = f"一棵有 {n} 个结点的完全二叉树，高度是（ ）。"
        why = "完全二叉树高度为 ⌈log2(n+1)⌉。"
        distractors = _distinct(correct, [correct - 1, correct + 1, math.floor(math.log2(n))], 3)
        instance = {"kind": "height", "n": n}
    elif kind == 2:
        level = rng.randint(3, 6)
        correct = 2 ** (level - 1)
        question = f"二叉树第 {level} 层最多有多少个结点？"
        why = "第 i 层最多 2^(i-1) 个结点。"
        distractors = _distinct(correct, [2 ** level, 2 ** (level - 2), 2 ** level - 1], 3)
        instance = {"kind": "level", "level": level}
    elif kind == 3:
        height = rng.randint(4, 7)
        correct = 2 ** height - 1
        question = f"高度为 {height} 的满二叉树共有多少个结点？"
        why = "高度 h 的满二叉树结点数为 2^h - 1。"
        distractors = _distinct(correct, [2 ** height, 2 ** (height - 1), 2 * height - 1], 3)
        instance = {"kind": "full", "height": height}
    elif kind == 4:
        n = rng.randint(20, 100)
        index = rng.randint(2, n)
        correct = index // 2
        question = f"完全二叉树按层编号（根为 1），编号 {index} 的结点的双亲编号是（ ）。"
        why = "完全二叉树中结点 i 的双亲为 ⌊i/2⌋。"
        distractors = _distinct(correct, [index - 1, index + 1, index // 2 + 1], 3)
        instance = {"kind": "parent", "index": index}
    else:
        index = rng.randint(1, 40)
        side = rng.choice(["left", "right"])
        correct = 2 * index if side == "left" else 2 * index + 1
        label = "左孩子" if side == "left" else "右孩子"
        question = f"完全二叉树按层编号（根为 1），编号 {index} 的结点的{label}编号是（ ）。"
        why = "结点 i 的左孩子为 2i，右孩子为 2i+1。"
        distractors = _distinct(correct, [2 * index, 2 * index + 1, index + 1], 3)
        instance = {"kind": "child", "index": index, "side": side}
    return _make(
        "section.5.2.v1", "section.5.2", question, correct, distractors,
        why, "熟记 n0=n2+1、第 i 层最多 2^(i-1)、高度 ⌈log2(n+1)⌉、孩子 2i/2i+1。",
        instance, difficulty, seed,
    )


class _BinNode:
    __slots__ = ("value", "left", "right")

    def __init__(self, value):
        self.value = value
        self.left = None
        self.right = None


def _build_bin(values: list[int], rng: random.Random) -> _BinNode | None:
    if not values:
        return None
    index = rng.randrange(len(values))
    node = _BinNode(values[index])
    node.left = _build_bin(values[:index], rng)
    node.right = _build_bin(values[index + 1:], rng)
    return node


def _preorder(node):
    if node is None:
        return []
    return [node.value] + _preorder(node.left) + _preorder(node.right)


def _inorder(node):
    if node is None:
        return []
    return _inorder(node.left) + [node.value] + _inorder(node.right)


def _postorder(node):
    if node is None:
        return []
    return _postorder(node.left) + _postorder(node.right) + [node.value]


def _levelorder(node):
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


def _tree_text(node) -> str:
    if node is None:
        return "空"
    if node.left is None and node.right is None:
        return str(node.value)
    return f"{node.value}({_tree_text(node.left)},{_tree_text(node.right)})"


def _section_5_3(seed: str, difficulty: int, mode: str | None = None, *,
                 method: str = "", rule_id: str = "section.5.3.v1") -> VerificationInstance:
    rng = random.Random(f"5.3:{seed}")
    values = rng.sample(range(10, 99), rng.randint(5, 8))
    tree = _build_bin(values, rng)
    modes = {"pre": _preorder(tree), "in": _inorder(tree), "post": _postorder(tree)}
    if mode == "level":
        modes["level"] = _levelorder(tree)
    mode = mode or rng.choice(["pre", "in", "post"])
    labels = {"pre": "先序", "in": "中序", "post": "后序", "level": "层次"}
    # 方法级目标在“完整遍历序列”和“第 k 个访问结点”之间换形状；
    # 小节级仍保留完整序列，避免同节同时出现无法比较的局部问题。
    ask = "kth" if method and _index(f"5.3.ask:{seed}", 2) == 0 else "full"
    tree_text = _tree_text(tree)
    if ask == "kth":
        kth = rng.randrange(1, len(modes[mode]) + 1)
        correct = str(modes[mode][kth - 1])
        distractors = _distinct(correct, [str(value) for value in modes[mode] if str(value) != correct] + ["空"], 3)
        question = (
            f"二叉树的结构为 {tree_text}（括号内依次为左、右子树，空子树记为“空”）。"
            f"按{labels[mode]}遍历，第 {kth} 个被访问的结点是（ ）。"
        )
        explanation = f"{labels[mode]}序列为 {_seq(modes[mode])}，第 {kth} 个是 {correct}。"
    else:
        correct = _seq(modes[mode])
        others = [_seq(value) for key, value in modes.items() if key != mode]
        distractors = _distinct(correct, others + [
            _seq(list(reversed(modes[mode]))), _seq(sorted(values)), _seq(values[1:] + values[:1]),
        ], 3)
        question = (
            f"二叉树的结构为 {tree_text}（括号内依次为左、右子树，空子树记为“空”）。"
            f"{labels[mode]}遍历序列是（ ）。"
        )
        explanation = f"按{labels[mode]}遍历规则访问，得到 {correct}。"
    instance = {"values": values, "tree": tree_text, "mode": mode,
                "pre": modes["pre"], "in": modes["in"], "post": modes["post"]}
    if mode == "level":
        instance["level"] = modes["level"]
    if ask == "kth":
        instance["ask"] = "kth"
        instance["kth"] = kth
    elif method:
        instance["ask"] = "full"
    if method:
        instance["method"] = method
    hint = ("层次：逐层从左到右；先序：根左右；中序：左根右；后序：左右根。"
            if mode == "level" else "先序：根左右；中序：左根右；后序：左右根。")
    return _make(
        rule_id, "section.5.3", question, correct, distractors, explanation, hint,
        instance, difficulty, seed,
    )


def _iterative_traversal_trace(node, mode: str) -> tuple[list[int], list[list[int]]]:
    """返回访问序列，以及每次访问后栈中从栈底到栈顶的结点值。"""
    visited: list[int] = []
    snapshots: list[list[int]] = []
    if mode == "preorder":
        stack = [node] if node is not None else []
        while stack:
            current = stack.pop()
            visited.append(current.value)
            snapshots.append([item.value for item in stack])
            if current.right is not None:
                stack.append(current.right)
            if current.left is not None:
                stack.append(current.left)
        return visited, snapshots
    if mode == "postorder":
        stack: list[_BinNode] = []
        current = node
        last = None
        while current is not None or stack:
            while current is not None:
                stack.append(current)
                current = current.left
            current = stack[-1]
            if current.right is not None and current.right is not last:
                current = current.right
                continue
            stack.pop()
            visited.append(current.value)
            snapshots.append([item.value for item in stack])
            last = current
            current = None
        return visited, snapshots
    stack: list[_BinNode] = []
    current = node
    while current is not None or stack:
        while current is not None:
            stack.append(current)
            current = current.left
        current = stack.pop()
        visited.append(current.value)
        snapshots.append([item.value for item in stack])
        current = current.right
    return visited, snapshots


def _iterative_traversal_instance(seed: str, difficulty: int, mode: str) -> VerificationInstance:
    rng = random.Random(f"5.3.{mode}:{seed}")
    values = rng.sample(range(10, 99), rng.randint(5, 8))
    tree = _build_bin(values, rng)
    visited, snapshots = _iterative_traversal_trace(tree, mode)
    candidates = [index for index, stack in enumerate(snapshots) if stack]
    step = rng.choice(candidates) if candidates else len(snapshots) - 1
    stack = snapshots[step]
    labels = {"inorder": "中序", "preorder": "先序", "postorder": "后序"}
    label = labels[mode]
    process = {
        "inorder": "左子树优先：沿左孩子一路入栈，弹出访问后转向右子树",
        "preorder": "根左右：访问结点后先压右孩子、再压左孩子",
        "postorder": "左右根：先沿左孩子入栈，右子树访问完后再弹出访问根",
    }[mode]
    ask = "stack" if _index(f"iter.ask:{seed}", 2) == 0 else "next"
    if ask == "next":
        next_index = step + 1
        correct = str(visited[next_index]) if next_index < len(visited) else "遍历结束"
        others = [str(value) for value in visited if str(value) != correct] + ["遍历结束", "空"]
        distractors = _distinct(correct, others, 3)
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"使用显式栈进行非递归{label}遍历（{process}）。访问到第 {step + 1} 个结点"
            f"（值为 {visited[step]}）后，下一个被访问的结点是（ ）。"
        )
        explanation = f"按{label}非递归过程执行，访问 {visited[step]} 后下一个访问 {correct}。"
        instance = {"method": f"{mode}_iterative", "mode": mode, "tree": _tree_text(tree),
                    "values": values, "visited": visited, "step": step + 1,
                    "stack": stack, "ask": ask}
    else:
        correct = _seq(stack) if stack else "空"
        others = [_seq(item) for item in snapshots if item and item != stack]
        distractors = _distinct(correct, others + ["空", _seq(visited), _seq(list(reversed(stack)))], 3)
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"使用显式栈进行非递归{label}遍历（{process}）。访问到第 {step + 1} 个结点"
            f"（值为 {visited[step]}）后，栈中从栈底到栈顶的结点值是（ ）。"
        )
        explanation = f"按{label}非递归过程执行，访问 {visited[step]} 后栈中从栈底到栈顶为 {correct}。"
        instance = {"method": f"{mode}_iterative", "mode": mode, "tree": _tree_text(tree),
                    "values": values, "visited": visited, "step": step + 1,
                    "stack": stack, "ask": ask}
    rule_id = f"section.5.3.{mode}_iterative.v1"
    return _make(
        rule_id, "section.5.3", question, correct, distractors, explanation,
        "非递归遍历要区分“入栈顺序”和“访问顺序”；栈中保存的是尚未访问完的结点。",
        instance, difficulty, seed,
    )


def _inorder_iterative_instance(seed: str, difficulty: int) -> VerificationInstance:
    return _iterative_traversal_instance(seed, difficulty, "inorder")


def _preorder_iterative_instance(seed: str, difficulty: int) -> VerificationInstance:
    return _iterative_traversal_instance(seed, difficulty, "preorder")


def _postorder_iterative_instance(seed: str, difficulty: int) -> VerificationInstance:
    return _iterative_traversal_instance(seed, difficulty, "postorder")


def _threaded_inorder_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.3.threaded:{seed}")
    values = rng.sample(range(10, 99), rng.randint(5, 8))
    tree = _build_bin(values, rng)
    sequence = _inorder(tree)
    index = rng.randrange(1, len(sequence) - 1)
    node, successor, predecessor = sequence[index], sequence[index + 1], sequence[index - 1]
    ask = "successor" if _index(f"threaded.ask:{seed}", 2) == 0 else "predecessor"
    if ask == "predecessor":
        correct = str(predecessor)
        others = [successor, sequence[-1], sequence[0],
                  tree.value if tree is not None else "无"]
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"对该树进行中序线索化（空左指针指向前驱、空右指针指向后继）。"
            f"结点 {node} 的中序前驱是（ ）。"
        )
        explanation = f"中序序列为 {_seq(sequence)}，结点 {node} 的前一个结点是 {predecessor}。"
    else:
        correct = str(successor)
        others = [predecessor, tree.value if tree is not None else "无",
                  sequence[-1], sequence[0]]
        question = (
            f"二叉树的结构为 {_tree_text(tree)}（括号内依次为左、右子树，空子树记为“空”）。"
            f"对该树进行中序线索化（空左指针指向前驱、空右指针指向后继）。"
            f"结点 {node} 的中序后继是（ ）。"
        )
        explanation = f"中序序列为 {_seq(sequence)}，结点 {node} 的下一个结点是 {successor}。"
    distractors = _distinct(correct, others, 3)
    return _make(
        "section.5.3.threaded_inorder.v1", "section.5.3", question, correct, distractors,
        explanation,
        "先写出中序序列；中序后继/前驱就是序列中紧邻当前结点的结点。",
        {"method": "threaded_inorder", "values": values, "tree": _tree_text(tree),
         "sequence": sequence, "node": node, "successor": successor,
         "predecessor": predecessor, "ask": ask},
        difficulty, seed,
    )


def _section_5_4(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.4:{seed}")
    n = rng.randint(5, 12)
    ask = rng.choice(["nulls", "threads"])
    if ask == "nulls":
        correct = n + 1
        question = f"一棵有 {n} 个结点的二叉树采用二叉链表存储，空指针域的个数是（ ）。"
        why = "n 个结点共有 2n 个指针域，其中 n-1 条指向孩子，空指针域为 2n-(n-1)=n+1。"
    else:
        correct = n + 1
        question = f"一棵有 {n} 个结点的二叉树进行中序线索化，线索（thread）的条数是（ ）。"
        why = "中序线索化把 n+1 个空指针域改为指向前驱/后继的线索。"
    distractors = _distinct(correct, [n, n - 1, 2 * n], 3)
    return _make(
        "section.5.4.v1", "section.5.4", question, correct, distractors,
        why, "二叉链表有 2n 个指针域，n-1 个指向孩子，其余 n+1 个为空。",
        {"n": n, "ask": ask}, difficulty, seed,
    )


def _section_5_5(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.5:{seed}")
    size = rng.randint(6, 8)
    parents = {index: rng.randint(1, index - 1) for index in range(2, size + 1)}
    children = {index: [] for index in range(1, size + 1)}
    for node, parent in parents.items():
        children[parent].append(node)
    for kids in children.values():
        kids.sort()
    node = rng.randint(1, size)
    ask = rng.choice(["left", "right"])
    kids = children[node]
    if ask == "left":
        correct = f"结点 {kids[0]}" if kids else "无"
        question = f"一般树中结点 {node} 的孩子依次为 {', '.join(map(str, kids)) or '无'}。用左孩子右兄弟表示法转换后，结点 {node} 的左孩子是（ ）。"
        why = "左孩子指向一般树的第一个孩子。"
        others = [f"结点 {index}" for index in range(1, size + 1) if index != node]
        distractors = _distinct(correct, others + ["无", f"结点 {parents.get(node, '无')}"], 3)
    else:
        if node in parents and parents[node] in children:
            ordered = children[parents[node]]
            index = ordered.index(node)
            next_sibling = ordered[index + 1] if index + 1 < len(ordered) else None
        else:
            next_sibling = None
        correct = f"结点 {next_sibling}" if next_sibling else "无"
        question = f"一般树中结点 {node} 的父结点为 {parents.get(node, '无')}。用左孩子右兄弟表示法转换后，结点 {node} 的右孩子（下一个兄弟）是（ ）。"
        why = "右孩子指向一般树中的下一个兄弟。"
        others = [f"结点 {index}" for index in range(1, size + 1) if index != node]
        distractors = _distinct(correct, others + ["无", f"结点 {parents.get(node, '无')}"], 3)
    return _make(
        "section.5.5.v1", "section.5.5", question, correct, distractors,
        why, "左孩子=第一个孩子；右孩子=下一个兄弟。",
        {"parents": parents, "children": children, "node": node, "ask": ask}, difficulty, seed,
    )


def _section_5_7(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"5.7:{seed}")
    size = rng.randint(5, 8)
    parent = list(range(size))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    operations = []
    for _ in range(rng.randint(4, 7)):
        a, b = rng.sample(range(size), 2)
        ra, rb = find(a), find(b)
        operations.append((a, b))
        if ra != rb:
            parent[rb] = ra
    target = rng.randrange(size)
    correct = find(target)
    sets = len({find(index) for index in range(size)})
    ask = rng.choice(["root", "sets"])
    if ask == "root":
        correct = find(target)
        question = (
            f"并查集有 {size} 个元素（编号 0～{size - 1}），初始各自成集。"
            f"依次执行 union{operations} 后，元素 {target} 所在集合的根是（ ）。"
        )
        why = f"按父指针向上找根并压缩路径，元素 {target} 的根为 {correct}。"
        distractors = _distinct(correct, [index for index in range(size) if index != correct], 3)
    else:
        correct = sets
        question = (
            f"并查集有 {size} 个元素（编号 0～{size - 1}），初始各自成集。"
            f"依次执行 union{operations} 后，集合个数是（ ）。"
        )
        why = f"每次有效 union 减少一个集合，最终有 {sets} 个集合。"
        distractors = _distinct(correct, [correct - 1, correct + 1, size], 3)
    return _make(
        "section.5.7.v1", "section.5.7", question, correct, distractors,
        why, "union 只合并不同集合；find 沿父指针找根。",
        {"size": size, "operations": operations, "ask": ask, "sets": sets, "target": target},
        difficulty, seed,
    )


def _binary_number_instance(seed: str, difficulty: int) -> VerificationInstance:
    """完全二叉树的编号：联合关系或单独高度/孩子。"""
    rng = random.Random(f"binary-number:{seed}")
    n = rng.randint(10, 30)
    k = rng.randint(1, n)
    height = math.ceil(math.log2(n + 1))
    parent = k // 2 if k > 1 else None
    left = 2 * k if 2 * k <= n else None
    right = 2 * k + 1 if 2 * k + 1 <= n else None

    def label(value):
        return "无" if value is None else str(value)

    ask = "height" if _index(f"binary-number.ask:{seed}", 2) == 0 else "relations"
    if ask == "height":
        correct = str(height)
        distractors = _distinct(correct, [str(height - 1), str(height + 1), str(n), str(math.ceil(math.log2(n)))], 3)
        question = f"一棵有 {n} 个结点的完全二叉树按层编号（根为 1），该树的高度是（ ）。"
        explanation = f"完全二叉树高度为 ⌈log2(n+1)⌉=⌈log2({n + 1})⌉={height}。"
        instance = {"method": "binary_number", "n": n, "height": height, "ask": ask}
    else:
        correct = f"双亲 {label(parent)}，左孩子 {label(left)}，右孩子 {label(right)}"
        distractors = _distinct(correct, [
            f"双亲 {label(parent)}，左孩子 {label(right)}，右孩子 {label(left)}",
            f"双亲 {label(k - 1 if k > 1 else None)}，左孩子 {label(left)}，右孩子 {label(right)}",
            f"双亲 {label(parent)}，左孩子 {label(2 * k + 2 if 2 * k + 2 <= n else None)}，右孩子 {label(right)}",
        ], 3)
        question = (
            f"一棵有 {n} 个结点的完全二叉树按层编号（根为 1）。"
            f"编号 {k} 的结点的双亲、左孩子、右孩子编号分别是什么？"
        )
        explanation = "结点 k 的双亲为 ⌊k/2⌋，孩子为 2k/2k+1，超出 n 的记为无。"
        instance = {"method": "binary_number", "n": n, "k": k, "height": height,
                    "parent": parent, "left": left, "right": right, "ask": ask}
    return _make(
        "section.5.2.binary_number.v1", "section.5.2", question, correct, distractors,
        explanation, "先用 n 判断孩子是否存在，再套用双亲 ⌊k/2⌋、左孩子 2k、右孩子 2k+1。",
        instance, difficulty, seed,
    )


def _huffman_codes(weights: list[int]) -> dict[str, str]:
    return huffman_trace(weights)[0]


def _huffman_code_instance(seed: str, difficulty: int) -> VerificationInstance:
    """给定树填写多个编码；同一结构换字符、换权重都不能算新变式。"""
    rng = random.Random(f"huffman-code:{seed}")
    count = rng.randint(4, 8)
    weights = rng.sample(range(1, 70), count)
    chars = [chr(ord("A") + index) for index in range(count)]
    codes = _huffman_codes(weights)
    ask = "random" if _index(f"huffman-code.ask:{seed}", 2) == 0 else "longest"
    if ask == "longest":
        targets = tuple(sorted(sorted(chars, key=lambda char: (-len(codes[char]), char))[:3]))
    else:
        targets = tuple(sorted(rng.sample(chars, 3)))
    rule = "tree.huffman_wpl.huffman_code.v2"
    answer_fields = targets
    answer = ",".join(codes[char] for char in targets)
    if ask == "longest":
        description = (
            f"根据图中的哈夫曼树，从根走到叶子，写出编码最长的 3 个字符 "
            f"{'、'.join(targets)} 的编码。左 0，右 1。"
        )
    else:
        description = f"根据图中的哈夫曼树，从根走到叶子，分别写出字符 {'、'.join(targets)} 的编码。左 0，右 1。"
    explanation = "从根开始逐边读出 0 或 1：" + "；".join(
        f"{char} 的路径是 {' → '.join(codes[char])}，编码为 {codes[char]}" for char in targets) + "。"
    return VerificationInstance(
        rule_id=rule, rule_version="v2", capability_id="tree.huffman_wpl",
        signature=_sig({"rule": rule, "leaf_paths": sorted(codes.values())}),
        description=description,
        options={}, answer=answer,
        explanation=explanation,
        hint="每个字符从根重新出发，沿途每走一条边就记一位，到它自己的叶子时停下。",
        difficulty=difficulty,
        source={"kind": "verified_variant", "rule_id": rule, "rule_version": "v2",
                "instance": {"method": "huffman_code", "weights": dict(zip(chars, weights)),
                             "codes": codes, "targets": list(targets), "ask": ask}},
        answer_fields=answer_fields, diagram=binary_tree_diagram(codes),
    )


def _huffman_decode_instance(seed: str, difficulty: int) -> VerificationInstance:
    rng = random.Random(f"huffman-decode:{seed}")
    count = rng.randint(3, 5)
    weights = rng.sample(range(1, 70), count)
    chars = [chr(ord("A") + index) for index in range(count)]
    codes = _huffman_codes(weights)
    text = "".join(rng.choice(chars) for _ in range(rng.randint(6, 10)))
    encoded = "".join(codes[char] for char in text)
    correct = text
    others = [
        text[::-1],
        text[1:] + text[:1],
        next((text[:index] + other + text[index + 1:] for index, other in enumerate(chars) if other != text[0]),
             text),
    ]
    distractors = _distinct(correct, others, 3)
    code_text = "，".join(f"{char}={codes[char]}" for char in sorted(codes))
    ask = "text" if _index(f"huffman-decode.ask:{seed}", 2) == 0 else "length"
    if ask == "length":
        correct = str(len(encoded))
        distractors = _distinct(correct, [str(len(encoded) - 1), str(len(encoded) + 1),
                                          str(len(text)), str(len(codes))], 3)
        question = f"已知哈夫曼编码 {code_text}。编码串 {encoded} 共有多少位？"
        explanation = f"编码串 {encoded} 逐位计数，共 {len(encoded)} 位。"
        instance = {"method": "huffman_decode", "weights": dict(zip(chars, weights)),
                    "codes": codes, "encoded": encoded, "text": text, "ask": ask}
    else:
        question = f"已知哈夫曼编码 {code_text}。编码串 {encoded} 解码为（ ）。"
        explanation = f"按前缀码逐位匹配，编码串 {encoded} 对应字符序列 {correct}。"
        instance = {"method": "huffman_decode", "weights": dict(zip(chars, weights)),
                    "codes": codes, "encoded": encoded, "text": text, "ask": ask}
    return _make(
        "tree.huffman_wpl.huffman_decode.v1", "tree.huffman_wpl", question,
        correct, distractors, explanation,
        "从编码串开头逐位读取，匹配到一个完整码字就输出字符，再继续读下一位。",
        instance, difficulty, seed,
    )


def _huffman_optimality_instance(seed: str, difficulty: int) -> VerificationInstance:
    facts = [
        ("哈夫曼算法每次合并当前权值最小的两棵树，使带权路径长度最小", True),
        ("哈夫曼树中权值较大的叶子通常离根较近", True),
        ("哈夫曼编码是一种前缀码", True),
        ("给定权值可能存在多棵结构不同但 WPL 相同的哈夫曼树", True),
        ("哈夫曼树一定是唯一的", False),
        ("权值最小的叶子一定直接挂在根结点下", False),
        ("哈夫曼编码对每个字符都是唯一的", False),
        ("哈夫曼树的所有叶子都在同一层", False),
    ]
    return _concept(seed, "tree.huffman_wpl", "tree.huffman_wpl.optimality.v1",
                    "哈夫曼树最优性", facts, difficulty, method="huffman_optimality")


def huffman_worked_example(seed: str) -> dict:
    """三叶树独立于四叶起的题库，因此不会提前曝光任何验证变式。"""
    rng = random.Random(f"huffman-worked-example:{seed}")
    codes = _huffman_codes(rng.sample(range(1, 16), 3))
    return {"diagram": binary_tree_diagram(codes), "paths": dict(sorted(codes.items()))}


def _traversal_generator(method: str):
    mode = {"preorder": "pre", "inorder": "in", "postorder": "post", "levelorder": "level"}[method]
    rule_id = f"section.5.3.{method}.v1"
    return lambda seed, difficulty: _section_5_3(
        seed, difficulty, mode, method=method, rule_id=rule_id,
    )

"""哈夫曼树：编码、解码、WPL、最优性事实与逐轮建树轨迹。"""
from __future__ import annotations

import heapq

from app.services.learning_diagrams import binary_tree_diagram


def _build_huffman(weights: list[int]):
    """按权值构造哈夫曼树，返回根与每轮合并帧。

    权值相同时先取较早入队者；每次先取左孩子，再取右孩子。
    ``huffman_codes`` 和 ``huffman_trace`` 共用这一份建树过程。
    """
    heap = [(weight, index, chr(65 + index), None, None) for index, weight in enumerate(weights)]
    heapq.heapify(heap)
    serial = len(heap)
    frames = []
    while len(heap) > 1:
        left = heapq.heappop(heap)
        right = heapq.heappop(heap)
        parent = (left[0] + right[0], serial, left[2] + right[2], left, right)
        heapq.heappush(heap, parent)
        serial += 1
        frames.append((left, right, parent, list(heap)))
    return heap[0], frames


def _leaf_codes(root) -> dict[str, str]:
    codes: dict[str, str] = {}

    def walk(node, path):
        if node[3] is None:
            codes[node[2]] = path or "0"
        else:
            walk(node[3], path + "0")
            walk(node[4], path + "1")

    walk(root, "")
    return codes


def huffman_codes(weights: list[int]) -> dict[str, str]:
    root, _ = _build_huffman(weights)
    return _leaf_codes(root)


def huffman_trace(weights: list[int]) -> tuple[dict[str, str], list[dict]]:
    root, frames = _build_huffman(weights)

    def queue(items):
        return [f"{label}（{weight}）" for weight, _, label, *_ in sorted(items)]

    steps = [{"text": "把每个字符看成一棵只有根的树，按权值从小到大排队。", "queue": queue([(w, i, chr(65 + i), None, None)
                                                                                     for i, w in enumerate(weights)])}]
    for left, right, parent, heap in frames:
        steps.append({
            "text": f"取最小的 {left[2]}（{left[0]}）和 {right[2]}（{right[0]}），"
                    f"分别接在左、右，合并后把 {parent[2]}（{parent[0]}）放回队列。",
            "queue": queue(heap),
            "diagram": binary_tree_diagram(_leaf_codes(parent)),
        })
    codes = _leaf_codes(root)
    steps.append({"text": "从根出发，左边记 0、右边记 1；走到字符所在的叶子时停下。",
                  "diagram": binary_tree_diagram(codes), "codes": dict(sorted(codes.items()))})
    return codes, steps


def huffman_decode(codes: dict[str, str], encoded: str) -> str:
    reverse = {code: char for char, code in codes.items()}
    result = []
    current = ""
    for bit in encoded:
        current += bit
        if current in reverse:
            result.append(reverse[current])
            current = ""
    if current:
        raise ValueError("编码串没有完整匹配")
    return "".join(result)


def huffman_decode_steps(codes: dict[str, str], encoded: str) -> list[dict]:
    reverse = {code: char for char, code in codes.items()}
    result = []
    current = ""
    for bit in encoded:
        current += bit
        if current in reverse:
            result.append({"code": current, "char": reverse[current]})
            current = ""
    if current:
        raise ValueError("编码串没有完整匹配")
    return result


def huffman_wpl(codes: dict[str, str], weights: dict[str, int]) -> int:
    return sum(weights[char] * len(code) for char, code in codes.items())


def huffman_total_wpl(weights: list[int]) -> int:
    """按合并代价求总带权路径长度，供答案复算使用。"""
    heap = list(weights)
    heapq.heapify(heap)
    total = 0
    while len(heap) > 1:
        left = heapq.heappop(heap)
        right = heapq.heappop(heap)
        total += left + right
        heapq.heappush(heap, left + right)
    return total


HUFFMAN_FACTS = {
    "哈夫曼算法每次合并当前权值最小的两棵树，使带权路径长度最小": True,
    "哈夫曼树中权值较大的叶子通常离根较近": True,
    "哈夫曼编码是一种前缀码": True,
    "给定权值可能存在多棵结构不同但 WPL 相同的哈夫曼树": True,
    "哈夫曼树一定是唯一的": False,
    "权值最小的叶子一定直接挂在根结点下": False,
    "哈夫曼编码对每个字符都是唯一的": False,
    "哈夫曼树的所有叶子都在同一层": False,
}


def huffman_fact(text: str) -> bool:
    return HUFFMAN_FACTS[text]


def huffman_optimality_steps() -> list[dict]:
    """最优性事实卡的可渲染步骤；明确不是形式证明。"""
    return [{"claim": text, "holds": value} for text, value in HUFFMAN_FACTS.items()]

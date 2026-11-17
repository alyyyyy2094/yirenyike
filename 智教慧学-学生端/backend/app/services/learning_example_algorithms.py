"""演示与核对共用的确定性数据结构算法。"""
from collections import deque
import heapq

from app.services.learning_diagrams import binary_tree_diagram


def huffman_trace(weights: list[int]) -> tuple[dict[str, str], list[dict]]:
    # 权值相同则先取较早入队者；每次先取左孩子，再取右孩子。
    heap = [(weight, i, chr(65 + i), None, None) for i, weight in enumerate(weights)]
    heapq.heapify(heap)
    serial = len(heap)

    def queue():
        return [f"{label}（{weight}）" for weight, _, label, *_ in sorted(heap)]

    steps = [{"text": "把每个字符看成一棵只有根的树，按权值从小到大排队。", "queue": queue()}]
    while len(heap) > 1:
        left, right = heapq.heappop(heap), heapq.heappop(heap)
        weight, label = left[0] + right[0], left[2] + right[2]
        parent = (weight, serial, label, left, right)
        heapq.heappush(heap, parent)
        serial += 1
        steps.append({"text": f"取最小的 {left[2]}（{left[0]}）和 {right[2]}（{right[0]}），"
                              f"分别接在左、右，合并后把 {label}（{weight}）放回队列。",
                      "queue": queue(), "diagram": binary_tree_diagram(_leaf_codes(parent))})
    codes = _leaf_codes(heap[0])
    steps.append({"text": "从根出发，左边记 0、右边记 1；走到字符所在的叶子时停下。",
                  "diagram": binary_tree_diagram(codes), "codes": dict(sorted(codes.items()))})
    return codes, steps


def _leaf_codes(heap_entry) -> dict[str, str]:
    codes = {}

    def walk(node, path):
        if node[3] is None:
            codes[node[2]] = path or "0"
        else:
            walk(node[3], path + "0")
            walk(node[4], path + "1")

    walk(heap_entry, "")
    return codes


def bfs_trace(edges: list[tuple[str, str]], start: str, *, late_marking: bool = False,
              neighbor_order: dict[str, list[str]] | None = None,
              events: list[dict] | None = None) -> tuple[list[str], list[dict]]:
    neighbors: dict[str, set[str]] = {start: set()}
    for a, b in edges:
        neighbors.setdefault(a, set()).add(b)
        neighbors.setdefault(b, set()).add(a)
    ordering = neighbor_order or {}
    if any(vertex not in neighbors or len(values) != len(neighbors[vertex]) or set(values) != neighbors[vertex]
           for vertex, values in ordering.items()):
        raise ValueError("逐点邻接顺序必须列出该顶点的所有邻点，且不得重复。")
    queue, discovered, order = deque([start]), set() if late_marking else {start}, []

    def record(action, vertex):
        if events is not None:
            events.append({"step": len(events) + 1, "action": action, "vertex": vertex, "queue": list(queue)})

    record("enqueue", start)
    initial = "先不标记，等出队再标记。" if late_marking else "并标记为已发现。"
    steps = [{"text": f"把起点 {start} 入队，{initial}", "queue": [start], "order": []}]
    while queue:
        vertex = queue.popleft()
        record("dequeue", vertex)
        if late_marking and vertex in discovered:
            steps.append({"text": f"重复的 {vertex} 出队，已访问过，跳过。", "queue": list(queue), "order": list(order)})
            continue
        order.append(vertex)
        if late_marking:
            discovered.add(vertex)
        added = [item for item in ordering.get(vertex, sorted(neighbors[vertex])) if item not in discovered]
        if not late_marking:
            discovered.update(added)
        for item in added:
            queue.append(item)
            record("enqueue", item)
        if added:
            timing = "入队，暂不标记。" if late_marking else "入队，并立即标记。"
            sequence = "按题面顺序" if vertex in ordering else "按字母顺序"
            action = f"把未标记的邻点 {'、'.join(added)} {sequence}{timing}"
        else:
            action = "没有新的邻点可以入队。"
        visit = "访问并标记" if late_marking else "访问"
        steps.append({"text": f"{vertex} 出队并{visit}。{action}", "active": vertex,
                      "queue": list(queue), "order": list(order)})
    if remaining := sorted(neighbors.keys() - discovered):
        steps.append({"text": f"队列已空；{'、'.join(remaining)} 无法从 {start} 到达。",
                      "queue": [], "order": list(order)})
    return order, steps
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


def circular_queue_trace(capacity: int, operations: list[int | str | None]) -> list[dict]:
    """用计数器区分空满，None 表示出队。每一步保留独立的环形槽位快照。"""
    slots = [None] * capacity
    front = rear = count = 0
    steps = []
    for number, value in enumerate(operations, 1):
        if value is None:
            if count == 0:
                text = "队空，跳过出队。"
            else:
                text = f"从下标 {front} 移出 {slots[front]}，队头下标向前移动。"
                slots[front] = None
                front = (front + 1) % capacity
                count -= 1
        elif count == capacity:
            text = f"队满，跳过入队 {value}。"
        else:
            text = f"在下标 {rear} 写入 {value}，下一写入位置向前移动。"
            slots[rear] = value
            rear = (rear + 1) % capacity
            count += 1
        steps.append(dict(number=number, text=text, front=front, rear=rear, count=count, slots=slots.copy()))
    return steps

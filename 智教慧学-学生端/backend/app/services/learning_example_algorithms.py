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


def stack_trace(operations: list[str]) -> list[dict]:
    """顺序执行 push:<标签> / pop，保存每步栈内容。"""
    stack: list[str] = []
    steps: list[dict] = []
    for number, raw in enumerate(operations, 1):
        op = str(raw).strip()
        text = ""
        popped = None
        if op.startswith("push:"):
            label = op.split(":", 1)[1].strip()
            if not label:
                raise ValueError("push 需要标签")
            stack.append(label)
            text = f"入栈 {label}，当前栈顶是 {label}，栈={stack}"
        elif op == "pop":
            if not stack:
                text = "栈空，跳过出栈"
            else:
                popped = stack.pop()
                text = f"出栈 {popped}，栈={stack}"
        else:
            raise ValueError("栈操作只接受 push:<标签> 或 pop")
        steps.append({
            "number": number, "text": text, "stack": stack.copy(),
            "popped": popped, "top": stack[-1] if stack else None,
        })
    return steps


def quick_partition_trace(values: list[int], *, pivot_index: int = 0,
                          scheme: str = "pit") -> list[dict]:
    """第一趟划分；默认教材挖坑法（基准移到左端）。"""
    if pivot_index < 0 or pivot_index >= len(values):
        raise ValueError("pivot_index 超出数组范围")
    array = list(values)
    pivot = array[pivot_index]
    steps: list[dict] = []
    if scheme == "pit":
        if pivot_index != 0:
            array[0], array[pivot_index] = array[pivot_index], array[0]
            steps.append({"text": f"把基准 {pivot} 换到左端，数组={array}", "array": array.copy()})
        low, high = 0, len(array) - 1
        while low < high:
            while low < high and array[high] >= pivot:
                high -= 1
            if low < high:
                array[low] = array[high]
                steps.append({
                    "text": f"从右向左找到 {array[low]} < 基准 {pivot}，填入左坑 {low}，数组={array}",
                    "array": array.copy(), "low": low, "high": high,
                })
                low += 1
            while low < high and array[low] <= pivot:
                low += 1
            if low < high:
                array[high] = array[low]
                steps.append({
                    "text": f"从左向右找到 {array[high]} > 基准 {pivot}，填入右坑 {high}，数组={array}",
                    "array": array.copy(), "low": low, "high": high,
                })
                high -= 1
        array[low] = pivot
        steps.append({
            "text": f"基准 {pivot} 填入位置 {low}，第一趟划分完成，数组={array}",
            "array": array.copy(), "pivot_position": low,
        })
        return steps
    if scheme == "lomuto":
        if pivot_index != len(array) - 1:
            array[pivot_index], array[-1] = array[-1], array[pivot_index]
            steps.append({"text": f"把基准 {pivot} 换到右端，数组={array}", "array": array.copy()})
        i = 0
        for j in range(len(array) - 1):
            if array[j] <= pivot:
                if i != j:
                    array[i], array[j] = array[j], array[i]
                    steps.append({
                        "text": f"{array[i]} ≤ 基准 {pivot}，与位置 {i} 交换，数组={array}",
                        "array": array.copy(), "low": i, "high": j,
                    })
                i += 1
        array[i], array[-1] = array[-1], array[i]
        steps.append({
            "text": f"基准 {pivot} 与位置 {i} 交换，第一趟划分完成，数组={array}",
            "array": array.copy(), "pivot_position": i,
        })
        return steps
    raise ValueError("partition_scheme 只支持 pit 或 lomuto")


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

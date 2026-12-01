"""演示与核对共用的确定性数据结构算法。"""
from collections import deque
import heapq

from app.services.answer_verify import kmp_next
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
                          scheme: str = "pit", detailed: bool = False) -> list[dict]:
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
        if detailed:
            def frame(label: str, text: str, hole: int | None) -> None:
                steps.append(dict(label=label, text=text, low=low, high=high, hole=hole,
                                  pivot=pivot, array=array.copy()))

            frame("保存枢轴", f"把枢轴 {pivot} 单独保存。左端成为空位，先从右端寻找能填左边的值。", low)
        while low < high:
            while low < high and array[high] >= pivot:
                if detailed:
                    frame("右指针继续左移", f"下标 {high} 的 {array[high]} ≥ 枢轴 {pivot}，留在右侧，high 左移。", low)
                high -= 1
            if low < high:
                if detailed:
                    frame("右指针停位", f"下标 {high} 的 {array[high]} < 枢轴 {pivot}，high 停在这里。", low)
                array[low] = array[high]
                if detailed:
                    frame("写回左侧", f"把 {array[low]} 填入下标 {low}，原来的下标 {high} 成为空位。", high)
                else:
                    steps.append({
                        "text": f"从右向左找到 {array[low]} < 基准 {pivot}，填入左坑 {low}，数组={array}",
                        "array": array.copy(), "low": low, "high": high,
                    })
                low += 1
            while low < high and array[low] <= pivot:
                if detailed:
                    frame("左指针继续右移", f"下标 {low} 的 {array[low]} ≤ 枢轴 {pivot}，留在左侧，low 右移。", high)
                low += 1
            if low < high:
                if detailed:
                    frame("左指针停位", f"下标 {low} 的 {array[low]} > 枢轴 {pivot}，low 停在这里。", high)
                array[high] = array[low]
                if detailed:
                    frame("写回右侧", f"把 {array[high]} 填入下标 {high}，原来的下标 {low} 成为空位。", low)
                else:
                    steps.append({
                        "text": f"从左向右找到 {array[high]} > 基准 {pivot}，填入右坑 {high}，数组={array}",
                        "array": array.copy(), "low": low, "high": high,
                    })
                high -= 1
        array[low] = pivot
        if detailed:
            frame("枢轴归位", f"low 和 high 在下标 {low} 相遇。把保存的 {pivot} 放回这里，两侧随后可分别排序。", None)
            steps[-1]["pivot_position"] = low
        else:
            steps.append({
                "text": f"基准 {pivot} 填入位置 {low}，第一趟划分完成，数组={array}",
                "array": array.copy(), "pivot_position": low,
            })
        return steps
    if scheme == "swap":
        low, high = 0, len(array) - 1
        if pivot_index != 0:
            array[0], array[pivot_index] = array[pivot_index], array[0]

        def frame(label: str, text: str) -> None:
            steps.append(dict(label=label, text=text, array=array.copy(),
                              low=low, high=high, pivot=pivot))

        frame("选定枢轴", f"将 {pivot} 作为左端枢轴。指针从两端开始，先从右向左找小于枢轴的值。")
        while low < high:
            start = high
            while low < high and array[high] >= pivot:
                high -= 1
            frame("右指针停位", f"high 从 {start} 移到 {high}，"
                  + ("遇到小于枢轴的值。" if low < high else "两指针相遇。"))
            start = low
            while low < high and array[low] <= pivot:
                low += 1
            if low < high:
                frame("左指针停位", f"low 从 {start} 移到 {low}，遇到大于枢轴的值。")
                array[low], array[high] = array[high], array[low]
                frame("交换两端", f"直接交换下标 {low} 与 {high} 的元素。")
        array[0], array[low] = array[low], array[0]
        frame("枢轴归位", f"在下标 {low} 相遇，交换左端枢轴和相遇位置的元素。")
        steps[-1]["pivot_position"] = low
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
    raise ValueError("partition_scheme 只支持 pit、swap 或 lomuto")


def binary_search_trace(values: list[int], target: int) -> list[dict]:
    """闭区间、mid 向下取整的折半查找；保留每次比较的 low/high/mid。"""
    if values != sorted(values):
        raise ValueError("折半查找需要非降序数组。")
    low, high = 0, len(values) - 1
    steps: list[dict] = []
    while low <= high:
        mid = (low + high) // 2
        value = values[mid]
        if value == target:
            relation = "等于目标，查找成功"
        elif value < target:
            relation = "小于目标，丢弃左半区"
        else:
            relation = "大于目标，丢弃右半区"
        steps.append({
            "number": len(steps) + 1, "low": low, "high": high, "mid": mid,
            "value": value, "found": value == target,
            "text": f"当前区间 [{low},{high}]，mid={mid}，比较 {value}：{relation}。",
        })
        if value == target:
            return steps
        if value < target:
            low = mid + 1
        else:
            high = mid - 1
    steps.append({
        "number": len(steps) + 1, "low": low, "high": high, "mid": None,
        "value": None, "found": False, "text": "区间为空，目标不在数组中。",
    })
    return steps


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
    preorder: list[str] = []
    inorder: list[str] = []
    postorder: list[str] = []

    # 三个顺序共用一次遍历结构，分别记录。
    def collect(node: str | None, visiting_set: set[str]) -> None:
        if node is None:
            return
        if node in visiting_set:
            raise ValueError("二叉树存在环，不能进行遍历。")
        visiting_set.add(node)
        seen.add(node)
        left, right = nodes[node]
        preorder.append(node)
        collect(left, visiting_set)
        inorder.append(node)
        collect(right, visiting_set)
        postorder.append(node)
        visiting_set.remove(node)

    collect(root, set())
    if seen != labels:
        raise ValueError("存在从根节点不可达的节点。")
    first = next(
        (index for index, (a, b) in enumerate(zip(preorder, inorder)) if a != b),
        None,
    )
    return {
        "preorder": preorder,
        "inorder": inorder,
        "postorder": postorder,
        "first_difference": (
            {"index": first, "preorder": preorder[first], "inorder": inorder[first]}
            if first is not None else None
        ),
    }


def shortest_path_trace(
    edges: list[tuple[str, str, int]], start: str, *, target: str | None = None,
    method: str = "dijkstra", directed: bool = True,
) -> dict:
    """复用最短路径服务，返回逐步快照和起终点路径。"""
    from app.services.learning_shortest_path import solve_graph

    nodes = sorted({vertex for source, target_vertex, _ in edges for vertex in (source, target_vertex)} | {start})
    if target is not None and target not in nodes:
        raise ValueError("终点不在边表中。")
    payload = [
        {"source": source, "target": target_vertex, "weight": weight}
        for source, target_vertex, weight in edges
    ]
    distances, routes, steps = solve_graph(nodes, payload, start, method, directed)
    selected = target if target is not None else max(
        (vertex for vertex in nodes if routes.get(vertex)),
        key=lambda vertex: (distances[vertex], vertex),
        default=None,
    )
    return {
        "method": method,
        "directed": directed,
        "nodes": nodes,
        "distances": {vertex: (None if distances[vertex] == float("inf") else int(distances[vertex])) for vertex in nodes},
        "routes": routes,
        "target": selected,
        "distance": None if selected is None else (
            None if distances[selected] == float("inf") else int(distances[selected])
        ),
        "steps": steps,
    }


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


def spare_slot_queue_trace(capacity: int, operations: list[int | str | None]) -> list[dict]:
    """预留一个空位的环形队列：front==rear 为空，rear 的下一格是 front 为满。

    capacity 表示数组长度，实际可用容量为 capacity-1。front 指向队首，
    rear 指向下一次写入位置；count 由两者距离现算，不单独维护计数器。
    """
    if capacity < 2:
        raise ValueError("预留空位口径至少需要长度为 2 的数组")
    slots = [None] * capacity
    front = rear = 0
    steps = []
    for number, value in enumerate(operations, 1):
        if value is None:
            if front == rear:
                text = "队空，跳过出队。"
            else:
                text = f"从下标 {front} 移出 {slots[front]}，队头下标向前移动。"
                slots[front] = None
                front = (front + 1) % capacity
        elif (rear + 1) % capacity == front:
            text = f"队满（保留一个空位），跳过入队 {value}。"
        else:
            text = f"在下标 {rear} 写入 {value}，下一写入位置向前移动。"
            slots[rear] = value
            rear = (rear + 1) % capacity
        count = (rear - front) % capacity
        steps.append(dict(number=number, text=text, front=front, rear=rear, count=count, slots=slots.copy()))
    return steps


def queue_trace(operations: list[int | str | None]) -> list[dict]:
    """按先进先出顺序记录普通队列的每次操作。"""
    queue = deque()
    steps = []
    for number, value in enumerate(operations, 1):
        removed = None
        if value is not None:
            queue.append(value)
            text = f"把 {value} 加入队尾。"
        elif queue:
            removed = queue.popleft()
            text = f"从队首移出 {removed}。"
        else:
            text = "队空，跳过出队。"
        steps.append(dict(number=number, text=text, queue=list(queue), removed=removed))
    return steps


def zero_based_kmp_next(pattern: str) -> list[int]:
    return [index - 1 for index in kmp_next(pattern)]


def kmp_match_trace(text: str, pattern: str) -> dict:
    next_values = zero_based_kmp_next(pattern)
    steps = []
    i = j = 0
    while i < len(text) and j < len(pattern):
        frame = dict(text_index=i, pattern_index=j, offset=i - j)
        if text[i] == pattern[j]:
            frame["text"] = f"位置 {i} 与模式串位置 {j} 相同，两个指针后移。"
            i += 1
            j += 1
        else:
            fallback = next_values[j]
            if fallback >= 0:
                frame["text"] = f"失配，按 next[{j}] = {fallback} 回退模式串。"
                j = fallback
            else:
                frame["text"] = "模式串首字符失配，主串指针后移一格。"
                i += 1
        steps.append(frame)
    found = i - j if j == len(pattern) else None
    steps.append(dict(
        text=f"从下标 {found} 开始匹配成功。" if found is not None else "已检查完主串，没有找到匹配。",
        text_index=None, pattern_index=None, offset=found if found is not None else i - j,
    ))
    return dict(text=text, pattern=pattern, next=next_values, found_index=found, steps=steps)

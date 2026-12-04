"""栈与队列：普通队列、循环队列、预留空位队列和栈操作轨迹。"""
from __future__ import annotations

from collections import deque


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

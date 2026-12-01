"""对话与独立验证共用的题目边界特征。"""
from app.services.learning_example_algorithms import bfs_trace, circular_queue_trace


def partition_case(values: list[int], pivot_index: int = 0) -> str:
    pivot = values[pivot_index]
    rest = values[:pivot_index] + values[pivot_index + 1:]
    if pivot in rest:
        return "equal_keys"
    if pivot > max(rest):
        return "max_pivot"
    if pivot < min(rest):
        return "min_pivot"
    return "split"


def bfs_duplicate_checkpoint(edges: list[tuple[str, str]], start: str) -> int | None:
    _, normal = bfs_trace(edges, start)
    _, late = bfs_trace(edges, start, late_marking=True)
    return next((index for index, (left, right) in enumerate(zip(normal, late))
                 if left["queue"] != right["queue"]), None)


def queue_boundaries(capacity: int, operations: list, steps: list[dict]) -> dict[str, int]:
    """取每种边界首次发生的步骤，下标从零开始。"""
    prior = {"front": 0, "rear": 0, "count": 0}
    result = {}
    for index, (operation, step) in enumerate(zip(operations, steps)):
        if step["count"] == prior["count"]:
            if operation is not None and prior["count"] == capacity:
                result.setdefault("full_rejection", index)
            elif operation is None and prior["count"] == 0:
                result.setdefault("empty_rejection", index)
        elif step["front"] < prior["front"] or step["rear"] < prior["rear"]:
            result.setdefault("wraparound", index)
        prior = step
    return result


def queue_misconception_state(capacity: int, steps: list[dict], index: int, form: str) -> dict:
    """返回边界步骤最典型的错误状态；只用于生成核对题，不写正式判分。"""
    after = steps[index]
    before = steps[index - 1] if index else {"front": 0, "rear": 0, "count": 0}
    if form == "full_rejection":
        return {**before, "rear": (before["rear"] + 1) % capacity, "count": capacity + 1}
    if form == "empty_rejection":
        return {**before, "front": (before["front"] + 1) % capacity, "count": -1}
    if form == "wraparound" and after["rear"] < before["rear"]:
        return {**after, "rear": before["rear"] + 1}
    if form == "insert_slot":
        return {"rear": before["front"] + before["count"]}
    return {}


def preferred_verification_case(source: dict, form: str) -> bool:
    facts = source.get("instance") or {}
    if form == "partition" and facts.get("method") == "quick_partition":
        values = facts["values"]
        return partition_case(values) == "split" and values[-1] > values[0]
    if form == "queue_state" and facts.get("method") == "bfs":
        edges = [(str(a), str(b)) for a, b in facts["edges"]]
        return bfs_duplicate_checkpoint(edges, "1") is not None
    if form == "ask:count" and source.get("rule_id") == "queue.circular_counter.v1":
        capacity = facts["capacity"]
        operations = [value for _, value in facts["operations"]]
        steps = circular_queue_trace(capacity, operations)
        boundaries = queue_boundaries(capacity, operations, steps)
        return boundaries.get("full_rejection", len(steps)) < len(steps) - 1
    return False

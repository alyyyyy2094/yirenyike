"""严格核对已观测检查点；最终答案不是手推过程。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.services.learning_example_algorithms import bfs_trace, circular_queue_trace
from app.services.learning_inorder_guidance import validate_tree


Vertex = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{1,8}$")]
TraceAlgorithm = Literal["bfs", "circular_queue", "tree_inorder"]


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    step: int = Field(ge=1, le=30)
    queue: list[Vertex] | None = Field(default=None, max_length=15)
    front: int | None = Field(default=None, ge=0, le=9)
    rear: int | None = Field(default=None, ge=0, le=9)
    count: int | None = Field(default=None, ge=0, le=9)
    node: Vertex | None = None
    visited: list[Vertex] | None = Field(default=None, max_length=8)
    stack: list[Vertex] | None = Field(default=None, max_length=8)


class TreeChildren(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    left: Vertex | None
    right: Vertex | None


class TraceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    algorithm: TraceAlgorithm
    edges: list[list[Vertex]] | None = Field(default=None, max_length=12)
    start: Vertex | None = None
    neighbor_order: dict[Vertex, list[Vertex]] | None = Field(default=None, max_length=8)
    capacity: int | None = Field(default=None, ge=2, le=9)
    operations: list[Annotated[int, Field(ge=1, le=99)] | None] | None = Field(default=None, max_length=16)
    root: Vertex | None = None
    children: dict[Vertex, TreeChildren] | None = Field(default=None, max_length=8)
    checkpoints: list[Checkpoint] = Field(default_factory=list, max_length=16)
    step_mode: Literal["event", "expansion"] = "event"


def inorder_trace(root: str, children: dict[str, TreeChildren]) -> list[dict]:
    nodes = {name: (pair.left, pair.right) for name, pair in children.items()}
    labels = {root, *nodes, *(node for pair in nodes.values() for node in pair if node is not None)}
    if len(labels) > 8:
        raise ValueError("中序核对最多支持八个节点。")
    for label in labels:
        nodes.setdefault(label, (None, None))
    validate_tree(root, nodes)

    steps, stack, visited = [], [], []

    def record(action, node):
        steps.append({"action": action, "node": node, "stack": list(stack), "visited": list(visited)})

    def walk(node):
        if node is None:
            return
        left, right = nodes[node]
        stack.append(node)
        record("enter", node)
        walk(left)
        visited.append(node)
        record("visit", node)
        walk(right)
        stack.pop()
        record("leave", node)

    walk(root)
    return steps


def compare_trace(data: TraceInput) -> dict:
    """仅输出首个有记录的差异，未记录的步骤保留为未知。"""
    if data.algorithm == "bfs":
        if not data.start or not data.edges or any(
                item is not None for item in (data.capacity, data.operations, data.root, data.children)):
            raise ValueError("需要无向边和起点。")
        if any(len(edge) != 2 or edge[0] == edge[1] for edge in data.edges):
            raise ValueError("每条边需要两个不同端点。")
        if len({data.start, *(v for edge in data.edges for v in edge)}) > 8:
            raise ValueError("试点最多支持八个顶点。")
        if data.step_mode == "expansion":
            # A405 使用“起点入队=第1步，每次扩展=下一步”的节点口径。
            _, steps = bfs_trace([tuple(edge) for edge in data.edges], data.start,
                                 neighbor_order=data.neighbor_order)
            rule = "bfs.undirected.expansion.v1"
        else:
            steps = []
            bfs_trace([tuple(edge) for edge in data.edges], data.start,
                      neighbor_order=data.neighbor_order, events=steps)
            rule = "bfs.undirected.enqueue_mark.v1"
        fields = ("queue",)
        order = "题面指定" if data.neighbor_order else "字母顺序"
    elif data.algorithm == "circular_queue":
        if data.capacity is None or not data.operations or any(
                item is not None for item in (data.edges, data.start, data.neighbor_order, data.root, data.children)):
            raise ValueError("需要容量和操作序列，出队用 null 表示。")
        steps = circular_queue_trace(data.capacity, data.operations)
        fields = ("front", "rear", "count")
        rule = "queue.circular_counter.v1"
        order = "操作顺序"
    else:
        if data.root is None or data.children is None or any(item is not None for item in (
                data.edges, data.start, data.neighbor_order, data.capacity, data.operations)):
            raise ValueError("需要根节点与明确的左右孩子关系。")
        steps = inorder_trace(data.root, data.children)
        fields = ("node", "visited", "stack")
        rule = "tree.inorder.recursion.v1"
        order = "左子树、根、右子树"
    result = {"rule": rule, "algorithm": data.algorithm, "observed": len(data.checkpoints),
              "order": order}
    if not data.checkpoints:
        return {**result, "status": "needs_steps"}
    checkpoints = sorted(data.checkpoints, key=lambda item: item.step)
    if len({item.step for item in checkpoints}) != len(checkpoints):
        raise ValueError("同一检查点有多条记录，请确认要核对的值。")
    for item in checkpoints:
        values = item.model_dump(exclude_none=True, exclude={"step"})
        if not values or not values.keys() <= set(fields):
            raise ValueError("检查点字段与算法不匹配。")
        if item.step > len(steps):
            raise ValueError("检查点超出可复算流程，请核对步号。")
    for item in checkpoints:
        step = steps[item.step - 1]
        for field in fields:
            chosen = getattr(item, field)
            if chosen is not None and chosen != step[field]:
                return {**result, "status": "difference", "step": item.step, "field": field,
                        "chosen": chosen, "expected": step[field],
                        "event": step.get("action") or ("expand" if data.algorithm == "bfs" else None),
                        "vertex": step.get("vertex") or step.get("active")}
    return {**result, "status": "observed_match"}

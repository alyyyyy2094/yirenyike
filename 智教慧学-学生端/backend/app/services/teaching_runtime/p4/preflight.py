"""P4 确定性前置：栈序列与循环队列计数不交给模型自由选择。

不处理概念问题，也不根据关键词单独触发；必须同时有明确的操作序列。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.services.learning_example_algorithms import circular_queue_trace

_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_PUSH_SEQ = re.compile(
    r"(?:依次)?把\s*([A-Za-z](?:\s*[、,，和]\s*[A-Za-z])*)\s*(?:依次)?压(?:入|进)栈"
)
_POP_COUNT = re.compile(r"(?:连续)?出栈\s*([一二两三四五六七八九十\d]+)\s*次")
_EXPLICIT_PUSH = re.compile(r"push\s*[:：=]?\s*([A-Za-z])", re.I)
_EXPLICIT_POP = re.compile(r"(?<![A-Za-z])(pop|出栈|退栈)(?![A-Za-z])", re.I)


def _count(text: str) -> int | None:
    text = unicodedata.normalize("NFKC", text).strip()
    if text.isdigit():
        value = int(text)
    else:
        value = _NUM.get(text)
    return value if value and 1 <= value <= 10 else None


def stack_operations_from_message(message: str) -> list[str] | None:
    """返回 push/pop 序列；没有明确的入栈内容和出栈动作时返回 None。"""
    text = unicodedata.normalize("NFKC", message or "")
    if "栈" not in text and not _EXPLICIT_PUSH.search(text):
        return None

    # 显式 push:A / pop 写法；按出现顺序收集，遇到“出栈两次”再展开。
    explicit = []
    for match in re.finditer(r"push\s*[:：=]?\s*([A-Za-z])|(?<![A-Za-z])(pop|出栈|退栈)(?![A-Za-z])", text, re.I):
        if match.group(1):
            explicit.append(f"push:{match.group(1).upper()}")
        else:
            # 显式模式只展开单次出栈；“出栈两次”由下面的计数规则处理。
            explicit.append("pop")
    if not explicit and not _PUSH_SEQ.search(text):
        return None

    push_match = _PUSH_SEQ.search(text)
    if push_match:
        labels = re.findall(r"[A-Za-z]", push_match.group(1).upper())
        if len(labels) < 2:
            return None
        pop_match = _POP_COUNT.search(text)
        pop_count = _count(pop_match.group(1)) if pop_match else None
        if pop_count is None:
            # “然后出栈”“连续出栈”未写次数时按一次处理；没有出栈动作则不触发。
            pop_count = 1 if _EXPLICIT_POP.search(text) else None
        if not pop_count:
            return None
        return [f"push:{label}" for label in labels] + ["pop"] * pop_count

    # 只有显式 push/pop 时，要求至少一次入栈和一次出栈。
    if sum(1 for item in explicit if item.startswith("push:")) < 2 or "pop" not in explicit:
        return None
    return explicit


@dataclass(frozen=True)
class CircularQueueCheck:
    capacity: int
    operations: list[int | None]
    old_capacity: int | None = None
    checkpoint_step: int | None = None
    checkpoint: tuple[int, int, int] | None = None


def circular_queue_check_from_message(message: str) -> CircularQueueCheck | None:
    """识别“循环队列 + 容量 + 入队/出队序列”，返回确定性演算参数。

    只在题面同时给出容量和至少两个操作时触发；不处理只问概念或只给最终状态的题。
    """
    text = unicodedata.normalize("NFKC", message or "")
    if "循环队列" not in text:
        return None
    old_match = re.search(r"原来.*?容量\s*(?:是|=|为|：|:)?\s*(\d+)", text)
    new_match = re.search(r"更正.*?容量\s*(?:是|=|为|：|:)?\s*(\d+)", text)
    if "更正" in text and new_match:
        old_capacity = int(old_match.group(1)) if old_match else None
        capacity = int(new_match.group(1))
    else:
        match = re.search(r"容量\s*(?:是|=|为|：|:)?\s*(\d+)", text)
        if not match:
            return None
        old_capacity, capacity = None, int(match.group(1))
    if not 2 <= capacity <= 9 or (old_capacity is not None and not 2 <= old_capacity <= 9):
        return None

    # 只取“我记录/请核对”之前的操作段，避免把核对说明里的“出队”也算进去。
    segment = re.split(r"我记录|请核对|请检查", text, maxsplit=1)[0]
    operations: list[int | None] = []
    for match in re.finditer(r"入队\s*(\d+)|进队\s*(\d+)|出队", segment):
        if match.group(1) or match.group(2):
            operations.append(int(match.group(1) or match.group(2)))
        else:
            operations.append(None)
    if len(operations) < 2 or all(value is None for value in operations) or len(operations) > 12:
        return None

    checkpoint = None
    match = re.search(r"front\s*[=＝]\s*(\d+).*?rear\s*[=＝]\s*(\d+).*?count\s*[=＝]\s*(\d+)", text)
    if match:
        checkpoint = tuple(int(value) for value in match.groups())
    step_match = re.search(r"第\s*(\d+)\s*(?:个)?\s*(?:操作|步)", text)
    checkpoint_step = int(step_match.group(1)) if step_match else None
    if checkpoint and (checkpoint_step is None or not 1 <= checkpoint_step <= len(operations)):
        checkpoint = None
        checkpoint_step = None
    return CircularQueueCheck(
        capacity=capacity, operations=operations, old_capacity=old_capacity,
        checkpoint_step=checkpoint_step, checkpoint=checkpoint,
    )


@dataclass(frozen=True)
class ShortestPathCheck:
    weighted_edges: list[tuple[str, str, int]]
    start: str
    target: str | None = None
    directed: bool = False


_WEIGHTED_EDGE = re.compile(
    r"(?<![A-Za-z])([A-Z])\s*(?:-|–|—|→|->|=>|至|到)\s*([A-Z])\s*"
    r"(?:[（(:=：]\s*|权重\s*|权值\s*|权\s*)?(\d{1,2})(?!\d)\s*[)）]?"
)
_DRAW_INTENT = re.compile(r"画|图|演示|演算|过程")
_START_VERTEX = re.compile(
    r"(?:从|起点|源点)\s*(?:是|为|：|:)?\s*([A-Z])"
    r"(?=\s*(?:开始|出发|起|到|画|演示|[，,。；;、\s]|$))"
)
_TARGET_VERTEX = re.compile(r"(?:到|终点|目标)\s*(?:是|为|：|:)?\s*([A-Z])(?![A-Za-z])")


def shortest_path_check_from_message(message: str) -> ShortestPathCheck | None:
    """识别“带权图 + 起点 + 画图/演示”并返回 Dijkstra 参数。

    只有同时出现带权边、起点和绘图/演示意图才触发；不处理概念题或缺边表的请求。
    """
    text = unicodedata.normalize("NFKC", message or "")
    if not _DRAW_INTENT.search(text):
        return None
    if "最短路径" not in text and "dijkstra" not in text.lower() and "带权" not in text:
        return None
    directed = "有向" in text and "无向" not in text
    edges: list[tuple[str, str, int]] = []
    for match in _WEIGHTED_EDGE.finditer(text):
        source, target, weight = match.group(1), match.group(2), int(match.group(3))
        if source == target or not 1 <= weight <= 99:
            continue
        edges.append((source, target, weight))
    if not edges or len(edges) > 12:
        return None
    if not directed:
        seen: set[tuple[str, str]] = set()
        unique: list[tuple[str, str, int]] = []
        for source, target, weight in edges:
            key = tuple(sorted((source, target)))
            if key in seen:
                continue
            seen.add(key)
            unique.append((source, target, weight))
        edges = unique
    vertices = {vertex for source, target, _ in edges for vertex in (source, target)}
    if len(vertices) > 6:
        return None
    start_match = _START_VERTEX.search(text)
    if not start_match:
        return None
    start = start_match.group(1)
    if start not in vertices:
        return None
    target_match = _TARGET_VERTEX.search(text)
    target = target_match.group(1) if target_match else None
    if target not in vertices:
        target = None
    return ShortestPathCheck(weighted_edges=edges, start=start, target=target, directed=directed)


@dataclass(frozen=True)
class BfsDrawingCheck:
    edges: list[tuple[str, str]]
    start: str
    late_marking: bool = False


_BFS_EDGE = re.compile(
    r"(?<![A-Za-z])([A-Z])\s*(?:-|–|—|→|->)\s*([A-Z])(?![A-Za-z])(?!\s*[（(:：]?\s*\d)"
)


def bfs_drawing_check_from_message(message: str) -> BfsDrawingCheck | None:
    """识别“BFS/广度优先 + 无向边 + 起点 + 画图/演示”请求。"""
    text = unicodedata.normalize("NFKC", message or "")
    if not _DRAW_INTENT.search(text):
        return None
    if "bfs" not in text.lower() and "广度优先" not in text:
        return None
    edges: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in _BFS_EDGE.finditer(text):
        source, target = match.group(1), match.group(2)
        if source == target:
            continue
        key = tuple(sorted((source, target)))
        if key in seen:
            continue
        seen.add(key)
        edges.append((source, target))
    if not edges or len(edges) > 12:
        return None
    vertices = {vertex for edge in edges for vertex in edge}
    if len(vertices) > 6:
        return None
    start_match = _START_VERTEX.search(text)
    if not start_match or start_match.group(1) not in vertices:
        return None
    return BfsDrawingCheck(
        edges=edges, start=start_match.group(1),
        late_marking="不标记" in text and "出队" in text,
    )


@dataclass(frozen=True)
class GraphAlgorithmCheck:
    algorithm: str
    edges: list[tuple[str, str]] | None = None
    weighted_edges: list[tuple[str, str, int]] | None = None
    start: str | None = None
    directed: bool = True


_GRAPH_EDGE = re.compile(
    r"(?<![A-Za-z])([A-Z])\s*(?:-|–|—|→|->|=>|至|到)\s*([A-Z])(?![A-Za-z])"
)
def unweighted_critical_activities(message: str) -> tuple[list[list[str]], list[list[str | int]]]:
    """返回关键路径边表中待补时长的活动和已经给出的带权边。"""
    text = unicodedata.normalize("NFKC", message)
    weights = {(start, end): int(weight) for start, end, weight in _WEIGHTED_EDGE.findall(text)}
    edges = dict.fromkeys(_GRAPH_EDGE.findall(text))
    missing = [list(edge) for edge in edges if edge not in weights]
    return missing, [[*edge, weights[edge]] for edge in edges if edge in weights]


# (算法, 关键词, 是否需要带权边, 是否有向, 是否需要起点)；DFS 的有向由文本决定。
_GRAPH_ALGORITHMS = (
    ("critical_path", re.compile(r"关键路径|aoe", re.I), True, True, False),
    ("topological", re.compile(r"拓扑"), False, True, False),
    ("prim", re.compile(r"prim|普里姆|最小生成树", re.I), True, False, True),
    ("dfs", re.compile(r"dfs|深度优先", re.I), False, None, True),
)


def graph_algorithm_check_from_message(message: str) -> GraphAlgorithmCheck | None:
    """识别 DFS/Prim/拓扑/关键路径的绘图请求并返回确定性参数。

    必须同时出现算法名、边表和绘图/演示意图，避免把概念问答误判成演算。
    树和链表的结构不适合从口语稳定推断，仍由前端表单显式填写。
    """
    text = unicodedata.normalize("NFKC", message or "")
    if not _DRAW_INTENT.search(text):
        return None
    candidates = []
    for algorithm, pattern, weighted, directed, needs_start in _GRAPH_ALGORITHMS:
        match = pattern.search(text)
        if match:
            candidates.append((match.start(), algorithm, weighted, directed, needs_start))
    if not candidates:
        return None
    # 同时提到多个算法时，以最先出现的算法名为准，避免固定优先级误判。
    _, algorithm, weighted, directed, needs_start = min(candidates, key=lambda item: item[0])
    if directed is None:
        directed = "有向" in text and "无向" not in text

    edges: list[tuple[str, str]] = []
    weighted_edges: list[tuple[str, str, int]] = []
    seen: set[tuple[str, str]] = set()
    if weighted:
        for match in _WEIGHTED_EDGE.finditer(text):
            source, target, weight = match.group(1), match.group(2), int(match.group(3))
            if source == target or not 1 <= weight <= 99:
                continue
            key = (source, target) if directed else tuple(sorted((source, target)))
            if key in seen:
                continue
            seen.add(key)
            weighted_edges.append((source, target, weight))
        vertices = {vertex for source, target, _ in weighted_edges for vertex in (source, target)}
    else:
        for match in _GRAPH_EDGE.finditer(text):
            source, target = match.group(1), match.group(2)
            if source == target:
                continue
            key = (source, target) if directed else tuple(sorted((source, target)))
            if key in seen:
                continue
            seen.add(key)
            edges.append((source, target))
        vertices = {vertex for edge in edges for vertex in edge}

    if not vertices or len(vertices) > 6 or len(edges) + len(weighted_edges) > 12:
        return None

    start = None
    if needs_start:
        start_match = _START_VERTEX.search(text)
        if not start_match:
            return None
        start = start_match.group(1)
        if start not in vertices:
            return None

    return GraphAlgorithmCheck(
        algorithm=algorithm,
        edges=edges or None,
        weighted_edges=weighted_edges or None,
        start=start,
        directed=directed,
    )

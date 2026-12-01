"""算法规范登记表：把各专题的输入约定、观察字段和合法口径放在一处。

运行时仍复用各算法已有的确定性演算；本表只回答“这个专题按哪一版约定
核对、哪些观察字段可独立复算、哪些口径是合法替代”。它不产生判分、
不写掌握度，也不替代正式任务的证据规则。
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.answer_verify import kmp_next
from app.services.learning_example_algorithms import (
    bfs_trace,
    circular_queue_trace,
    spare_slot_queue_trace,
    zero_based_kmp_next,
)


@dataclass(frozen=True)
class AlgorithmConvention:
    key: str
    label: str
    section_uid: str
    version: str
    input_conventions: tuple[str, ...]
    observation_fields: tuple[str, ...]
    capacity_modes: tuple[str, ...] = ()
    index_bases: tuple[int, ...] = ()
    note: str = ""

    def describe(self) -> dict[str, object]:
        return {
            "key": self.key,
            "label": self.label,
            "section_uid": self.section_uid,
            "version": self.version,
            "input_conventions": list(self.input_conventions),
            "observation_fields": list(self.observation_fields),
            "capacity_modes": list(self.capacity_modes),
            "index_bases": list(self.index_bases),
            "note": self.note,
        }


CONVENTIONS: dict[str, AlgorithmConvention] = {
    "bfs": AlgorithmConvention(
        key="bfs",
        label="BFS",
        section_uid="section.6.3",
        version="bfs/1",
        input_conventions=("无向图", "起点", "逐点邻接顺序", "队列从队首到队尾"),
        observation_fields=("queue", "added", "visit_order", "next_vertex"),
        note="未指定邻点顺序时按标签升序；显式顺序随题面冻结。",
    ),
    "circular_queue": AlgorithmConvention(
        key="circular_queue",
        label="循环队列",
        section_uid="section.3.3",
        version="circular-queue/1",
        input_conventions=("数组长度", "front/rear 初值", "入队与出队序列", "空满口径"),
        observation_fields=("front", "rear", "count", "slots", "operation_status"),
        capacity_modes=("counter", "spare_slot"),
        note="计数器口径容量即元素上限；预留空位口径实际可用容量为数组长度减一。",
    ),
    "quick_partition": AlgorithmConvention(
        key="quick_partition",
        label="快速排序",
        section_uid="section.8.3",
        version="quick-partition/1",
        input_conventions=("数组", "枢轴下标或数值", "挖坑法", "下标从 0 开始"),
        observation_fields=("high_stop", "high_value", "left_fill", "pivot_index", "partition"),
        note="只核对教材挖坑法；Lomuto、Hoare 或下标从 1 开始需先澄清口径。",
    ),
    "kmp": AlgorithmConvention(
        key="kmp",
        label="KMP",
        section_uid="section.4.1",
        version="kmp/1",
        input_conventions=("模式串", "next 定义", "起算下标", "特殊初值"),
        observation_fields=("next", "first_mismatch", "fallback", "match_index"),
        index_bases=(1, 0),
        note="课程检查点用 1 起始且 next[1]=0；0 起始口径只用于演示与对照，不混入正式判分。",
    ),
}


def convention_for(method: str) -> AlgorithmConvention | None:
    key = "quick_partition" if method in {"quick_partition", "quicksort"} else method
    return CONVENTIONS.get(key)


def queue_steps(capacity: int, operations: list[int | str | None], *, mode: str = "counter") -> list[dict]:
    """按合法空满口径复算循环队列；两种口径都返回 front/rear/count/slots。"""
    convention = CONVENTIONS["circular_queue"]
    if mode not in convention.capacity_modes:
        raise ValueError(f"未知循环队列口径：{mode}")
    if mode == "spare_slot":
        return spare_slot_queue_trace(capacity, operations)
    return circular_queue_trace(capacity, operations)


def kmp_next_conventions(pattern: str) -> dict[str, list[int]]:
    """同一模式串在两种合法起算口径下的 next 数组。"""
    return {
        "textbook_1based": kmp_next(pattern),
        "zero_based": zero_based_kmp_next(pattern),
    }


def bfs_observation(edges: list[tuple[str, str]], start: str, *, vertex: str,
                    neighbor_order: dict[str, list[str]] | None = None,
                    field: str = "queue") -> tuple[str, ...]:
    """按冻结题面复算指定顶点扩展后的队列或新增入队节点。"""
    _, steps = bfs_trace(edges, start, neighbor_order=neighbor_order or {})
    for before, after in zip(steps, steps[1:]):
        if after.get("active") != vertex:
            continue
        if field == "added":
            return tuple(after["queue"][len(before["queue"]) - 1:])
        if field == "queue":
            return tuple(after["queue"])
    raise ValueError("这个顶点不在当前起点可达的演算中")

"""先修检查题选择：复用课程规则题库，只读、不计分、不写掌握度。

只把前置节点的名称映射到已有课程规则题主题；题目仍由
`course_checkpoints.select_question` 生成，并按曝光去重。完整题面与答案
只保存在服务端等待载荷中，不进入公开诊断输出。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.teaching_runtime.p4 import course_checkpoints

_TOPICS_FILE = Path(__file__).with_name("learning_prerequisite_probe_topics.json")

PROBE_TOPICS: dict[str, dict[str, str]] = {
    "图的遍历": {
        "topic_key": "section:6.3",
        "section_code": "6.3",
        "kind": "graph_traversal",
        "method": "",
        "question_hint": "给定一个小图，判断从指定起点出发的图的遍历序列。",
    },
    "图": {
        "topic_key": "section:6.1",
        "section_code": "6.1",
        "kind": "graph_basics",
        "method": "",
        "question_hint": "判断无向图的顶点度、边数或图的基本术语。",
    },
    "队列": {
        "topic_key": "section:3.3",
        "section_code": "3.3",
        "kind": "queue_fifo",
        "method": "",
        "question_hint": "判断队列入队、出队后的队首到队尾顺序。",
    },
    "先进先出": {
        "topic_key": "section:3.3",
        "section_code": "3.3",
        "kind": "queue_fifo",
        "method": "",
        "question_hint": "判断队列的先进先出顺序。",
    },
    "二叉树遍历": {
        "topic_key": "section:5.3",
        "section_code": "5.3",
        "kind": "tree_traversal",
        "method": "",
        "question_hint": "给定二叉树，判断指定遍历次序。",
    },
    "层序遍历": {
        "topic_key": "section:5.3",
        "section_code": "5.3",
        "kind": "tree_traversal",
        "method": "",
        "question_hint": "给定二叉树，判断层序遍历序列。",
    },
    # 2026-12-17 试点三场景补可用映射：只映射 select_question 真有题源的
    # section/topic；无独立题源的宽泛概念（分治/递归调用栈等）不硬编。
    "邻接矩阵": {
        "topic_key": "section:6.2",
        "section_code": "6.2",
        "kind": "graph_storage",
        "method": "",
        "question_hint": "给定图，判断邻接矩阵/邻接表的存储或非零元个数。",
    },
    "邻接表": {
        "topic_key": "section:6.2",
        "section_code": "6.2",
        "kind": "graph_storage",
        "method": "",
        "question_hint": "给定图，判断邻接矩阵/邻接表的存储或非零元个数。",
    },
    "访问标记数组": {
        "topic_key": "section:6.3",
        "section_code": "6.3",
        "kind": "graph_traversal",
        "method": "",
        "question_hint": "给定图与起点，判断访问标记下的遍历序列。",
    },
    "排序": {
        "topic_key": "section:8.1",
        "section_code": "8.1",
        "kind": "sorting_basics",
        "method": "",
        "question_hint": "判断排序算法的稳定性或复杂度基本概念。",
    },
    "交换排序": {
        "topic_key": "section:8.3",
        "section_code": "8.3",
        "kind": "exchange_sort",
        "method": "",
        "question_hint": "给定序列，判断交换排序（冒泡/快速）一趟后的结果。",
    },
    "快速排序": {
        "topic_key": "quick_partition",
        "section_code": "8.3",
        "kind": "quick_partition",
        "method": "quick_partition",
        "question_hint": "给定序列与枢轴，判断一趟快速排序划分结果。",
    },
    "枢轴": {
        "topic_key": "quick_partition",
        "section_code": "8.3",
        "kind": "quick_partition",
        "method": "quick_partition",
        "question_hint": "给定序列，判断枢轴归位与划分结果。",
    },
    "划分": {
        "topic_key": "quick_partition",
        "section_code": "8.3",
        "kind": "quick_partition",
        "method": "quick_partition",
        "question_hint": "给定序列，判断一趟划分后两侧元素与枢轴位置。",
    },
    "KMP算法": {
        "topic_key": "section:4.1",
        "section_code": "4.1",
        "kind": "kmp_next",
        "method": "kmp_next",
        "question_hint": "按教材口径推断 next 数组或失配后的跳转位置。",
    },
    "模式匹配": {
        "topic_key": "section:4.1",
        "section_code": "4.1",
        "kind": "pattern_match",
        "method": "",
        "question_hint": "判断朴素匹配或 KMP 的失配处理与复杂度。",
    },
    "串": {
        "topic_key": "section:4.1",
        "section_code": "4.1",
        "kind": "string_basics",
        "method": "",
        "question_hint": "判断串的模式匹配与 next 数组相关结论。",
    },
}


@lru_cache(maxsize=1)
def _generated_topics() -> dict[str, dict[str, str]]:
    """232 个完整知识点的只读探针映射；显式 PROBE_TOPICS 优先覆盖。"""
    data = json.loads(_TOPICS_FILE.read_text(encoding="utf-8"))
    return {
        str(name): dict(spec)
        for name, spec in (data.get("topics") or {}).items()
        if isinstance(spec, dict) and spec.get("topic_key")
    }


def descriptors() -> dict[str, dict[str, str]]:
    merged = {name: dict(spec) for name, spec in _generated_topics().items()}
    merged.update({name: dict(spec) for name, spec in PROBE_TOPICS.items()})
    return merged


def descriptor_for(name: str | None) -> dict[str, str] | None:
    key = str(name or "").strip()
    if key in PROBE_TOPICS:
        return dict(PROBE_TOPICS[key])
    spec = _generated_topics().get(key)
    return dict(spec) if spec else None


def _select_question(spec: dict[str, str], seen: set[str] | None) -> course_checkpoints.RuleQuestion | None:
    return course_checkpoints.select_question(
        spec["topic_key"], "", "probe", set(seen or ()), strict_form=False,
    )


def select_probe(
    name: str | None, *, seen: set[str] | None = None,
) -> course_checkpoints.RuleQuestion | None:
    spec = descriptor_for(name)
    if not spec:
        return None
    return _select_question(spec, seen)


async def available_probes(db, student: int, course_id: int) -> dict[str, dict[str, Any]]:
    """返回当前学生仍有未见题可用的前置节点描述；无题则不标 available。"""
    from app.services.learning_general_resources import exposed_rule_variants

    seen = await exposed_rule_variants(db, student, course_id)
    all_topics = descriptors()
    by_topic: dict[str, bool] = {}
    result: dict[str, dict[str, Any]] = {}
    for name, spec in all_topics.items():
        key = spec["topic_key"]
        if key not in by_topic:
            by_topic[key] = select_probe(name, seen=seen) is not None
        if by_topic[key]:
            result[name] = dict(spec)
    return result

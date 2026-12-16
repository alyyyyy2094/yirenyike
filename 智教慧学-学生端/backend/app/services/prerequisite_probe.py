"""先修检查题选择：复用课程规则题库，只读、不计分、不写掌握度。

只把前置节点的名称映射到已有课程规则题主题；题目仍由
`course_checkpoints.select_question` 生成，并按曝光去重。完整题面与答案
只保存在服务端等待载荷中，不进入公开诊断输出。
"""
from __future__ import annotations

from typing import Any

from app.services.teaching_runtime.p4 import course_checkpoints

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
}


def descriptors() -> dict[str, dict[str, str]]:
    return {name: dict(spec) for name, spec in PROBE_TOPICS.items()}


def descriptor_for(name: str | None) -> dict[str, str] | None:
    spec = PROBE_TOPICS.get(str(name or "").strip())
    return dict(spec) if spec else None


def select_probe(
    name: str | None, *, seen: set[str] | None = None,
) -> course_checkpoints.RuleQuestion | None:
    spec = PROBE_TOPICS.get(str(name or "").strip())
    if not spec:
        return None
    return course_checkpoints.select_question(
        spec["topic_key"], "", "probe", set(seen or ()), strict_form=False,
    )


async def available_probes(db, student: int, course_id: int) -> dict[str, dict[str, Any]]:
    """返回当前学生仍有未见题可用的前置节点描述；无题则不标 available。"""
    from app.services.learning_general_resources import exposed_rule_variants

    seen = await exposed_rule_variants(db, student, course_id)
    result: dict[str, dict[str, Any]] = {}
    for name, spec in PROBE_TOPICS.items():
        if select_probe(name, seen=seen) is not None:
            result[name] = dict(spec)
    return result

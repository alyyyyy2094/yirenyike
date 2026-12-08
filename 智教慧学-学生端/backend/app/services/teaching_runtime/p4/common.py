"""P4 运行时共享的正则边界；拆分模块后仍只保留一份定义。"""
from __future__ import annotations

import re
from typing import Any

from app.services.teaching_runtime.p4.preflight import (
    bfs_drawing_check_from_message,
    graph_algorithm_check_from_message,
    shortest_path_check_from_message,
)

_GENERIC_PRACTICE = re.compile(r"带我做|带我学|来一道|做一道|练一道|出.*题|给.*题")
_DATA_DECLARATION = re.compile(r"(?:数组|序列|容量|操作序列|目标值)\s*(?:是|为|[：:=]|\d)")
_DRAW_REQUEST = re.compile(r"画.{0,8}图|绘图|图示|有向图|带权图|AOE\s*网", re.I)
_QUICK_VARIANT = re.compile(r"双指针|交换法|哨兵划分|挖坑法|填坑法|\b(?:lomuto|hoare)\b|三路|three[ -]way", re.I)
_QUICK_PIVOT = re.compile(r"(?:枢轴|基准)(?:的)?下标\s*(?:为|是|=|：|:)?\s*(\d+)")
_QUICK_PIVOT_VALUE = re.compile(r"(?:枢轴|基准)(?:值)?\s*(?:为|是|=|：|:)\s*(-?\d+)")
_REUSE_GRAPH = re.compile(r"(?:同一批|同一组|同一张|同一个|刚才|上一步|原来|原先)(?:的|那张|那个|这些)?(?:图|边|例子|算例|数组)|(?:复用|沿用|原)(?:刚才的|原来的)?(?:图|边|例子|算例|数组)")
_ACTION_BOUNDARY = re.compile(r"[，,；;。！？\n]\s*(?=再|然后|接着|最后|随后)")
_HINT_ONLY = re.compile(
    r"(?:只|先|就)\s*(?:给|要)[^。！？]{0,8}提示|只\s*提示|不剧透|我先(?:回答|答)|我做你看|"
    r"别.{0,6}(?:告诉|给|展示).{0,5}(?:答案|完整步骤|完整解法)|"
    r"不要.{0,6}(?:完整|直接).{0,4}(?:答案|步骤|解法)"
)
_HINT_REQUEST = re.compile(
    r"(?:^|[，,。！？；\n])\s*(?:(?:请|能否|能|可以|先|只)\s*)*"
    r"(?:(?:给|来|要|想要|看)[^。！？]{0,12}提示|提示一下)"
)
_EXERCISE_CARD_REQUEST = re.compile(
    r"(?:出|给我|来|找|搜|查|选|换|想(?:做|练)|带我(?:做|练))[^，,。！？；]{0,24}(?:一道|一题)|出题|考我"
)
_EXERCISE_ONLINE = re.compile(r"网上|上网|在线|联网|外部|外站|站外|原站|原题|公开题")
_TOPIC_SWITCH = re.compile(r"^(?:那[就，, ]*)?(?:换成|换到|改练|改成|换个知识点)")
_PRACTICE_REQUEST = re.compile(r"考我|练习|预测|测验|测试|小测|我来答")
_AFTER_ANSWER = re.compile(
    r"(?:等我|我|等)?(?:答完|做完|回答后|作答后)[，、 ]*再?((?:讲|解释|说明)[^，,；;。！？\n]{0,160})"
)
_PLAN_WIDE_HINT = re.compile(
    r"(?:全程|全都|所有步骤|每一步|从头到尾)[^，,；;。！？]{0,12}(?:" + _HINT_ONLY.pattern + r")"
)
_DRAW_ACTION = re.compile(r"画[^，,。！？；]{0,18}图|绘图|图示|演示.{0,10}(?:拓扑|关键路径)|(?:拓扑|关键路径).{0,10}演示")


def legacy_wait_capability(wait_payload: dict[str, Any]) -> str:
    """旧等待没有能力字段时的兼容分类；新等待一律显式存储能力。"""
    stored = str(wait_payload.get("capability") or "").strip()
    if stored in {"practice", "demo"}:
        return stored
    prompt = str(wait_payload.get("prompt") or "")
    if re.search(r"练习|出题|作答|队列变化|访问顺序|下一次|判分", prompt):
        return "practice"
    if re.search(r"画|演示|演算|步骤", prompt):
        return "demo"
    return stored or "tutor"
_NEXT_PRACTICE = re.compile(
    r"(?:(?:这|那)(?:一)?道题(?:目)?(?:不太好|不合适|太难了?|太简单了?)[，,。！! ]+)?"
    r"(?:那[就，, ]*)?(?:能不能|能否|能|可以|请|麻烦)?\s*(?:帮我|给我)?\s*"
    r"(?:(?:再)?换(?:一?道(?:题|练习)?|个(?:题目?|练习)|一?题)|"
    r"(?:再来|随机(?:来|出)?)(?:一)?道(?:题|练习)?)"
    r"(?:吗|吧|呢)?[。！!？?]*"
)


def drawing_from_wait_prompt(prompt: str) -> dict[str, Any] | None:
    """等待问题里已经给出边表/起点时，同意后直接执行那张图。"""
    text = f"{prompt} 画图"
    bfs = bfs_drawing_check_from_message(text)
    if bfs:
        return {
            "algorithm": "bfs",
            "edges": [list(edge) for edge in bfs.edges],
            "start": bfs.start,
        }
    graph = graph_algorithm_check_from_message(text)
    if graph:
        arguments: dict[str, Any] = {"algorithm": graph.algorithm}
        if graph.weighted_edges is not None:
            arguments["weighted_edges"] = [list(edge) for edge in graph.weighted_edges]
        if graph.edges is not None:
            arguments["edges"] = [list(edge) for edge in graph.edges]
        if graph.start:
            arguments["start"] = graph.start
        if graph.algorithm == "dfs":
            arguments["directed"] = graph.directed
        return arguments
    shortest = shortest_path_check_from_message(text)
    if shortest:
        return {
            "algorithm": "shortest_path",
            "weighted_edges": [list(edge) for edge in shortest.weighted_edges],
            "start": shortest.start,
            "target_vertex": shortest.target,
            "path_method": "dijkstra",
            "directed": shortest.directed,
        }
    return None

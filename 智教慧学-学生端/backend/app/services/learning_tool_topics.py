"""对话工具共用的课程主题识别。方法名与已有判分规则的 ID 对齐。"""
from __future__ import annotations

import re
import unicodedata

from app.services.learning_goal_plan import METHODS, METHOD_SECTION

_SECTION = re.compile(r"(?<![\d.])[1-8]\.\d{1,2}(?![\d.])")
_ALGORITHMS = {
    "dijkstra": "shortest_path", "floyd": "shortest_path", "floyd_each": "shortest_path",
    "quick_sort": "quick_partition",
}
_METHOD_ALIASES = {"merge_sort": "merge_sort_full"}
_NAMES = (
    ("kruskal", r"\bkruskal\b|克鲁斯卡尔|克鲁斯喀尔"),
    ("trie", r"\btrie\b|字典树|前缀树|单词查找树"),
    ("bipartite", r"二分图|二部图|\bbipartite(?: graph)?\b"),
    ("binary_search", r"(?:二分|折半)(?:查找|搜索)|\bbinary[ -]search\b(?! tree)"),
    ("quick_partition", r"\bquick[ -]*sort\b|快排|快速排序"),
    ("merge_sort_full", r"\bmerge[ -]*sort\b|归并排序"),
    ("bfs", r"广搜|宽度优先|\bbreadth[ -]first (?:search|traversal)\b"),
    ("dfs", r"深搜|\bdepth[ -]first (?:search|traversal)\b"),
    ("critical_path", r"关键路径|\baoe\b"),
    ("topological", r"拓扑"),
    ("shortest_path", r"最短(?:路径|路)"),
    ("huffman", r"哈夫曼|霍夫曼|\b(?:huffman|wpl)\b|带权路径"),
    ("tree_traversal", r"二叉树.{0,8}遍历|先序|中序|后序|层次遍历"),
    ("circular_queue", r"循环队列"),
    ("stack", r"栈"),
    ("kmp", r"\bkmp\b"),
)
_DESCRIPTIONS = (
    ("kruskal", r"(?:边.{0,26}(?:从小到大|从轻到重|不成环|不构成环)|(?:最轻|最小权|权值最小).{0,18}边)"
                 r".{0,26}(?:不成环|不构成环|构成环就跳过|连在一起|生成树)|"
                 r"(?:边.{0,16}(?:从小到大|从轻到重)|(?:从小到大|从轻到重).{0,8}选边).{0,16}(?:跳过|不).*环"),
    ("quick_partition", r"(?:两[个端]?|双|左右)指针.{0,30}(?:交换|对换).{0,30}(?:枢轴|基准).{0,10}(?:归位|放回)"),
    ("kmp", r"(?:前后缀|前缀.{0,8}后缀).{0,24}(?:回退|回溯|失配).{0,12}(?:匹配|字符串)|"
            r"(?:匹配|失配).{0,24}(?:利用|按|用).{0,8}(?:前后缀|前缀.{0,8}后缀)"),
    ("bfs", r"(?:起点|从一个[点结顶]|图中|邻[点居]|直接相连).{0,44}"
            r"(?:逐层|一层(?:一层|层)|由近到远|分层).{0,18}(?:访问|找点|找|往外|向外|遍历|搜索)|"
            r"(?:从起点|从一个[点结顶]).{0,20}(?:逐层|一层一层).{0,18}(?:向外|往外)"),
)
_PUBLIC = {
    "bfs": "广度优先遍历", "dfs": "深度优先遍历", "kruskal": "Kruskal",
    "trie": "字典树", "bipartite": "二分图", "binary_search": "二分查找",
    "quick_partition": "快速排序", "kmp": "KMP", "stack": "栈",
}
_PATTERNS = tuple((method, re.compile(pattern, re.I)) for method, pattern in _NAMES)
_DESCRIPTIVE_PATTERNS = tuple((method, re.compile(pattern, re.I)) for method, pattern in _DESCRIPTIONS)
_METHOD_IDS = frozenset(METHOD_SECTION) | {method for method, _ in _PATTERNS} | set(_ALGORITHMS)


def method_id(value: str | None) -> str:
    value = _METHOD_ALIASES.get(value, value) if value else None
    return value if value in _METHOD_IDS else ""


def algorithm_id(method: str) -> str:
    return _ALGORITHMS.get(method, method)


def topic_from_message(message: str, goal: str = "", *, suggested_method: str | None = None) -> dict[str, str]:
    """显式方法优先。模型只可从已知方法中提供候选。"""
    text = unicodedata.normalize("NFKC", message)
    matches = [(match, method) for method, rule in (*METHODS.items(), *_PATTERNS)
               if (match := rule.search(text))]
    method = max(matches, key=lambda entry: (len(entry[0][0]), -entry[0].start()))[1] if matches else ""
    # “栈”嵌在 DFS 的回溯描述等句子里时，描述性线索更具体。
    if not method or method == "stack":
        for candidate, rule in _DESCRIPTIVE_PATTERNS:
            if candidate == "bfs" and re.search(r"二叉树|层序|层次遍历", text):
                continue
            if rule.search(text):
                method = candidate
                break
    section = _SECTION.search(text)
    method = method or method_id(suggested_method)
    if not method and section is None and goal:
        return topic_from_message(goal)
    return {"section_code": section[0] if section else "", "method": method,
            "algorithm": algorithm_id(method)}


def public_topic(message: str) -> str:
    return _PUBLIC.get(topic_from_message(message)["algorithm"], "")

"""识别已知的细目标缺口。小节规则只能证明它实际出题的动作。"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class FocusGap:
    section: str
    title: str
    pattern: re.Pattern[str]


METHOD_NAMES = {
    "bfs": "BFS 手推", "dfs": "DFS", "floyd": "Floyd 距离矩阵", "dijkstra": "Dijkstra",
    "doubly_insert": "双链表插入指针", "doubly_delete": "双链表删除指针",
    "doubly_links": "双链表插入和删除指针",
}
METHOD_CAPABILITIES = {
    "bfs": "section.6.3",
    "floyd": "section.6.5",
    "doubly_insert": "section.2.4",
    "doubly_delete": "section.2.4",
    "doubly_links": "section.2.4",
}
READING_ONLY_METHODS = frozenset({"dfs", "dijkstra"})
READABLE_METHODS = READING_ONLY_METHODS | {"floyd"}

_DOUBLY_INSERT = re.compile(r"插入|插个|插一个|插结点|插节点|新增")
_DOUBLY_DELETE = re.compile(r"删除|删掉|删去|删个|删一个|移除")
_DOUBLY_LINKS = re.compile(r"前驱|后继|指针|(?<![a-z])(?:prev|next)(?![a-z])", re.I)


def doubly_method(text: str) -> str:
    """插入、删除及联合目标对应三种不同的验收要求。"""
    insert, delete = bool(_DOUBLY_INSERT.search(text)), bool(_DOUBLY_DELETE.search(text))
    if insert and delete or not (insert or delete) and _DOUBLY_LINKS.search(text):
        return "doubly_links"
    return "doubly_insert" if insert else "doubly_delete" if delete else ""


# 基于现有小节规则的出题范围审查。仅标记缺口，不为未覆盖能力推断通过证据。
_GAPS = tuple(FocusGap(section, title, re.compile(pattern, re.I)) for section, title, pattern in (
    ("3.2", "括号匹配", r"括号(?:的)?匹配|括号(?:是否)?配对"),
    ("3.2", "表达式求值或数制转换", r"(?:表达式|后缀式)(?:的)?求值|数制转换"),
    ("5.2", "指定的二叉树编号", r"(?:二叉树|[结节]点|父亲|双亲|孩子).{0,20}编号|编号.{0,15}(?:[结节]点|二叉树)"),
    ("5.3", "指定的二叉树遍历顺序", r"(?:先序|前序|中序|后序|层次)(?:的)?遍历"),
    ("5.6", "生成哈夫曼编码或验证前缀码", r"哈夫曼编码|前缀(?:码|编码)"),
    ("6.4", "Prim 最小生成树", r"(?<![a-z])prim(?![a-z])|普里姆"),
    ("7.4", "指定的哈希冲突处理方法", r"链地址法|拉链法|二次探测|平方探测|双重散列|再散列"),
    ("8.2", "指定的插入排序方法", r"希尔排序|折半插入排序"),
    ("8.3", "快速排序划分", r"快速排序|快排"),
    ("8.4", "堆排序", r"堆排序"),
))

_NARROW = re.compile(r"(?:主要|重点|专门)(?:看|学|练|掌握|复习|是)|只(?:做|练|学)")
_MIXED = re.compile(r"空间复杂度|时间复杂度|稳定性|选型|算法比较")


def known_focus_gaps(text: str, *, broad: bool = False) -> list[FocusGap]:
    """用原话寻找明确方法；广范围中只把显式重点当成附加验收要求。"""
    if broad:
        matches = list(_NARROW.finditer(text))
        if not matches:
            return []
        text = text[matches[0].end():]
    text = text.replace("哈夫曼树与哈夫曼编码", "")
    return [gap for gap in _GAPS if gap.pattern.search(text)
            and not (gap.section == "8.3" and _MIXED.search(text))]


def focus_gap_message(gaps: list[FocusGap]) -> str:
    if not gaps:
        return ""
    names = "、".join(dict.fromkeys(gap.title for gap in gaps))
    return f"「{names}」暂无覆盖此目标的独立验证题，不能用小节通用题判通过。"

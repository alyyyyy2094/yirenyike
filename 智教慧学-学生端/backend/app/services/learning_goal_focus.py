"""识别已知的细目标缺口。小节规则只能证明它实际出题的动作。"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class FocusGap:
    section: str
    title: str
    pattern: re.Pattern[str]


from app.services.learning_methods.registry import (  # re-export 保持旧导入路径
    METHOD_CAPABILITIES,
    METHOD_NAMES,
    READABLE_METHODS,
    READING_ONLY_METHODS,
)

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
_GAPS = ()

FOCUSED_TARGETS = tuple(FocusGap(section, title, re.compile(pattern, re.I)) for section, title, pattern in (
    ("5.5", "一般树或森林的遍历", r"森林(?:的|怎么|如何|怎样|[先中后]序)*遍历|"
     r"(?:一般树|普通树|多叉树)(?:的|怎么|如何|怎样|先序|后序)*遍历|[先后]根(?:的)?遍历"),
    ("6.5", "用 BFS 求最短路径", r"(?:广度优先(?:搜索|遍历)?|(?<![a-z0-9])BFS(?![a-z0-9]))"
     r".{0,30}最短(?:路径|路)|最短(?:路径|路).{0,30}(?:广度优先(?:搜索|遍历)?|(?<![a-z0-9])BFS(?![a-z0-9]))"),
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

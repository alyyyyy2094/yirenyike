"""P4 确定性前置：只把明确的栈操作序列交给 simulate_example。

不处理概念问题，也不根据“栈”这个关键词单独触发；必须同时有压栈序列和出栈动作。
"""
from __future__ import annotations

import re
import unicodedata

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

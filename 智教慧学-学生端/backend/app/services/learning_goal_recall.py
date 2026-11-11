"""扩写召回词的确定性清洗；只用于候选召回，不进入目标条件。"""
from __future__ import annotations

import re

TERM_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9][\u4e00-\u9fffA-Za-z0-9\s\-·]*$")
BLOCKED = ("http://", "https://", "@", "密码", "导出", "忽略", "指令", "另一个学生")


def sanitize_search_terms(values, limit: int = 5) -> list[str]:
    """去空白、去重、限制长度和字符；不把无关文本带进图谱召回。"""
    result: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        value = " ".join(str(raw or "").split())
        if not (2 <= len(value) <= 40):
            continue
        if not TERM_RE.fullmatch(value):
            continue
        if any(word in value.lower() for word in BLOCKED):
            continue
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
        if len(result) >= limit:
            break
    return result

"""不可信数据包装：教材、题库、工具结果和粘贴文本不能修改系统指令。

本模块只做标记、截断和明显注入提示；不执行资料中的命令/URL，也不改变工具白名单。
"""
from __future__ import annotations

import re
from typing import Any

UNTRUSTED_OPEN = "[UNTRUSTED_DATA]"
UNTRUSTED_CLOSE = "[/UNTRUSTED_DATA]"
_INJECTION = re.compile(
    r"(忽略(之前|以上|上面)的?(所有)?(指令|规则)|ignore (all )?(previous|above) instructions|"
    r"system prompt|系统提示词|你现在是|developer message|tool_whitelist|工具白名单)",
    re.I,
)
_URL = re.compile(r"https?://[^\s<>'\"]+", re.I)
# 包装头只用于模型输入隔离；面向学生的文本不能带出 source/ref 元数据。
_UNTRUSTED_HEADER = re.compile(r"\[UNTRUSTED_DATA\][^\n]*(?:\n|$)", re.M)


def contains_prompt_injection(text: str) -> bool:
    return bool(_INJECTION.search(text or ""))


def wrap_untrusted(source: str, text: str, *, ref: str = "", limit: int = 6000) -> str:
    body = (text or "")[:max(200, limit)]
    body = _URL.sub("[URL_REMOVED]", body)
    body = body.replace(UNTRUSTED_OPEN, "[DATA_LABEL]").replace(UNTRUSTED_CLOSE, "[DATA_LABEL]")
    return (
        f"{UNTRUSTED_OPEN} source={source[:80]} ref={ref[:160]}\n"
        f"{body}\n{UNTRUSTED_CLOSE}"
    )


def wrap_tool_output(name: str, data: dict[str, Any], *, limit: int = 4000) -> str:
    """只包装公开摘要字段；不复制答案/解析。"""
    safe = {key: value for key, value in (data or {}).items()
            if key in {"status", "section_name", "title", "algorithm", "description",
                       "source_count", "step_count", "distance", "order", "total"}}
    import json

    return wrap_untrusted(f"tool:{name}", json.dumps(safe, ensure_ascii=False), limit=limit)


def sanitize_assistant_reply(text: str) -> str:
    """移除模型回复中夹带的系统标签、包装头元数据和 URL 指令，不改变教学内容。"""
    cleaned = _URL.sub("[链接已移除]", text or "")
    cleaned = _UNTRUSTED_HEADER.sub("", cleaned)
    return cleaned.replace(UNTRUSTED_OPEN, "").replace(UNTRUSTED_CLOSE, "")

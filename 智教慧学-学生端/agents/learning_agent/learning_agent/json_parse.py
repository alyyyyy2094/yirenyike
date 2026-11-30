"""模型 JSON 的唯一解析入口：去围栏、拒绝重复键、限制容量并保留原始错误。
"""
from __future__ import annotations

import json
from typing import Any

MAX_MODEL_JSON_CHARS = 1_000_000


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("模型 JSON 包含重复字段")
        result[key] = value
    return result


def parse_json_object(text: str, *, allow_fence: bool = True,
                      max_chars: int = MAX_MODEL_JSON_CHARS) -> dict[str, Any]:
    """把模型输出解析为单个 JSON 对象。

    只做格式层修复：允许 ```json 围栏和前后少量说明，不做字段修补。
    重复键、非对象根节点、超长内容一律失败，交给上层记录受限审计。
    """
    if not isinstance(text, str):
        raise ValueError("模型输出不是文本")
    if len(text) > max_chars:
        raise ValueError("模型输出超过容量限制")
    raw = text.strip()
    if not raw:
        raise ValueError("模型输出为空")
    if allow_fence and raw.startswith("```"):
        # 去掉首行围栏标记（``` 或 ```json），以及末尾围栏。
        first_break = raw.find("\n")
        raw = raw[first_break + 1:] if first_break >= 0 else ""
        if raw.rstrip().endswith("```"):
            raw = raw.rstrip()[:-3].rstrip()
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object)
    except json.JSONDecodeError:
        start = raw.find("{")
        if start < 0:
            raise ValueError("模型输出没有 JSON 对象") from None
        try:
            value, _ = json.JSONDecoder(object_pairs_hook=_unique_object).raw_decode(raw[start:])
        except (ValueError, RecursionError):
            raise ValueError("模型输出 JSON 无法解析") from None
    if not isinstance(value, dict):
        raise ValueError("模型输出根节点必须是 JSON 对象")
    return value

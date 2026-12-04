"""3.1 两个未锚定教材片段的共享决策与复核工具。

2026-11-08 决策：`document_chunks.id=63/64` 的内容与 3.1 教材一致但无法逐字
锚定当前 corpus；人工核对后作为“已复核补充片段”公开，不再要求逐字锚定。
只改 `is_public`，不改正文/向量/来源；内容哈希漂移时拒绝。
"""
from __future__ import annotations

import hashlib
import re

REVIEWED_SHARED_CHUNKS: dict[int, str] = {
    63: "c18ebe8d48bc9972",
    64: "b3aeae5aab4a3dfb",
}
REVIEWED_SHARED_CHUNK_IDS = frozenset(REVIEWED_SHARED_CHUNKS)


def chunk_content_hash(text: str | None) -> str:
    normalized = re.sub(r"\s+", "", str(text or ""))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def chunk_share_decision(row, registry: dict[int, str] | None = None) -> tuple[bool, str]:
    expected = (registry or REVIEWED_SHARED_CHUNKS).get(getattr(row, "id", None))
    if expected is None:
        return False, "not_in_allowlist"
    if getattr(row, "owner_id", None) is not None:
        return False, "not_shared_owner"
    metadata = getattr(row, "chunk_metadata", None) or {}
    chapter_path = str(metadata.get("chapter_path") or "")
    if "3.1 栈的定义与实现" not in chapter_path:
        return False, "outside_3_1"
    if chunk_content_hash(getattr(row, "chunk_text", "")) != expected:
        return False, "content_changed"
    if getattr(row, "is_public", False):
        return True, "already_public"
    return True, "eligible"

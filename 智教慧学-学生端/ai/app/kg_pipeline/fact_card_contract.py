"""知识图谱事实卡合同：分层、字段校验、引文验证与已有卡合并。

纯逻辑集中在本模块，供盘点、生成、写入与回读审计共用：
- 知识点类节点（full）写完整卡；章节/小节/别名/备注/外部类节点（light）写轻卡；
- 所有 evidence.quote 必须能在 ``document_chunks.chunk_text`` 逐字找到；
- 默认保留节点已有事实卡，只有显式 overwrite 才替换；
- 全部卡片固定 ``review_status="unreviewed"``，不宣称教师审校。
"""
from __future__ import annotations

from typing import Any, Iterable

from app.kg_pipeline.primary_section import is_canonical_chapter

CARD_TIERS = ("full", "light")
REVIEW_STATUS = "unreviewed"
SOURCE_KIND = "course_corpus"
SOURCE_NOTE = (
    "evidence 为项目讲义/基准语料逐字原文，不是带出版社、版次、页码的出版教材；"
    "conditions/steps/invariants/common_errors/exam_tips 中的通用扩展不都是讲义原句。"
)

LIGHT_ROLES = frozenset({"section", "note", "alias", "category", "external"})
FULL_ENTITY_TYPES = frozenset({
    "Concept", "Algorithm", "DataStructure", "Protocol", "Principle", "Technology",
})
LIST_FIELDS = ("conditions", "steps", "invariants", "common_errors", "exam_tips")
EMPTY_LIGHT_FIELDS = LIST_FIELDS
MAX_SUMMARY_FULL = 120
MAX_SUMMARY_LIGHT = 80
MAX_EVIDENCE = 3

FULL_REQUIRED = (
    "node", "chapter", "card_tier", "summary", "conditions", "complexity",
    "steps", "invariants", "common_errors", "exam_tips", "evidence",
    "source_kind", "source_note", "review_status",
)
LIGHT_REQUIRED = FULL_REQUIRED


def classify_card_tier(node: dict[str, Any]) -> tuple[str, str]:
    """按计划优先级返回 ``(tier, tier_reason)``。

    1. Chapter 或 section/note/alias/category/external 角色 → light；
    2. 无 node_role、chapter_kind 为 root/canonical 且名字像章 → light；
    3. Concept/Algorithm/DataStructure/Protocol/Principle/Technology → full；
    4. 其余（Term/未知）→ light，reason 标记 fallback。
    """
    ntype = str(node.get("type") or "").strip()
    role = str(node.get("node_role") or "").strip()
    if ntype == "Chapter":
        return "light", "type=Chapter"
    if role in LIGHT_ROLES:
        return "light", f"node_role={role}"
    if not role:
        chapter_kind = str(node.get("chapter_kind") or "").strip()
        name = str(node.get("name") or node.get("id") or "")
        if chapter_kind in {"root", "canonical"} and is_canonical_chapter(name):
            return "light", f"chapter_kind={chapter_kind}+canonical_name"
    if ntype in FULL_ENTITY_TYPES:
        return "full", f"type={ntype}"
    return "light", f"fallback_type={ntype or 'unknown'}"


def resolve_card_tier(card: dict[str, Any], node: dict[str, Any] | None = None) -> str:
    """读取卡片 tier；旧卡缺 ``card_tier`` 时按节点规则或 full 兼容。"""
    tier = card.get("card_tier") if isinstance(card, dict) else None
    if tier in CARD_TIERS:
        return str(tier)
    if node is not None:
        return classify_card_tier(node)[0]
    return "full"


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_string_list(value: Any, *, allow_empty: bool = True) -> bool:
    if not isinstance(value, list):
        return False
    if not allow_empty and not value:
        return False
    return all(_is_non_empty_str(item) for item in value)


def _validate_complexity(value: Any, errors: list[str], *, tier: str) -> None:
    if not isinstance(value, dict):
        errors.append("complexity 必须是对象")
        return
    if tier == "light":
        if value:
            errors.append("轻卡 complexity 必须为空对象")
        return
    if not value:
        return
    extra = set(value) - {"time", "space"}
    if extra:
        errors.append(f"complexity 含未知字段: {sorted(extra)}")
    for key in ("time", "space"):
        if key not in value:
            errors.append(f"complexity 缺少 {key}")
        elif not _is_non_empty_str(value.get(key)):
            errors.append(f"complexity.{key} 必须是非空字符串")


def _validate_evidence_shape(value: Any, errors: list[str]) -> None:
    if not isinstance(value, list):
        errors.append("evidence 必须是数组")
        return
    if not 1 <= len(value) <= MAX_EVIDENCE:
        errors.append(f"evidence 数量必须为 1～{MAX_EVIDENCE}")
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            errors.append(f"evidence[{index}] 必须是对象")
            continue
        chunk_id = item.get("chunk_id")
        if isinstance(chunk_id, bool) or not isinstance(chunk_id, int):
            errors.append(f"evidence[{index}].chunk_id 必须是整数")
        if not _is_non_empty_str(item.get("quote")):
            errors.append(f"evidence[{index}].quote 必须是非空字符串")
        span = item.get("span")
        if span is not None:
            valid_span = (
                isinstance(span, (list, tuple))
                and len(span) == 2
                and all(isinstance(part, int) and not isinstance(part, bool) for part in span)
                and span[0] >= 0
                and span[1] >= span[0]
            )
            if not valid_span:
                errors.append(f"evidence[{index}].span 必须是 [start, end] 且 start<=end")
        chapter_path = item.get("chapter_path")
        if chapter_path is not None and not isinstance(chapter_path, str):
            errors.append(f"evidence[{index}].chapter_path 必须是字符串")


def validate_card_shape(card: dict[str, Any], *, tier: str) -> list[str]:
    """返回卡片的形状错误列表；空列表表示通过。"""
    errors: list[str] = []
    if tier not in CARD_TIERS:
        return [f"未知 card_tier: {tier}"]
    if not isinstance(card, dict):
        return ["card 必须是对象"]
    required = FULL_REQUIRED if tier == "full" else LIGHT_REQUIRED
    for field in required:
        if field not in card:
            errors.append(f"缺少字段: {field}")
    if errors:
        return errors

    if not _is_non_empty_str(card.get("node")):
        errors.append("node 必须是非空字符串")
    if not _is_non_empty_str(card.get("chapter")):
        errors.append("chapter 必须是非空字符串")
    if card.get("card_tier") != tier:
        errors.append(f"card_tier 必须为 {tier}")

    summary = card.get("summary")
    if not _is_non_empty_str(summary):
        errors.append("summary 必须是非空字符串")
    else:
        limit = MAX_SUMMARY_FULL if tier == "full" else MAX_SUMMARY_LIGHT
        if len(str(summary).strip()) > limit:
            errors.append(f"summary 超过 {limit} 字")

    for field in LIST_FIELDS:
        value = card.get(field)
        if not _is_string_list(value):
            errors.append(f"{field} 必须是字符串数组")
        elif tier == "light" and value != []:
            errors.append(f"轻卡 {field} 必须为空数组")

    _validate_complexity(card.get("complexity"), errors, tier=tier)
    _validate_evidence_shape(card.get("evidence"), errors)

    if card.get("source_kind") != SOURCE_KIND:
        errors.append(f"source_kind 必须为 {SOURCE_KIND}")
    if card.get("source_note") != SOURCE_NOTE:
        errors.append("source_note 必须为固定口径说明")
    if card.get("review_status") != REVIEW_STATUS:
        errors.append(f"review_status 必须为 {REVIEW_STATUS}")
    return errors


def validate_evidence(cur, card: dict[str, Any]) -> list[dict[str, Any]]:
    """在 ``document_chunks`` 中逐字验证引文并重新计算 span/chapter_path。

    失败抛出 ``ValueError``；成功返回规范化后的 evidence 列表。
    """
    node = str(card.get("node") or "")
    evidence = card.get("evidence")
    if not isinstance(evidence, list) or not 1 <= len(evidence) <= MAX_EVIDENCE:
        raise ValueError(f"{node}: evidence 必须为 1～{MAX_EVIDENCE} 项")
    enriched: list[dict[str, Any]] = []
    for item in evidence:
        if not isinstance(item, dict):
            raise ValueError(f"{node}: evidence 项必须是对象")
        chunk_id = item.get("chunk_id")
        quote = item.get("quote")
        if isinstance(chunk_id, bool) or not isinstance(chunk_id, int):
            raise ValueError(f"{node}: evidence 缺少合法的 chunk_id")
        if not isinstance(quote, str) or not quote:
            raise ValueError(f"{node}: evidence 缺少 quote")
        cur.execute(
            "SELECT chunk_text, metadata->>'chapter_path' FROM document_chunks WHERE id = %s",
            (chunk_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(f"{node}: chunk {chunk_id} 不存在")
        chunk_text = row[0]
        chapter_path = row[1] if len(row) > 1 else ""
        if not isinstance(chunk_text, str):
            raise ValueError(f"{node}: chunk {chunk_id} 文本不可读")
        start = chunk_text.find(quote)
        if start < 0:
            raise ValueError(f"{node}: chunk {chunk_id} 中找不到逐字引文")
        enriched.append({
            "chunk_id": chunk_id,
            "quote": quote,
            "span": [start, start + len(quote)],
            "chapter_path": str(chapter_path or ""),
        })
    return enriched


def merge_node_cards(
    existing: Iterable[dict[str, Any]] | None,
    incoming: Iterable[dict[str, Any]] | None,
    *,
    overwrite: bool,
) -> list[dict[str, Any]]:
    """默认保留已有卡，仅在空时补入新卡；``overwrite=True`` 才替换。"""
    existing_list = [dict(item) for item in (existing or []) if isinstance(item, dict)]
    incoming_list = [dict(item) for item in (incoming or []) if isinstance(item, dict)]
    if overwrite:
        return incoming_list
    if existing_list:
        return existing_list
    return incoming_list

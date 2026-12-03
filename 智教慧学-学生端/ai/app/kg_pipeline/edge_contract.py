"""图谱边合同 v2 的字段默认值与稳定 UID。

字段：
- ``edge_uid``：关系级稳定 UID（同一图、同端点、同关系名恒定）；
- ``source_chunk_id`` / ``evidence_text`` / ``evidence_span``：出处与原文证据；
- ``confidence`` / ``review_status``：置信度与复核状态；
- ``layer`` / ``relation_version``：关系层与合同版本。

分层口径（2026-12-01 起，v2）：

- ``backbone``：章节骨架与主题组成（包含/属于/组成部分），程序派生；
- ``fact``：有教材原文证据且已复核的语义/先修边；
- ``pedagogy``：教学判断、类比或尚未找到逐字证据的语义/先修边；
- ``personal`` / ``learner``：个人资料与学习者证据，不写入共享 base 图。

存量图由 ``scripts/archive/backfill_edge_contract.py`` 回填，旧图分层由
``scripts/archive/migrate_edge_layers.py`` 一次性迁移；新图在
``GraphBuilder``/``AgeStorage`` 写入时补齐。没有证据的语义边保留
``pedagogy + draft``，不因“字段存在”被当成已审，也不能当硬约束。
"""

from __future__ import annotations

import uuid
from typing import Any

LAYER_BY_RELATION = {
    "包含": "backbone",
    "属于": "backbone",
    "组成部分": "backbone",
    "依赖": "pedagogy",
    "前提": "pedagogy",
    "使用": "pedagogy",
    "实现": "pedagogy",
    "应用": "pedagogy",
    "基于": "pedagogy",
}

TRUSTED_REVIEW_STATUSES = frozenset({"reviewed", "approved"})
CONTRACT_VERSION = "2"


def layer_for(
    relation: str | None,
    *,
    evidence: str | None = None,
    review_status: str | None = None,
) -> str:
    """返回关系层；语义/先修边只有“证据 + 已复核”才升为 fact。

    ``backbone`` 由结构关系唯一决定；语义/先修边默认落 ``pedagogy``，
    避免把模型抽取或课程规则直接冒充教材事实。
    """
    base = LAYER_BY_RELATION.get((relation or "").strip(), "unknown")
    if base != "pedagogy":
        return base
    if str(evidence or "").strip() and str(review_status or "").strip() in TRUSTED_REVIEW_STATUSES:
        return "fact"
    return "pedagogy"


def make_edge_uid(graph_name: str, source: str, target: str, relation: str) -> str:
    """关系级稳定 UID：同图同端点同关系重复构建保持同一身份。"""
    key = f"kg:{graph_name or 'default'}|{source}|{target}|{relation}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def contract_fields(
    *,
    graph_name: str,
    source: str,
    target: str,
    relation: str,
    source_chunk_index: int | None = None,
    source_chunk_id: str | None = None,
    evidence_text: str | None = None,
    evidence_span: str | None = None,
    confidence: str | None = None,
    review_status: str | None = None,
    layer: str | None = None,
    relation_version: str | None = None,
    edge_uid: str | None = None,
) -> dict[str, str]:
    chunk_value = source_chunk_id
    if not chunk_value and source_chunk_index is not None:
        chunk_value = str(source_chunk_index)
    evidence_value = (evidence_text or "").strip()
    # 结构边由标题链/规则生成，默认高置信；语义/先修边没有被复核的证据时
    # 只能落 pedagogy，不能自动升 fact。
    base_layer = layer_for(relation)
    default_review = "derived" if base_layer == "backbone" else "draft"
    review_value = (review_status or default_review).strip()
    layer_value = layer or layer_for(
        relation,
        evidence=evidence_value or chunk_value,
        review_status=review_value,
    )
    default_confidence = "high" if layer_value == "backbone" else (
        "medium" if layer_value == "fact" else "unknown"
    )
    return {
        "edge_uid": edge_uid or make_edge_uid(graph_name, source, target, relation),
        "source_chunk_id": (chunk_value or "").strip(),
        "evidence_text": evidence_value,
        "evidence_span": (evidence_span or "").strip(),
        "confidence": (confidence or default_confidence).strip(),
        "review_status": review_value,
        "layer": layer_value,
        "relation_version": (relation_version or CONTRACT_VERSION).strip(),
    }


def contract_for_kgedge(edge: Any, graph_name: str) -> dict[str, str]:
    """从抽取层 ``KGEdge`` 生成合同字段（兼容旧模型缺字段）。"""
    return contract_fields(
        graph_name=graph_name,
        source=str(getattr(edge, "source_node_id", "")),
        target=str(getattr(edge, "target_node_id", "")),
        relation=str(getattr(edge, "relationship_name", "")),
        source_chunk_index=getattr(edge, "source_chunk_index", None),
        source_chunk_id=getattr(edge, "source_chunk_id", None),
        evidence_text=getattr(edge, "evidence_text", None),
        evidence_span=getattr(edge, "evidence_span", None),
        confidence=getattr(edge, "confidence", None),
        review_status=getattr(edge, "review_status", None),
        layer=getattr(edge, "layer", None),
        relation_version=getattr(edge, "relation_version", None),
        edge_uid=getattr(edge, "edge_uid", None),
    )


def contract_for_attrs(
    attrs: dict[str, Any],
    *,
    graph_name: str,
    source: str,
    target: str,
    relation: str,
) -> dict[str, str]:
    """从内存边属性/AGE 边属性补齐合同字段。"""
    return contract_fields(
        graph_name=graph_name,
        source=source,
        target=target,
        relation=relation,
        source_chunk_index=attrs.get("source_chunk_index"),
        source_chunk_id=attrs.get("source_chunk_id"),
        evidence_text=attrs.get("evidence_text"),
        evidence_span=attrs.get("evidence_span"),
        confidence=attrs.get("confidence"),
        review_status=attrs.get("review_status"),
        layer=attrs.get("layer"),
        relation_version=attrs.get("relation_version"),
        edge_uid=attrs.get("edge_uid"),
    )

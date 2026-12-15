"""后端唯一的图谱关系判定口径，镜像 AI 建图合同。

口径来源：`ai/app/kg_pipeline/relation_specs.py`。backend 与 ai 是两个独立
服务、独立包和 venv，不能跨服务 import，因此这里只镜像三个纯函数：

- ``evidence_of``：读取边上的逐字证据；
- ``edge_layer_of``：显式 ``layer`` 优先，旧图缺失时按“关系 + 证据 + 复核”现算；
- ``is_trusted_prerequisite_edge``：判断一条边能否作为硬先修。

改本文件的判定时必须同步 `relation_specs.py`，禁止在别的后端文件另写一套。
本模块不连数据库、不写图、不做名字归一化。
"""
from __future__ import annotations

from typing import Any

PREREQ_RELATIONS = frozenset({"依赖", "前提"})
# 软先修：算法/方法 → 它用到的结构或原理（方向与硬先修相反）。
# 只用于先修诊断候选，不改硬先修合同、解锁和关系审计。
SOFT_PREREQUISITE_RELATIONS = frozenset({"使用", "基于"})
TRUSTED_REVIEW_STATUSES = frozenset({"reviewed", "approved"})
TRUSTED_CONFIDENCE = frozenset({"high", "medium"})

FACT_LAYER = "fact"
PEDAGOGY_LAYER = "pedagogy"
BACKBONE_LAYER = "backbone"
UNKNOWN_LAYER = "unknown"

BACKBONE_RELATIONS = frozenset({"包含", "属于", "组成部分"})
SEMANTIC_RELATIONS = frozenset({"依赖", "前提", "使用", "实现", "应用", "基于"})


def _text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return " ".join(str(item) for item in value if item not in (None, ""))
    if isinstance(value, dict):
        return " ".join(str(item) for item in value.values() if item not in (None, ""))
    return str(value).strip()


def evidence_of(edge: dict[str, Any]) -> str:
    """返回边上的第一条证据文本；没有证据返回空串。

    允许 ``evidence_text``、``evidence``、``source_chunk_id`` 任一存在；
    与 AI ``relation_specs.evidence_of`` 保持一致。
    """
    for key in ("evidence_text", "evidence", "source_chunk_id"):
        value = (edge or {}).get(key)
        if value in (None, "", [], {}):
            continue
        text = _text(value)
        if text:
            return text
    return ""


def review_status_of(edge: dict[str, Any]) -> str:
    return str((edge or {}).get("review_status") or "").strip()


def confidence_of(edge: dict[str, Any]) -> str:
    return str((edge or {}).get("confidence") or "").strip()


def edge_layer_of(edge: dict[str, Any]) -> str:
    """返回边的关系层；旧图缺 ``layer`` 时按合同现算。

    与 AI ``relation_specs.edge_layer_of`` 对齐：显式层优先；语义/先修边只有
    “有证据 + 已复核”才升为 ``fact``，否则保留 ``pedagogy``。
    """
    edge = edge or {}
    explicit = str(edge.get("layer") or "").strip()
    if explicit:
        return explicit
    relation = str(edge.get("relationship_name") or "").strip()
    if relation in BACKBONE_RELATIONS:
        return BACKBONE_LAYER
    if relation in SEMANTIC_RELATIONS:
        trusted = bool(evidence_of(edge)) and review_status_of(edge) in TRUSTED_REVIEW_STATUSES
        return FACT_LAYER if trusted else PEDAGOGY_LAYER
    return UNKNOWN_LAYER


def is_trusted_prerequisite_edge(edge: dict[str, Any]) -> bool:
    """先修边是否可作为硬约束：关系正确、已复核、有出处、非低置信。

    显式标成 ``pedagogy`` 的边不能因为“有证据字段”就被当成事实；只有
    ``fact`` 层（或旧图缺层但满足证据 + 复核）才可通过门禁。
    """
    edge = edge or {}
    relation = str(edge.get("relationship_name") or "").strip()
    if relation not in PREREQ_RELATIONS:
        return False
    source = str(edge.get("source") or "")
    target = str(edge.get("target") or "")
    if source == target:
        return False
    if edge_layer_of(edge) != FACT_LAYER:
        return False
    if review_status_of(edge) not in TRUSTED_REVIEW_STATUSES:
        return False
    if not evidence_of(edge):
        return False
    confidence = confidence_of(edge)
    return not confidence or confidence in TRUSTED_CONFIDENCE


def is_soft_prerequisite_edge(edge: dict[str, Any]) -> bool:
    """使用/基于型软先修：source 是依赖方，target 是前置。

    与硬先修 ``依赖/前提``（source 是先修，target 是依赖方）方向相反。
    只在 fact 层、已复核、有证据、非低置信时成立；不改变硬先修合同。
    """
    edge = edge or {}
    relation = str(edge.get("relationship_name") or "").strip()
    if relation not in SOFT_PREREQUISITE_RELATIONS:
        return False
    source = str(edge.get("source") or "")
    target = str(edge.get("target") or "")
    if source == target:
        return False
    if edge_layer_of(edge) != FACT_LAYER:
        return False
    if review_status_of(edge) not in TRUSTED_REVIEW_STATUSES:
        return False
    if not evidence_of(edge):
        return False
    confidence = confidence_of(edge)
    return not confidence or confidence in TRUSTED_CONFIDENCE


def prerequisite_endpoints(edge: dict[str, Any]) -> tuple[str, str, str] | None:
    """返回 (依赖方 id, 前置 id, strength)。

    - 硬先修 ``依赖/前提``：source 是先修，target 是依赖方，strength="hard"；
    - 软先修 ``使用/基于``：source 是依赖方，target 是前置，strength="soft"。
    """
    edge = edge or {}
    source = str(edge.get("source") or "")
    target = str(edge.get("target") or "")
    if is_trusted_prerequisite_edge(edge):
        return target, source, "hard"
    if is_soft_prerequisite_edge(edge):
        return source, target, "soft"
    return None

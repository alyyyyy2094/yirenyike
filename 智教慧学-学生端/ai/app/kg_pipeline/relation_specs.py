"""图谱关系级合同：domain/range、方向、可逆性、能否当先修、证据要求。

本模块是关系语义的唯一校验口径，但**不另起词表**：

- 先修关系集合仍取自 :mod:`app.kg_pipeline.dependency_audit` 的 ``PREREQ_RELATIONS``；
- 关系层仍取自 :mod:`app.kg_pipeline.edge_contract` 的 ``layer_for``；
- 名字归一化仍由 ``pruning.normalize_name`` 负责，本模块不碰名字挂接。

校验器只读：不连数据库、不写图。建图流水线和离线审计共用同一实现，
避免脚本与流水线出现第二套判定。

边界（与修复计划一致）：

- ``包含`` 只表示“章/节包含子章或知识点”，不再兼任归属；
- ``属于/包含/组成部分`` 不得当先修；
- ``使用/实现/应用/基于`` 不自动当先修；
- 语义边必须有证据；先修边还必须有 ``reviewed`` 复核状态，``draft``
  只能进待审队列，不得用于自动解锁或诊断结论。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS
from app.kg_pipeline.edge_contract import layer_for
from app.kg_pipeline.edge_relations import expand_edges

SPEC_VERSION = "1"
CHAPTER = "Chapter"
TRUSTED_REVIEW_STATUSES = frozenset({"reviewed", "approved"})
TRUSTED_CONFIDENCE = frozenset({"high", "medium"})
CORE_CONTRACT_FIELDS = (
    "edge_uid",
    "confidence",
    "review_status",
    "layer",
    "relation_version",
)
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class RelationSpec:
    """一条关系的结构约束；所有字段都是只读判定，不写图。"""

    name: str
    layer: str
    direction: str
    domain: frozenset[str] | None = None       # None = 不限节点类型
    range: frozenset[str] | None = None        # None = 不限节点类型
    source_not_chapter: bool = False
    target_not_chapter: bool = False
    reversible: bool = False
    can_be_prerequisite: bool = False
    requires_evidence: bool = False


def _spec(name: str, direction: str, **kwargs: Any) -> RelationSpec:
    return RelationSpec(name=name, layer=layer_for(name), direction=direction, **kwargs)


RELATION_SPECS: dict[str, RelationSpec] = {
    "包含": _spec(
        "包含",
        "章/节 → 子章或知识点；也可表示主题组成（宽 → 窄），不兼任章节归属",
    ),
    "属于": _spec(
        "属于",
        "概念 → 分类/上位概念",
        source_not_chapter=True,
        target_not_chapter=True,
    ),
    "组成部分": _spec(
        "组成部分",
        "部分 → 整体",
        source_not_chapter=True,
        target_not_chapter=True,
    ),
    "依赖": _spec(
        "依赖",
        "先修 → 依赖方",
        source_not_chapter=True,
        target_not_chapter=True,
        can_be_prerequisite=True,
        requires_evidence=True,
    ),
    "前提": _spec(
        "前提",
        "先修 → 依赖方",
        source_not_chapter=True,
        target_not_chapter=True,
        can_be_prerequisite=True,
        requires_evidence=True,
    ),
    "使用": _spec(
        "使用",
        "方法/算法 → 被使用的结构或操作",
        source_not_chapter=True,
        target_not_chapter=True,
        requires_evidence=True,
    ),
    "实现": _spec(
        "实现",
        "实现者 → 被实现的概念/结构",
        source_not_chapter=True,
        target_not_chapter=True,
        requires_evidence=True,
    ),
    "应用": _spec(
        "应用",
        "方法 → 问题/场景",
        source_not_chapter=True,
        target_not_chapter=True,
        requires_evidence=True,
    ),
    "基于": _spec(
        "基于",
        "依赖方 → 基础/原理",
        source_not_chapter=True,
        target_not_chapter=True,
        requires_evidence=True,
    ),
}


def spec_for(relation: str | None) -> RelationSpec | None:
    return RELATION_SPECS.get(str(relation or "").strip())


def evidence_of(edge: dict[str, Any]) -> str:
    """返回边上的第一条证据文本；没有证据返回空串。

    允许 ``evidence_text``、``evidence``、``source_chunk_id`` 任一存在；
    ``evidence`` 可能是字符串或列表/字典，统一做布尔与文本判断。
    """
    for key in ("evidence_text", "evidence", "source_chunk_id"):
        value = edge.get(key)
        if value in (None, "", [], {}):
            continue
        if isinstance(value, str):
            text = value.strip()
        elif isinstance(value, (list, tuple)):
            text = " ".join(str(item) for item in value if item not in (None, ""))
        elif isinstance(value, dict):
            text = " ".join(str(item) for item in value.values() if item not in (None, ""))
        else:
            text = str(value).strip()
        if text:
            return text
    return ""


def review_status_of(edge: dict[str, Any]) -> str:
    return str(edge.get("review_status") or "").strip()


def is_trusted_prerequisite_edge(edge: dict[str, Any]) -> bool:
    """先修边是否可作为硬约束：关系正确、已复核、有出处、置信不为低/未知。"""
    relation = str(edge.get("relationship_name") or "").strip()
    if relation not in PREREQ_RELATIONS:
        return False
    if str(edge.get("source") or "") == str(edge.get("target") or ""):
        return False
    if review_status_of(edge) not in TRUSTED_REVIEW_STATUSES:
        return False
    if not evidence_of(edge):
        return False
    confidence = str(edge.get("confidence") or "").strip()
    if confidence and confidence not in TRUSTED_CONFIDENCE:
        return False
    return True


def _node_type(node_map: dict[str, dict[str, Any]], node_id: str) -> str:
    return str(node_map.get(node_id, {}).get("type") or "")


def _node_name(node_map: dict[str, dict[str, Any]], node_id: str) -> str:
    return str(node_map.get(node_id, {}).get("name") or node_id)


def _violation(
    edge: dict[str, Any],
    node_map: dict[str, dict[str, Any]],
    code: str,
    severity: str,
    message: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "relation": edge.get("relationship_name") or "",
        "source": edge.get("source") or "",
        "target": edge.get("target") or "",
        "source_name": _node_name(node_map, str(edge.get("source") or "")),
        "target_name": _node_name(node_map, str(edge.get("target") or "")),
        "message": message,
    }


def validate_relation_edge(
    edge: dict[str, Any],
    node_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """校验单条已展开关系，返回违规列表（空列表表示通过）。"""
    relation = str(edge.get("relationship_name") or "").strip()
    source = str(edge.get("source") or "")
    target = str(edge.get("target") or "")
    spec = spec_for(relation)
    issues: list[dict[str, Any]] = []

    if spec is None:
        issues.append(_violation(edge, node_map, "unknown_relation", "medium",
                                 f"关系“{relation or '(空)'}”没有关系合同"))
        return issues

    if source not in node_map or target not in node_map:
        issues.append(_violation(edge, node_map, "missing_endpoint", "high",
                                 "边的端点不在节点集中"))
        return issues
    if source == target:
        issues.append(_violation(edge, node_map, "self_loop", "high",
                                 "关系边指向自身"))

    source_type = _node_type(node_map, source)
    target_type = _node_type(node_map, target)
    if spec.domain is not None and source_type not in spec.domain:
        issues.append(_violation(
            edge, node_map, "domain_mismatch", "high",
            f"{spec.name} 的起点类型应为 {sorted(spec.domain)}，实际为 {source_type}",
        ))
    if spec.range is not None and target_type not in spec.range:
        issues.append(_violation(
            edge, node_map, "range_mismatch", "high",
            f"{spec.name} 的终点类型应为 {sorted(spec.range)}，实际为 {target_type}",
        ))
    if spec.source_not_chapter and source_type == CHAPTER:
        issues.append(_violation(
            edge, node_map, "direction_source_chapter", "high",
            f"{spec.name} 不应从章节点出发（{spec.direction}）",
        ))
    if spec.target_not_chapter and target_type == CHAPTER:
        issues.append(_violation(
            edge, node_map, "direction_target_chapter", "high",
            f"{spec.name} 不应指向章节点（{spec.direction}）",
        ))

    if spec.requires_evidence and not evidence_of(edge):
        issues.append(_violation(
            edge, node_map, "semantic_missing_evidence", "high",
            "语义边没有 evidence_text/source_chunk_id，只能保持 draft，不能当教材事实",
        ))

    if relation in PREREQ_RELATIONS and not is_trusted_prerequisite_edge(edge):
        issues.append(_violation(
            edge, node_map, "prereq_untrusted", "high",
            "先修边未同时满足 reviewed + 证据 + 非低置信，不得用于自动解锁",
        ))

    return issues


def _edge_dict(edge: Any) -> dict[str, Any] | None:
    """把读口 dict / AGE 属性 / ``(source, target, relation)`` 元组统一成 dict。"""
    if isinstance(edge, dict):
        return dict(edge)
    if isinstance(edge, (tuple, list)) and len(edge) >= 3:
        return {
            "source": str(edge[0]),
            "target": str(edge[1]),
            "relationship_name": str(edge[2]),
            "description": str(edge[3]) if len(edge) > 3 else "",
        }
    return None


def audit_relation_contract(
    nodes: Any,
    edges: Iterable[Any],
    *,
    max_violations: int = 60,
) -> dict[str, Any]:
    """对一张图做关系合同审计，返回结构化报告（只读）。

    ``nodes`` 支持 ``get_full_graph`` 的 list 或 id→node dict；
    ``edges`` 支持读口 dict、AGE 边属性或 ``(source, target, relation)`` 元组。
    """
    if isinstance(nodes, dict):
        node_map = {str(nid): dict(raw or {}) for nid, raw in nodes.items()}
    else:
        node_map = {
            str(item["id"]): dict(item)
            for item in nodes or []
            if isinstance(item, dict) and item.get("id")
        }
    normalized_edges = [
        item for item in (_edge_dict(edge) for edge in edges or []) if item is not None
    ]
    expanded = expand_edges(normalized_edges)

    relation_counts: dict[str, int] = {}
    violations: list[dict[str, Any]] = []
    by_code: dict[str, int] = {}
    by_severity: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    review_queue: dict[tuple[str, str, str], dict[str, Any]] = {}
    missing_contract = 0
    missing_fields: dict[str, int] = {}
    untrusted_prereq = 0
    trusted_prereq = 0
    prereq_edges = 0

    for edge in expanded:
        relation = str(edge.get("relationship_name") or "").strip()
        relation_counts[relation] = relation_counts.get(relation, 0) + 1
        for field in CORE_CONTRACT_FIELDS:
            if str(edge.get(field) or "").strip():
                continue
            missing_fields[field] = missing_fields.get(field, 0) + 1
        if any(str(edge.get(field) or "").strip() == "" for field in CORE_CONTRACT_FIELDS):
            missing_contract += 1

        if relation in PREREQ_RELATIONS:
            prereq_edges += 1
            if is_trusted_prerequisite_edge(edge):
                trusted_prereq += 1
            else:
                untrusted_prereq += 1

        for issue in validate_relation_edge(edge, node_map):
            by_code[issue["code"]] = by_code.get(issue["code"], 0) + 1
            by_severity[issue["severity"]] = by_severity.get(issue["severity"], 0) + 1
            if len(violations) < max_violations:
                violations.append(issue)
            key = (issue["source"], issue["target"], issue["relation"])
            item = review_queue.setdefault(key, {
                "source": issue["source"],
                "target": issue["target"],
                "relation": issue["relation"],
                "source_name": issue["source_name"],
                "target_name": issue["target_name"],
                "codes": [],
                "severity": issue["severity"],
            })
            if issue["code"] not in item["codes"]:
                item["codes"].append(issue["code"])
            if SEVERITY_ORDER.get(issue["severity"], 9) < SEVERITY_ORDER.get(item["severity"], 9):
                item["severity"] = issue["severity"]

    queue = sorted(
        review_queue.values(),
        key=lambda item: (SEVERITY_ORDER.get(item["severity"], 9), item["relation"],
                          item["source_name"], item["target_name"]),
    )
    unknown_relations = {
        relation: count
        for relation, count in relation_counts.items()
        if relation not in RELATION_SPECS
    }
    contract_total = len(expanded)
    return {
        "spec_version": SPEC_VERSION,
        "spec_count": len(RELATION_SPECS),
        "relations": dict(sorted(relation_counts.items())),
        "unknown_relations": dict(sorted(unknown_relations.items())),
        "violations": violations,
        "violation_count": sum(by_code.values()),
        "by_code": dict(sorted(by_code.items())),
        "by_severity": by_severity,
        "review_queue": queue[:max_violations],
        "review_queue_count": len(queue),
        "contract": {
            "edges": contract_total,
            "complete": contract_total - missing_contract,
            "missing": missing_contract,
            "completeness": (
                round((contract_total - missing_contract) / contract_total, 4)
                if contract_total else 0.0
            ),
            "missing_fields": dict(sorted(missing_fields.items())),
        },
        "prerequisite_gate": {
            "edges": prereq_edges,
            "trusted": trusted_prereq,
            "untrusted": untrusted_prereq,
            "trusted_ratio": (
                round(trusted_prereq / prereq_edges, 4) if prereq_edges else 0.0
            ),
        },
    }

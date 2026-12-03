"""图谱完整性只读审计：边合同、多关系、归属、先修、细粒度事实与重名。

输入是读口节点/边（``get_full_graph`` 或离线 JSON），输出 JSON 可序列化报告。
本模块不连数据库、不写图；脚本 ``scripts/audits/audit_kg_integrity.py`` 只负责取数和打印。
"""

from __future__ import annotations

import collections
import re
from typing import Any, Iterable

from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS, audit_dependency_graph
from app.kg_pipeline.edge_relations import expand_edges, relations_of
from app.kg_pipeline.prerequisite_status import derive_prerequisite_status
from app.kg_pipeline.primary_section import chapter_order, derive_primary_sections
from app.kg_pipeline.pruning import normalize_name
from app.kg_pipeline.relation_specs import (
    CORE_CONTRACT_FIELDS,
    audit_relation_contract,
    is_backbone_chapter,
)

CONTRACT_FIELDS = (
    "confidence",
    "evidence",
    "evidence_text",
    "source_chunk",
    "source_chunk_id",
    "source_span",
    "review_status",
    "layer",
    "version",
    "relation_version",
)
SEMANTIC_RELATIONS = {"依赖", "前提", "使用", "实现", "应用", "基于"}
NOTE_KINDS = {"note", "section", "unattached"}
TAXONOMY_RE = re.compile(r"特例|一种|推广|属于|是.{0,10}的.{0,6}(结构|形式|类型)")
FINE_CHECKS = {
    "有 O(...)": lambda text: "O(" in text,
    "提复杂度": lambda text: "复杂度" in text,
    "提容量/队满/队空": lambda text: any(k in text for k in ("容量", "队满", "队空", "front", "rear", "计数")),
    "提边界/条件": lambda text: any(k in text for k in ("负权", "不能", "必须", "仅", "只", "条件", "前提")),
    "提步骤/顺序": lambda text: any(k in text for k in ("步骤", "顺序", "先", "再")),
    "提适用/场景": lambda text: any(k in text for k in ("适用", "场景", "用于")),
}


def _node_map(nodes: Any) -> dict[str, dict[str, Any]]:
    if isinstance(nodes, dict):
        result: dict[str, dict[str, Any]] = {}
        for nid, raw in nodes.items():
            item = dict(raw or {})
            item.setdefault("id", str(nid))
            result[str(item["id"])] = item
        return result
    return {
        str(item["id"]): dict(item)
        for item in nodes or []
        if isinstance(item, dict) and item.get("id")
    }


def _edge_list(edges: Iterable[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for edge in edges or []:
        if isinstance(edge, dict):
            result.append(dict(edge))
        elif isinstance(edge, (tuple, list)) and len(edge) >= 3:
            result.append({
                "source": str(edge[0]),
                "target": str(edge[1]),
                "relationship_name": str(edge[2]),
                "description": str(edge[3]) if len(edge) > 3 else "",
            })
    return result


def _name(node_map: dict[str, dict[str, Any]], nid: str) -> str:
    return str(node_map.get(nid, {}).get("name") or nid)


def _ratio(part: int, total: int) -> float:
    return round(part / total, 4) if total else 0.0


def audit_integrity(nodes: Any, edges: Iterable[Any], graph_name: str | None = None) -> dict[str, Any]:
    """执行完整性审计，返回结构化报告。"""
    node_map = _node_map(nodes)
    raw_edges = _edge_list(edges)
    expanded = expand_edges(raw_edges)
    relation_contract = audit_relation_contract(node_map, raw_edges)
    chapter_ids = {
        nid for nid, node in node_map.items()
        if str(node.get("type") or "") == "Chapter"
    }
    backbone_chapter_ids = {
        nid for nid in chapter_ids if is_backbone_chapter(node_map[nid])
    }
    non_chapter_ids = [nid for nid in node_map if nid not in chapter_ids]
    knowledge_point_ids = [
        nid for nid in non_chapter_ids
        if str(node_map[nid].get("node_role") or "")
        not in {"section", "note", "alias", "category", "external"}
    ]

    node_types = collections.Counter(
        str(node.get("type") or "Unknown") for node in node_map.values()
    )
    relation_counts = collections.Counter(
        edge["relationship_name"] for edge in expanded
    )

    # 边合同
    contract = {
        field: sum(1 for edge in raw_edges if edge.get(field) not in (None, ""))
        for field in CONTRACT_FIELDS
    }
    contract["empty_description"] = sum(
        1 for edge in raw_edges
        if not str(edge.get("description") or "").strip()
        and not any(item.get("description") for item in relations_of(edge))
    )
    semantic = [edge for edge in expanded if edge["relationship_name"] in SEMANTIC_RELATIONS]
    contract["semantic_edges"] = len(semantic)
    contract["semantic_with_evidence"] = sum(
        1 for edge in semantic
        if edge.get("evidence") not in (None, "")
        or edge.get("evidence_text") not in (None, "")
        or edge.get("source_chunk_id") not in (None, "")
    )
    contract["semantic_evidence_coverage"] = _ratio(
        contract["semantic_with_evidence"], len(semantic)
    )
    layers = collections.Counter(str(edge.get("layer") or "unknown") for edge in expanded)
    contract["layers"] = dict(sorted(layers.items()))
    contract["fact_layer_edges"] = layers.get("fact", 0)
    contract["pedagogy_layer_edges"] = layers.get("pedagogy", 0)
    contract["backbone_layer_edges"] = layers.get("backbone", 0)
    fact_semantic = [edge for edge in semantic if str(edge.get("layer") or "") == "fact"]
    contract["semantic_fact_edges"] = len(fact_semantic)
    contract["semantic_pedagogy_edges"] = sum(
        1 for edge in semantic if str(edge.get("layer") or "") == "pedagogy"
    )
    contract["semantic_fact_evidence_coverage"] = _ratio(
        sum(
            1 for edge in fact_semantic
            if edge.get("evidence") not in (None, "")
            or edge.get("evidence_text") not in (None, "")
            or edge.get("source_chunk_id") not in (None, "")
        ),
        len(fact_semantic),
    )
    contract["core_complete"] = sum(
        1 for edge in raw_edges
        if all(str(edge.get(field) or "").strip() for field in CORE_CONTRACT_FIELDS)
    )
    contract["core_completeness"] = _ratio(contract["core_complete"], len(raw_edges))

    # 多关系 / 重复
    pair_relations: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    pair_instances: collections.Counter[tuple[str, str]] = collections.Counter()
    for edge in expanded:
        pair = (edge["source"], edge["target"])
        pair_relations[pair].add(edge["relationship_name"])
        pair_instances[pair] += 1
    multi_relation_pairs = [
        {
            "source": pair[0],
            "target": pair[1],
            "source_name": _name(node_map, pair[0]),
            "target_name": _name(node_map, pair[1]),
            "relations": sorted(rels),
        }
        for pair, rels in pair_relations.items() if len(rels) > 1
    ]
    exact_duplicates = len(expanded) - len({
        (edge["source"], edge["target"], edge["relationship_name"])
        for edge in expanded
    })
    degrees: collections.Counter[str] = collections.Counter()
    triple_set = set()
    for edge in expanded:
        degrees[edge["source"]] += 1
        degrees[edge["target"]] += 1
        triple_set.add((edge["source"], edge["target"], edge["relationship_name"]))
    orphan_nodes = [nid for nid in node_map if degrees.get(nid, 0) == 0]
    reverse_pairs = []
    seen_reverse: set[tuple[str, str, str]] = set()
    for edge in expanded:
        key = (edge["source"], edge["target"], edge["relationship_name"])
        reverse = (edge["target"], edge["source"], edge["relationship_name"])
        if reverse not in triple_set or key in seen_reverse:
            continue
        seen_reverse.add(reverse)
        reverse_pairs.append({
            "source": edge["source"], "target": edge["target"],
            "relation": edge["relationship_name"],
            "source_name": _name(node_map, edge["source"]),
            "target_name": _name(node_map, edge["target"]),
        })
    identity = {
        "raw_edges": len(raw_edges),
        "relation_instances": len(expanded),
        "multi_relation_pairs": len(multi_relation_pairs),
        "multi_relation_examples": sorted(
            multi_relation_pairs,
            key=lambda item: (item["source_name"], item["target_name"]),
        )[:10],
        "exact_duplicate_instances": exact_duplicates,
        "orphan_nodes": len(orphan_nodes),
        "orphan_examples": [_name(node_map, nid) for nid in orphan_nodes[:10]],
        "reverse_pair_count": len(reverse_pairs),
        "reverse_pair_examples": reverse_pairs[:10],
    }

    # 章节归属
    derived = derive_primary_sections(node_map, expanded)
    chapter_kinds = collections.Counter(
        str(derived.get(cid, {}).get("chapter_kind") or "unknown")
        for cid in chapter_ids
    )
    anchors: dict[str, set[str]] = collections.defaultdict(set)
    mention_anchors = 0
    for edge in expanded:
        if edge["relationship_name"] != "包含":
            continue
        if str(edge.get("anchor_role") or "") == "mention":
            mention_anchors += 1
            continue
        if edge["source"] in backbone_chapter_ids and edge["target"] not in chapter_ids:
            anchors[edge["target"]].add(edge["source"])
    multi_anchor = {
        nid: sorted(backbone_chapter_ids & values)
        for nid, values in anchors.items() if len(values) > 1
    }
    no_primary = [
        nid for nid in non_chapter_ids
        if not derived.get(nid, {}).get("primary_section_uid")
    ]
    direction_anomalies = []
    for edge in expanded:
        source, target = edge["source"], edge["target"]
        relation = edge["relationship_name"]
        if relation in {"包含", "组成部分"} and source not in chapter_ids and target in backbone_chapter_ids:
            direction_anomalies.append({
                "source": source, "target": target, "relation": relation,
                "source_name": _name(node_map, source), "target_name": _name(node_map, target),
                "kind": "概念指向规范章/根章",
            })
        if relation == "属于" and source in backbone_chapter_ids and target not in chapter_ids:
            direction_anomalies.append({
                "source": source, "target": target, "relation": relation,
                "source_name": _name(node_map, source), "target_name": _name(node_map, target),
                "kind": "规范章/根章指向概念",
            })
    chapters = {
        "chapter_nodes": len(chapter_ids),
        "backbone_chapter_nodes": len(backbone_chapter_ids),
        "kinds": dict(sorted(chapter_kinds.items())),
        "noncanonical_nodes": sum(chapter_kinds.get(kind, 0) for kind in NOTE_KINDS),
        "concepts_with_anchors": len(anchors),
        "mention_anchors": mention_anchors,
        "multi_anchor_concepts": len(multi_anchor),
        "multi_anchor_examples": [
            {
                "name": _name(node_map, nid),
                "chapters": [_name(node_map, cid) for cid in chapter_ids_list],
            }
            for nid, chapter_ids_list in sorted(
                multi_anchor.items(),
                key=lambda item: (-len(item[1]), _name(node_map, item[0])),
            )[:10]
        ],
        "concepts_without_primary": len(no_primary),
        "concepts_without_primary_examples": [_name(node_map, nid) for nid in no_primary[:10]],
        "direction_anomalies": len(direction_anomalies),
        "direction_anomaly_examples": direction_anomalies[:10],
    }

    # 先修
    dep_edges = [edge for edge in expanded if edge["relationship_name"] in PREREQ_RELATIONS]
    dep_targets = {edge["target"] for edge in dep_edges}
    dep_sources = {edge["source"] for edge in dep_edges}
    zero_prereq = [nid for nid in knowledge_point_ids if nid not in dep_targets]
    official = audit_dependency_graph(
        {nid: {"name": _name(node_map, nid), "type": str(node.get("type") or "")}
         for nid, node in node_map.items()},
        [(edge["source"], edge["target"], edge["relationship_name"]) for edge in expanded],
    )
    heuristic_reverse = []
    taxonomy_like = []
    for edge in dep_edges:
        source_primary = derived.get(edge["source"], {}).get("primary_chapter_uid")
        target_primary = derived.get(edge["target"], {}).get("primary_chapter_uid")
        if source_primary and target_primary:
            source_order = chapter_order(_name(node_map, source_primary))
            target_order = chapter_order(_name(node_map, target_primary))
            if source_order != 10**9 and target_order != 10**9 and source_order > target_order:
                heuristic_reverse.append({
                    "source": edge["source"], "target": edge["target"],
                    "source_name": _name(node_map, edge["source"]),
                    "target_name": _name(node_map, edge["target"]),
                    "source_chapter": _name(node_map, source_primary),
                    "target_chapter": _name(node_map, target_primary),
                })
        if TAXONOMY_RE.search(str(edge.get("description") or "")):
            taxonomy_like.append({
                "source": edge["source"], "target": edge["target"],
                "source_name": _name(node_map, edge["source"]),
                "target_name": _name(node_map, edge["target"]),
                "description": edge.get("description") or "",
            })
    prereq_status = derive_prerequisite_status(node_map, expanded)
    status_counts = {
        status: sum(1 for nid in knowledge_point_ids if prereq_status.get(nid) == status)
        for status in ("known", "unknown", "none")
    }
    prerequisites = {
        "edges": len(dep_edges),
        "targets": len(dep_targets),
        "sources": len(dep_sources),
        "zero_prereq_nodes": len(zero_prereq),
        "knowledge_points": len(knowledge_point_ids),
        "section_role_nodes": len(non_chapter_ids) - len(knowledge_point_ids),
        "zero_prereq_ratio": _ratio(len(zero_prereq), len(knowledge_point_ids)),
        "status_counts": status_counts,
        "targets_with_one_prereq": sum(
            1 for count in collections.Counter(edge["target"] for edge in dep_edges).values()
            if count == 1
        ),
        "official_cycles": len(official.get("cycles", [])),
        "official_suspicious_reverse": len(official.get("cross_chapter_suspicious", [])),
        "official_same_chapter": len(official.get("same_chapter_edges", [])),
        "hubs_without_prereq": len(official.get("hubs_without_prereq", [])),
        "heuristic_reverse": len(heuristic_reverse),
        "heuristic_reverse_examples": heuristic_reverse[:12],
        "taxonomy_like": len(taxonomy_like),
        "taxonomy_like_examples": taxonomy_like[:12],
    }

    # 细粒度事实
    fine = {}
    for label, check in FINE_CHECKS.items():
        fine[label] = sum(
            1 for nid in knowledge_point_ids
            if check(str(node_map[nid].get("description") or ""))
        )
    fine["empty_description"] = sum(
        1 for nid in knowledge_point_ids
        if not str(node_map[nid].get("description") or "").strip()
    )
    fine["nodes"] = len(knowledge_point_ids)

    # 重名
    exact_names: dict[str, list[str]] = collections.defaultdict(list)
    normalized_names: dict[str, list[str]] = collections.defaultdict(list)
    for nid in non_chapter_ids:
        name = _name(node_map, nid)
        exact_names[name].append(nid)
        normalized_names[normalize_name(name)].append(nid)
    duplicates = {
        "exact_groups": sum(1 for ids in exact_names.values() if len(ids) > 1),
        "normalized_groups": sum(1 for ids in normalized_names.values() if len(ids) > 1),
        "normalized_examples": [
            {"name": name, "nodes": [_name(node_map, nid) for nid in ids]}
            for name, ids in normalized_names.items() if len(ids) > 1
        ][:10],
    }

    findings: list[dict[str, Any]] = []
    if contract["semantic_fact_edges"] and contract["semantic_fact_evidence_coverage"] < 1:
        findings.append({
            "severity": "high",
            "area": "边合同",
            "summary": f"事实层语义边证据覆盖率 {contract['semantic_fact_evidence_coverage']:.0%}",
            "detail": f"{contract['semantic_fact_edges']} 条 fact 边必须有逐字证据",
        })
    if contract["semantic_pedagogy_edges"]:
        findings.append({
            "severity": "medium",
            "area": "边合同",
            "summary": (
                f"{contract['semantic_pedagogy_edges']} 条语义边只有教学判断层（pedagogy）"
            ),
            "detail": (
                f"全图语义边证据 {contract['semantic_with_evidence']}/"
                f"{contract['semantic_edges']}；pedagogy 边不得当事实或硬约束，"
                "待教材直接句或人工复核后再升 fact"
            ),
        })
    if relation_contract["unknown_relations"]:
        findings.append({
            "severity": "medium",
            "area": "关系合同",
            "summary": f"{len(relation_contract['unknown_relations'])} 种关系没有 spec",
            "detail": "未登记关系不能参与先修/诊断硬约束，需补 spec 或改关系",
        })
    relation_high = int(relation_contract["by_severity"].get("high", 0))
    if relation_high:
        findings.append({
            "severity": "high",
            "area": "关系合同",
            "summary": f"{relation_high} 条关系违反 domain/range/方向/证据要求",
            "detail": "见 relation_contract.review_queue；结构错误先修，语义判断仍待人工复核",
        })
    if relation_contract["contract"]["completeness"] < 1:
        findings.append({
            "severity": "high",
            "area": "边合同",
            "summary": f"边合同核心字段完整度 {relation_contract['contract']['completeness']:.0%}",
            "detail": f"缺字段：{relation_contract['contract']['missing_fields']}",
        })
    if relation_contract["prerequisite_gate"]["untrusted"]:
        findings.append({
            "severity": "high",
            "area": "先修",
            "summary": (
                f"{relation_contract['prerequisite_gate']['untrusted']} 条先修边未通过可信门禁"
            ),
            "detail": "reviewed + 证据 + 非低置信才算 known；draft 不得自动解锁",
        })
    if identity["multi_relation_pairs"]:
        findings.append({
            "severity": "medium",
            "area": "边身份",
            "summary": f"{identity['multi_relation_pairs']} 对端点多关系由 relations 承载",
            "detail": "读口已按关系展开；未使用 expand_edges 的旧消费方仍只能看到主关系",
        })
    if chapters["noncanonical_nodes"]:
        findings.append({
            "severity": "medium",
            "area": "章节归属",
            "summary": f"{chapters['noncanonical_nodes']} 个非规范章节节点",
            "detail": f"全图另有 {chapters['multi_anchor_concepts']} 个概念有多个直接章锚点",
        })
    if chapters["direction_anomalies"]:
        findings.append({
            "severity": "high",
            "area": "章节归属",
            "summary": f"{chapters['direction_anomalies']} 条包含/属于方向异常",
            "detail": "概念指向章节点或章节点指向概念，需人工裁决",
        })
    if identity["reverse_pair_count"]:
        findings.append({
            "severity": "high",
            "area": "关系合同",
            "summary": f"{identity['reverse_pair_count']} 组同关系正反双向边",
            "detail": "方向合同只允许一个方向；先修双向边会形成假环或假解锁",
        })
    if identity["orphan_nodes"]:
        findings.append({
            "severity": "medium",
            "area": "图谱结构",
            "summary": f"{identity['orphan_nodes']} 个孤立节点",
            "detail": "无任何关系边的节点不进图检索/路径，也不参与先修",
        })
    if prerequisites["heuristic_reverse"]:
        findings.append({
            "severity": "high",
            "area": "先修",
            "summary": f"启发式发现 {prerequisites['heuristic_reverse']} 条跨规范章反向边",
            "detail": "官方 min>max 规则可能被多锚点掩盖；需逐条人工裁决",
        })
    if prerequisites["taxonomy_like"]:
        findings.append({
            "severity": "medium",
            "area": "先修",
            "summary": f"{prerequisites['taxonomy_like']} 条依赖边描述像分类/组成",
            "detail": "分类/特例事实应改为属于/包含，不应作为先修",
        })
    if prerequisites["zero_prereq_ratio"] >= 0.5:
        findings.append({
            "severity": "high",
            "area": "先修",
            "summary": f"{prerequisites['zero_prereq_nodes']}/{prerequisites['knowledge_points']} 个知识点零前置",
            "detail": f"三态：known {status_counts['known']} / unknown {status_counts['unknown']} / none {status_counts['none']}；unknown 不能直接当可学",
        })
    for label, count in fine.items():
        if label in {"nodes", "empty_description"}:
            continue
        if count == 0:
            findings.append({
                "severity": "medium",
                "area": "细粒度事实",
                "summary": f"没有任何节点包含“{label}”",
                "detail": f"共 {fine['nodes']} 个非章节节点",
            })
    if duplicates["normalized_groups"]:
        findings.append({
            "severity": "medium",
            "area": "重名",
            "summary": f"{duplicates['normalized_groups']} 组归一化后重名",
            "detail": "同名节点可能拆散关键事实，需别名合并或拆分确认",
        })

    return {
        "graph_name": graph_name,
        "graph": {
            "nodes": len(node_map),
            "edges": len(raw_edges),
            "node_types": dict(sorted(node_types.items())),
            "relations": dict(sorted(relation_counts.items())),
        },
        "edge_contract": contract,
        "relation_contract": relation_contract,
        "edge_identity": identity,
        "chapters": chapters,
        "prerequisites": prerequisites,
        "fine_grained": fine,
        "duplicates": duplicates,
        "findings": findings,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """把审计报告渲染为便于粘贴/归档的 Markdown。"""
    graph = report["graph"]
    contract = report["edge_contract"]
    relation = report["relation_contract"]
    identity = report["edge_identity"]
    chapters = report["chapters"]
    prerequisites = report["prerequisites"]
    fine = report["fine_grained"]
    duplicates = report["duplicates"]

    lines = [
        "# 图谱完整性审计",
        "",
        f"- 图：`{report.get('graph_name') or '(未命名)'}`",
        f"- 规模：{graph['nodes']} 节点 / {graph['edges']} 边（展开关系 {identity['relation_instances']} 条）",
        f"- 语义边证据覆盖率：{contract['semantic_evidence_coverage']:.0%}"
        f"（{contract['semantic_with_evidence']}/{contract['semantic_edges']}）",
        f"- 分层：backbone {contract['backbone_layer_edges']} / "
        f"fact {contract['fact_layer_edges']} / pedagogy {contract['pedagogy_layer_edges']}",
        f"- 事实层语义边：{contract['semantic_fact_edges']} 条；"
        f"教学判断层语义边：{contract['semantic_pedagogy_edges']} 条",
        f"- 边合同核心字段完整度：{contract['core_completeness']:.0%}"
        f"（{contract['core_complete']}/{identity['raw_edges']}）",
        f"- 多关系端点：{identity['multi_relation_pairs']} 对；重复关系实例：{identity['exact_duplicate_instances']}",
        f"- 孤立节点：{identity['orphan_nodes']}；同关系正反双向：{identity['reverse_pair_count']}",
        "",
        "## 关系合同",
        "",
        f"- spec 版本：{relation['spec_version']}；已登记 spec：{relation['spec_count']}"
        f"；本图关系：{len(relation['relations']) - len(relation['unknown_relations'])}",
        f"- 违规：高 {relation['by_severity'].get('high', 0)} / 中 {relation['by_severity'].get('medium', 0)}"
        f" / 低 {relation['by_severity'].get('low', 0)}",
        f"- 待审边：{relation['review_queue_count']}；先修门禁："
        f"{relation['prerequisite_gate']['trusted']}/{relation['prerequisite_gate']['edges']} 可信",
        "",
        "## 章节归属",
        "",
        f"- 章节节点：{chapters['chapter_nodes']}（骨架 {chapters['backbone_chapter_nodes']}；"
        f"{chapters['kinds']}）",
        f"- 非规范章节：{chapters['noncanonical_nodes']}；多锚点概念：{chapters['multi_anchor_concepts']}"
        f" / {chapters['concepts_with_anchors']}；mention 锚点：{chapters['mention_anchors']}",
        f"- 无主归属概念：{chapters['concepts_without_primary']}；方向异常：{chapters['direction_anomalies']}",
        "",
        "## 先修",
        "",
        f"- 依赖/前提边：{prerequisites['edges']}；覆盖目标：{prerequisites['targets']}",
        f"- 零前置：{prerequisites['zero_prereq_nodes']}/{prerequisites['knowledge_points']}"
        f"（{prerequisites['zero_prereq_ratio']:.0%}）；"
        f"section/note 角色排除 {prerequisites.get('section_role_nodes', 0)} 个",
        f"- 官方体检：环 {prerequisites['official_cycles']}；跨章反向 "
        f"{prerequisites['official_suspicious_reverse']}；同章/未挂接 {prerequisites['official_same_chapter']}",
        f"- 启发式反向：{prerequisites['heuristic_reverse']}；分类伪装先修：{prerequisites['taxonomy_like']}",
        "",
        "## 细粒度事实",
        "",
        f"- 非章节节点：{fine['nodes']}；空描述：{fine['empty_description']}",
    ]
    for label, count in fine.items():
        if label in {"nodes", "empty_description"}:
            continue
        lines.append(f"- {label}：{count}")
    lines.extend([
        "",
        "## 重名",
        "",
        f"- 精确同名组：{duplicates['exact_groups']}；归一化同名组：{duplicates['normalized_groups']}",
        "",
        "## 发现",
        "",
    ])
    if not report["findings"]:
        lines.append("- 无")
    for item in report["findings"]:
        lines.append(f"- **{item['severity']} / {item['area']}**：{item['summary']}。{item['detail']}")
    return "\n".join(lines) + "\n"

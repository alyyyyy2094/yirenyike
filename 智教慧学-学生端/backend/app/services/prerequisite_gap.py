"""先修缺口纯函数：可信边、上游闭包、掌握度状态、why/where 与决策。

只依赖标准库和 ``kg_relations``；不连数据库、不读配置、不写账本、不发题。
输入是图谱节点/边和掌握度行，输出可直接 JSON 序列化为
``prerequisite-gap.v1``。IO 编排在 ``prerequisite_gap_service.py``（M1）。
"""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable

from app.services.kg_relations import (
    PREREQ_RELATIONS,
    SOFT_PREREQUISITE_RELATIONS,
    edge_layer_of,
    evidence_of,
    is_trusted_prerequisite_edge,
    prerequisite_endpoints,
    review_status_of,
)

SCHEMA_VERSION = "prerequisite-gap.v1"
MAX_DEPTH = 3

STATUS_ORDER = {"weak": 0, "unseen": 1, "developing": 2, "mastered": 3, "ambiguous": 4}
RELEVANCE_ORDER = {"direct": 0, "related": 1, "unknown": 2}
CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}
RELATION_PRIORITY = {"依赖": 0, "前提": 1, "使用": 2, "基于": 2}
STRENGTH_ORDER = {"hard": 0, "soft": 1}

EXCLUDED_NODE_TYPES = frozenset({
    "chapter", "section", "alias", "category", "external", "note", "unattached",
})

FOCUS_RELEVANCE: dict[str, frozenset[str]] = {
    "fifo": frozenset({"队首", "出队", "先进先出", "front"}),
    "discovery": frozenset({"入队", "标记", "发现", "visited", "mark"}),
    "orientation": frozenset({"方向", "队首", "队尾", "顺序"}),
    "scan": frozenset({"扫描", "指针", "停位"}),
    "hole": frozenset({"坑", "填", "移动"}),
    "pivot": frozenset({"枢轴", "归位", "pivot"}),
}

FOCUS_WHAT_IF: dict[str, str] = {
    "fifo": "只看入队顺序、不先看队首，就会出现“D 先出队”。",
    "discovery": "入队前不检查是否已发现，就会出现“D 重复入队”。",
    "orientation": "队列方向记反，会把队尾当成下一个出队。",
    "scan": "扫描指针停位不准，会跳过待比较元素。",
    "hole": "坑位与移动方向不一致，填坑顺序会错位。",
    "pivot": "枢轴归位判断错，划分区间会重叠或漏项。",
}


@dataclass(frozen=True)
class MasteryRow:
    node_uid: str | None
    node_name: str
    degree: float
    answered: int
    last_answered_at: datetime | str | None = None


@dataclass(frozen=True)
class ClosureItem:
    node_id: str
    node_uid: str
    node_name: str
    depth: int
    relation: str
    layer: str
    review_status: str
    description: str
    evidence_text: str
    evidence_chunk_id: str
    relation_kind: str = "hard"
    path_soft: bool = False


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    return getattr(row, key, default)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def normalize_mastery_row(row: Any) -> MasteryRow:
    uid = str(_row_value(row, "node_uid") or _row_value(row, "kg_node_uid") or "").strip() or None
    name = str(_row_value(row, "node_name") or _row_value(row, "kg_node_name") or "").strip()
    degree = float(_row_value(row, "degree", _row_value(row, "kg_degree", 0.0)) or 0.0)
    answered = int(_row_value(row, "answered", _row_value(row, "answered_count", 0)) or 0)
    last = _row_value(row, "last_answered_at")
    return MasteryRow(
        node_uid=uid, node_name=name,
        degree=round(min(max(degree, 0.0), 5.0), 2),
        answered=max(0, answered), last_answered_at=last,
    )


def _node_maps(nodes: Iterable[dict]) -> tuple[dict[str, dict], dict[str, list[dict]], dict[str, list[dict]]]:
    by_id: dict[str, dict] = {}
    by_uid: dict[str, list[dict]] = defaultdict(list)
    by_name: dict[str, list[dict]] = defaultdict(list)
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id") or "").strip()
        if not node_id:
            continue
        by_id[node_id] = node
        uid = str(node.get("uid") or "").strip()
        if uid:
            by_uid[uid].append(node)
        name = str(node.get("name") or "").strip()
        if name:
            by_name[name].append(node)
    return by_id, by_uid, by_name


def _is_gap_node(node: dict) -> bool:
    if str(node.get("type") or "").strip().lower() in EXCLUDED_NODE_TYPES:
        return False
    return bool(str(node.get("uid") or "").strip())


def _resolve_current(nodes: Iterable[dict], uid: str | None, name: str | None) -> tuple[dict | None, str]:
    _, by_uid, by_name = _node_maps(nodes)
    clean_uid = str(uid or "").strip()
    clean_name = str(name or "").strip()
    if clean_uid:
        rows = by_uid.get(clean_uid, [])
        if len(rows) > 1:
            return None, "ambiguous"
        if rows:
            return rows[0], "ok"
        # UID 明确但图中找不到：不借同名旧节点，避免换图后错挂。
        return None, "identity_unresolved"
    if clean_name:
        rows = by_name.get(clean_name, [])
        if len(rows) > 1:
            return None, "ambiguous"
        if rows:
            return rows[0], "ok"
    return None, "identity_unresolved"


def resolve_node_by_text(nodes: Iterable[dict], text: str) -> dict | None:
    """在文本中匹配最长的唯一知识点名称；只用于补全诊断当前节点身份。"""
    lowered = str(text or "").strip().lower()
    if not lowered:
        return None
    best_name = ""
    best: list[dict] = []
    seen_ids: set[str] = set()
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        if str(node.get("type") or "").strip().lower() in EXCLUDED_NODE_TYPES:
            continue
        if not str(node.get("uid") or "").strip():
            continue
        name = str(node.get("name") or "").strip()
        if not name or name.lower() not in lowered:
            continue
        node_id = str(node.get("id") or node.get("uid") or name)
        if len(name) > len(best_name):
            best_name = name
            best = [node]
            seen_ids = {node_id}
        elif len(name) == len(best_name) and node_id not in seen_ids:
            best.append(node)
            seen_ids.add(node_id)
    return best[0] if len(best) == 1 else None


def node_maps(nodes: Iterable[dict]) -> tuple[dict[str, dict], dict[str, list[dict]], dict[str, list[dict]]]:
    """公开节点索引出口，供知识小包等只读组件复用同一套 UID/名字索引。"""
    return _node_maps(nodes)


def resolve_current_node(
    nodes: Iterable[dict], uid: str | None, name: str | None = None,
) -> tuple[dict | None, str]:
    """公开当前节点解析出口：UID 优先、同名冲突不猜。"""
    return _resolve_current(nodes, uid, name)


def mastery_index(
    rows: Iterable[Any],
) -> tuple[dict[str, list[MasteryRow]], dict[str, list[MasteryRow]]]:
    """公开掌握度索引出口；口径与 prerequisite-gap.v1 完全一致。"""
    return _mastery_index(rows)


def mastery_for_node(
    node_uid: str | None,
    node_name: str | None,
    by_uid: dict[str, list[MasteryRow]],
    by_name: dict[str, list[MasteryRow]],
) -> dict[str, Any]:
    """按 UID 优先、唯一名字兜底读取单个节点的掌握度状态。"""
    item = ClosureItem(
        node_id=node_uid or node_name or "",
        node_uid=str(node_uid or "").strip(),
        node_name=str(node_name or "").strip(),
        depth=1, relation="", layer="", review_status="", description="",
        evidence_text="", evidence_chunk_id="",
    )
    return mastery_for(item, by_uid, by_name)


def trusted_prerequisite_edges(edges: Iterable[dict]) -> list[dict]:
    return [
        edge for edge in edges or []
        if isinstance(edge, dict) and is_trusted_prerequisite_edge(edge)
    ]


def upstream_closure(
    current_node_id: str,
    edges: Iterable[dict],
    nodes_by_id: dict[str, dict],
    *,
    max_depth: int = 2,
) -> list[ClosureItem]:
    """从当前节点沿可信先修边 BFS。

    硬先修 ``依赖/前提`` 方向是“先修 → 依赖方”，从当前节点向上取 source；
    软先修 ``使用/基于`` 方向是“依赖方 → 用到的前置”，从当前节点向上取 target。
    软先修路径保留 ``path_soft=True``，置信度展示层封顶 medium。
    """
    depth_limit = max(1, min(MAX_DEPTH, int(max_depth or 2)))
    incoming: dict[str, list[tuple[dict, str, str]]] = defaultdict(list)
    for edge in edges or []:
        if not isinstance(edge, dict):
            continue
        endpoints = prerequisite_endpoints(edge)
        if endpoints is None:
            continue
        dependent_id, prereq_id, strength = endpoints
        if dependent_id and prereq_id and dependent_id != prereq_id:
            incoming[dependent_id].append((edge, prereq_id, strength))

    best: dict[str, ClosureItem] = {}
    queue = deque([(str(current_node_id), 0, False)])
    while queue:
        dependent_id, depth, path_soft = queue.popleft()
        if depth >= depth_limit:
            continue
        for edge, prereq_id, strength in incoming.get(dependent_id, []):
            if prereq_id == str(current_node_id):
                continue
            node = nodes_by_id.get(prereq_id)
            if node is None or not _is_gap_node(node):
                continue
            item_depth = depth + 1
            item_soft = bool(path_soft or strength == "soft")
            relation = str(edge.get("relationship_name") or "").strip()
            item = ClosureItem(
                node_id=prereq_id,
                node_uid=str(node.get("uid") or "").strip(),
                node_name=str(node.get("name") or "").strip() or prereq_id,
                depth=item_depth,
                relation=relation,
                layer=edge_layer_of(edge),
                review_status=review_status_of(edge),
                description=str(edge.get("description") or "").strip(),
                evidence_text=evidence_of(edge),
                evidence_chunk_id=str(edge.get("source_chunk_id") or "").strip(),
                relation_kind=strength,
                path_soft=item_soft,
            )
            existing = best.get(prereq_id)
            better = (
                existing is None
                or item_depth < existing.depth
                or (
                    item_depth == existing.depth
                    and existing.path_soft
                    and not item_soft
                )
                or (
                    item_depth == existing.depth
                    and existing.path_soft == item_soft
                    and RELATION_PRIORITY.get(relation, 9)
                    < RELATION_PRIORITY.get(existing.relation, 9)
                )
            )
            if better:
                best[prereq_id] = item
                queue.append((prereq_id, item_depth, item_soft))
    return sorted(best.values(), key=lambda item: (item.depth, item.path_soft, item.node_name))


def classify_mastery(degree: float, answered: int) -> str:
    if int(answered or 0) <= 0:
        return "unseen"
    value = float(degree or 0.0)
    if value < 2.5:
        return "weak"
    if value < 3.5:
        return "developing"
    return "mastered"


def mastery_confidence(depth: int, status: str, answered: int,
                       *, path_soft: bool = False) -> str:
    if status != "weak":
        return "low"
    if depth == 1 and answered >= 2:
        confidence = "high"
    elif depth == 1 and answered == 1:
        confidence = "medium"
    elif depth == 2 and answered >= 2:
        confidence = "medium"
    else:
        confidence = "low"
    # 软先修（使用/基于）只作候选，不把置信度顶到 high。
    if path_soft and confidence == "high":
        return "medium"
    return confidence


def _mastery_index(rows: Iterable[Any]) -> tuple[dict[str, list[MasteryRow]], dict[str, list[MasteryRow]]]:
    by_uid: dict[str, list[MasteryRow]] = defaultdict(list)
    by_name: dict[str, list[MasteryRow]] = defaultdict(list)
    for row in rows or []:
        item = normalize_mastery_row(row)
        if item.node_uid:
            by_uid[item.node_uid].append(item)
        if item.node_name:
            by_name[item.node_name].append(item)
    return by_uid, by_name


def _unique_rows(rows: Iterable[MasteryRow]) -> list[MasteryRow]:
    unique: dict[str, MasteryRow] = {}
    for row in rows:
        key = row.node_uid or row.node_name
        unique[key] = row
    return list(unique.values())


def mastery_for(
    item: ClosureItem,
    by_uid: dict[str, list[MasteryRow]],
    by_name: dict[str, list[MasteryRow]],
) -> dict[str, Any]:
    rows = _unique_rows(by_uid.get(item.node_uid, [])) if item.node_uid else []
    if not rows:
        rows = _unique_rows(by_name.get(item.node_name, []))
    if len(rows) > 1:
        return {
            "degree": 0.0, "answered": 0, "last_answered_at": None,
            "status": "ambiguous", "candidates": [
                {"node_uid": row.node_uid, "node_name": row.node_name,
                 "degree": row.degree, "answered": row.answered}
                for row in rows
            ],
        }
    if not rows:
        return {"degree": 0.0, "answered": 0, "last_answered_at": None, "status": "unseen"}
    row = rows[0]
    return {
        "degree": row.degree,
        "answered": row.answered,
        "last_answered_at": _iso(row.last_answered_at),
        "status": classify_mastery(row.degree, row.answered),
    }


def relevance_for(focus: str | None, item: ClosureItem, current_name: str) -> str:
    keywords = FOCUS_RELEVANCE.get(str(focus or "").strip(), frozenset())
    haystack = " ".join(filter(None, (
        item.node_name, current_name, item.description, item.evidence_text,
    )))
    if not haystack.strip():
        return "unknown"
    if not keywords:
        return "related"
    lowered = haystack.lower()
    return "direct" if any(keyword.lower() in lowered for keyword in keywords) else "related"


def build_why_where(
    item: ClosureItem,
    *,
    current_name: str,
    focus: str | None,
    step: int | None,
    field: str | None,
    chosen: str | None,
    expected: str | None,
) -> tuple[dict, dict, dict]:
    why_text = item.evidence_text or item.description
    why = {"available": bool(why_text), "text": why_text}

    if step is not None and field:
        chosen_text = "未记录" if chosen in (None, "") else str(chosen)
        expected_text = "未记录" if expected in (None, "") else str(expected)
        where_text = (
            f"第 {step} 步的 {field} 记为 {chosen_text}，按复算应为 {expected_text}；"
            f"这里用到的是“{item.node_name}”（当前知识点：{current_name}）。"
        )
        where = {"available": True, "text": where_text}
    else:
        where = {"available": False, "text": ""}

    what_if_text = FOCUS_WHAT_IF.get(str(focus or "").strip(), "")
    what_if = {
        "available": bool(what_if_text),
        "text": what_if_text if what_if_text else "当前错因没有登记的后果模式，不补写。",
    }
    return why, where, what_if


def probe_for(item: ClosureItem, probes: dict[str, dict] | None) -> dict[str, Any]:
    if not probes:
        return {"available": False}
    probe = probes.get(item.node_uid) or probes.get(item.node_name)
    if not isinstance(probe, dict) or not probe:
        return {"available": False}
    return {"available": True, **probe}


def rank_gaps(gaps: list[dict]) -> list[dict]:
    return sorted(gaps, key=lambda gap: (
        RELEVANCE_ORDER.get(gap.get("relevance", "unknown"), 9),
        STATUS_ORDER.get((gap.get("mastery") or {}).get("status", "ambiguous"), 9),
        STRENGTH_ORDER.get(gap.get("strength", "hard"), 9),
        int(gap.get("depth") or 0),
        float((gap.get("mastery") or {}).get("degree") or 0.0),
        str(gap.get("node_name") or ""),
    ))


def _decision_key(gap: dict) -> tuple:
    mastery = gap.get("mastery") or {}
    return (
        STRENGTH_ORDER.get(gap.get("strength", "hard"), 9),
        int(gap.get("depth") or 0),
        CONFIDENCE_ORDER.get(gap.get("confidence", "low"), 9),
        float(mastery.get("degree") or 0.0),
        str(gap.get("node_name") or ""),
    )


def _direct_tier(gaps: list[dict], strength: str) -> list[dict]:
    return [
        gap for gap in gaps
        if gap.get("relevance") == "direct"
        and gap.get("strength", "hard") == strength
    ]


def _decision_payload(recommended: str, reason: str, fallback: str,
                      top: dict | None = None) -> dict[str, Any]:
    payload = {
        "recommended": recommended,
        "reason": reason,
        "current_action": "keep_current",
        "fallback": fallback,
    }
    if top:
        payload.update({
            "node_uid": top.get("node_uid"),
            "node_name": top.get("node_name"),
            "strength": top.get("strength", "hard"),
            "depth": top.get("depth"),
            "relation": top.get("relation"),
        })
    return payload


def decide(gaps: list[dict], focus: str | None) -> dict[str, Any]:
    # 硬先修优先：硬候选未确认时不跳到软先修判薄弱；硬候选全掌握时才看软候选。
    for tier in (_direct_tier(gaps, "hard"), _direct_tier(gaps, "soft")):
        if not tier:
            continue
        weak = [gap for gap in tier if (gap.get("mastery") or {}).get("status") == "weak"]
        if weak:
            top = sorted(weak, key=_decision_key)[0]
            mastery = top.get("mastery") or {}
            prefix = "软先修" if top.get("strength") == "soft" else "直接相关的先修"
            reason = (
                f"{prefix}“{top.get('node_name')}”掌握度 {mastery.get('degree')}/5，"
                f"答过 {mastery.get('answered')} 次，状态 {mastery.get('status')}，"
                f"置信 {top.get('confidence')}"
                + (f"；当前错因 {focus}" if focus else "")
                + "。"
            )
            probe = top.get("probe") or {}
            if probe.get("available") and top.get("confidence") in {"high", "medium"}:
                return _decision_payload(
                    "probe_prerequisite", reason + "有一道前置检查题，先验证假设。",
                    "若检查题不可用，继续当前补练。", top,
                )
            return _decision_payload(
                "review_prerequisite", reason + "没有可用检查题，建议回看或补练前置。",
                "继续当前补练，不硬判根因。", top,
            )
        unseen = [gap for gap in tier if (gap.get("mastery") or {}).get("status") == "unseen"]
        if unseen:
            top = sorted(unseen, key=_decision_key)[0]
            has_probe = any((gap.get("probe") or {}).get("available") for gap in unseen)
            return _decision_payload(
                "explain_only",
                "前置还没有作答记录，只能算“未确认”；" + (
                    "可询问是否先做一道检查题。" if has_probe else "没有可用检查题，不判薄弱。"
                ),
                "学生确认后只发一道检查题，不写掌握度。", top,
            )
        developing = [
            gap for gap in tier
            if (gap.get("mastery") or {}).get("status") == "developing"
        ]
        if developing:
            top = sorted(developing, key=_decision_key)[0]
            return _decision_payload(
                "explain_only", "前置在发展中，先解释关联，不直接判薄弱或停当前补练。",
                "继续当前补练，观察后续作答。", top,
            )
    return _decision_payload(
        "keep_current", "没有直接相关且薄弱的前置候选。", "继续当前教学动作。",
    )


def build_prerequisite_gap(
    *,
    current_uid: str | None,
    current_name: str | None = None,
    section_uid: str | None = None,
    focus: str | None = None,
    step: int | None = None,
    field: str | None = None,
    chosen: str | None = None,
    expected: str | None = None,
    nodes: Iterable[dict],
    edges: Iterable[dict],
    mastery_rows: Iterable[Any],
    max_depth: int = 2,
    probes: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """构建先修缺口结果；返回可直接 JSON 序列化的字典。"""
    depth_limit = max(1, min(MAX_DEPTH, int(max_depth or 2)))
    by_id, _, _ = _node_maps(nodes)
    current, status = _resolve_current(nodes, current_uid, current_name)
    current_name_text = str((current or {}).get("name") or current_name or "").strip()
    current_uid_text = str((current or {}).get("uid") or current_uid or "").strip()
    current_payload = {
        "node_uid": current_uid_text or None,
        "node_name": current_name_text,
        "section_uid": section_uid,
        "focus": focus,
        "step": step,
        "field": field,
    }
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "current": current_payload,
        "status": status,
        "message": "",
        "gaps": [],
        "decision": {
            "recommended": "keep_current",
            "reason": "",
            "current_action": "keep_current",
            "fallback": "继续当前教学动作。",
        },
        "writes_mastery": False,
        "limits": {
            "max_depth": depth_limit,
            "trusted_edges_only": True,
            "unseen_is_not_weak": True,
            "hard_relations": sorted(PREREQ_RELATIONS),
            "soft_relations": sorted(SOFT_PREREQUISITE_RELATIONS),
        },
    }
    if status == "ambiguous":
        result["message"] = "图谱里有同名节点或 UID 冲突，先核对是哪一个，不推断先修。"
        result["decision"]["reason"] = result["message"]
        return result
    if status != "ok" or current is None:
        result["status"] = "identity_unresolved"
        result["message"] = "当前知识点的身份待核对，先不推断先修。"
        result["decision"]["reason"] = result["message"]
        return result

    closure = upstream_closure(
        str(current.get("id") or ""), edges, by_id, max_depth=depth_limit,
    )
    if not closure:
        result["status"] = "no_prerequisite_edges"
        result["message"] = "教材里没有登记这条先修关系，不推断。"
        result["decision"]["reason"] = result["message"]
        return result

    by_uid, by_name = _mastery_index(mastery_rows)
    gaps: list[dict] = []
    for item in closure:
        mastery = mastery_for(item, by_uid, by_name)
        relevance = relevance_for(focus, item, current_name_text)
        confidence = mastery_confidence(
            item.depth, mastery["status"], int(mastery["answered"]),
            path_soft=item.path_soft,
        )
        why, where, what_if = build_why_where(
            item, current_name=current_name_text, focus=focus,
            step=step, field=field, chosen=chosen, expected=expected,
        )
        gaps.append({
            "node_uid": item.node_uid,
            "node_name": item.node_name,
            "depth": item.depth,
            "relation": item.relation,
            "relation_kind": item.relation_kind,
            "strength": "soft" if item.path_soft else "hard",
            "path_soft": item.path_soft,
            "layer": item.layer,
            "review_status": item.review_status,
            "evidence": {
                "text": item.evidence_text,
                "chunk_id": item.evidence_chunk_id or None,
            },
            "mastery": mastery,
            "confidence": confidence,
            "relevance": relevance,
            "why": why,
            "where": where,
            "what_if_missing": what_if,
            "probe": probe_for(item, probes),
        })

    gaps = rank_gaps(gaps)
    result["gaps"] = gaps
    result["decision"] = decide(gaps, focus)
    return result

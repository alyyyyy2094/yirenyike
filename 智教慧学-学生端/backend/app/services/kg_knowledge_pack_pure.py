"""知识图谱小包 ``knowledge-pack.v1`` 纯函数构建器。

输入是已从当前图取出的节点/边/掌握度/检查题描述与 AI 先修闭包结果，
不连数据库、不读配置、不调用模型。先修闭包由 AI ``/kg/prerequisite-gap``
计算后传入 :func:`prerequisite_gap.build_prerequisite_gap`；关系展示复用
:mod:`kg_relations`，本模块不另写第二套闭包或归一化。
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable

from app.services.kg_relations import (
    FACT_LAYER,
    BACKBONE_LAYER,
    edge_layer_of,
    evidence_of,
)
from app.services.learning_target_service import build_index, direct_sections
from app.services.prerequisite_gap import (
    EXCLUDED_NODE_TYPES,
    build_prerequisite_gap,
    mastery_for_node,
    mastery_index,
    node_maps,
    resolve_current_node,
    resolve_node_by_text,
)

SCHEMA_VERSION = "knowledge-pack.v1"
MAX_DEPTH = 2
MAX_UPSTREAM = 5
MAX_NEIGHBORS = 5
MAX_MICRO_TOPICS = 3
MAX_ACTIONS = 6
MAX_JSON_BYTES = 6144
MAX_DESCRIPTION_CHARS = 160
MAX_CARD_SUMMARY_CHARS = 100
MAX_COMMON_ERROR_CHARS = 70
MAX_EXAM_TIP_CHARS = 60
MAX_PROSE_CHARS = 130
MAX_QUOTE_CHARS = 110

ALLOWED_ACTION_ORDER = (
    "explain", "contrast", "prerequisite", "practice", "predict", "recalculate",
)
NEIGHBOR_LAYERS = frozenset({BACKBONE_LAYER, FACT_LAYER})
CARD_FULL_TYPES = frozenset({
    "Concept", "Algorithm", "DataStructure", "Protocol", "Principle", "Technology",
})
CARD_LIGHT_ROLES = frozenset({"section", "note", "alias", "category", "external", "unattached"})
_SECTION_CODE = re.compile(r"^(\d+\.\d+)(?:\s|$)")


def pack_bytes(pack: dict[str, Any]) -> int:
    """按合同口径计算 JSON 字节数（ensure_ascii=False，默认分隔符）。"""
    return len(json.dumps(pack, ensure_ascii=False).encode("utf-8"))


def _text(value: Any, limit: int | None = None) -> str:
    text = str(value or "").strip()
    return text[:limit] if limit is not None else text


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


def parse_fact_cards(node: dict[str, Any] | None) -> list[dict[str, Any]]:
    """读取节点上的事实卡列表；坏数据按无卡处理，不猜内容。"""
    if not isinstance(node, dict):
        return []
    raw = node.get("fact_cards")
    if raw is None:
        raw = node.get("cards")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return []
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, dict)]


def card_tier_for(node: dict[str, Any] | None, cards: list[dict[str, Any]]) -> str:
    """返回 full / light / none；兼容 PR1 前的旧卡（无 card_tier 字段）。"""
    if not cards:
        return "none"
    explicit = str(cards[0].get("card_tier") or "").strip().lower()
    if explicit in {"full", "light"}:
        return explicit
    node = node or {}
    role = str(node.get("node_role") or "").strip().lower()
    node_type = str(node.get("type") or "").strip()
    if node_type == "Chapter" or role in CARD_LIGHT_ROLES:
        return "light"
    if node_type in CARD_FULL_TYPES:
        return "full"
    return "light"


def _verified_quote(
    quote: str, chunk_id: Any, chunk_texts: dict[str, str] | None, *,
    require_chunk: bool = True,
) -> bool:
    """仅当引文能作为 chunk 原文子串核验时才算 quoted。

    测试/离线纯函数可传 ``chunk_texts=None`` 表示未提供逐字校验数据时按
    “有引用文本且有 chunk_id”保守视为可用；服务端始终传真实切片文本。
    """
    text = _text(quote)
    if not text:
        return False
    cid = _text(chunk_id)
    if require_chunk and not cid:
        return False
    if chunk_texts is None:
        return True
    source = chunk_texts.get(cid)
    return bool(source) and text in source


def _edge_evidence(
    edge: dict[str, Any], chunk_texts: dict[str, str] | None,
) -> dict[str, Any]:
    full_quote = _text(evidence_of(edge))
    chunk_id = _text(edge.get("source_chunk_id"))
    if full_quote and _verified_quote(full_quote, chunk_id, chunk_texts):
        return {"status": "quoted", "quote": _quote_text(full_quote), "chunk_id": chunk_id,
                "_full_quote": full_quote}
    return {"status": "relation_only"}


def _quote_text(value: Any) -> str:
    """逐字证据的展示片段：只截取原文前缀，保持为原切片逐字子串。"""
    text = _text(value)
    return _truncate(text, MAX_QUOTE_CHARS) if text else ""


def _available_text(value: Any, limit: int = MAX_PROSE_CHARS) -> dict[str, Any]:
    record = value if isinstance(value, dict) else {}
    if record.get("available") is True:
        text = _text(record.get("text"))
        if text:
            return {"available": True, "text": _truncate(text, limit)}
    return {"available": False, "text": ""}


def _mastery_confidence(status: str, answered: Any) -> str:
    if status in {"unseen", "ambiguous"}:
        return "none"
    try:
        count = int(answered or 0)
    except (TypeError, ValueError):
        count = 0
    if count >= 2:
        return "high"
    if count == 1:
        return "medium"
    return "low"


def _project_mastery(mastery: Any, *, confidence: str | None = None) -> dict[str, Any]:
    item = mastery if isinstance(mastery, dict) else {}
    status = str(item.get("status") or "unseen").strip() or "unseen"
    if status == "ambiguous":
        return {"status": "ambiguous", "degree": None, "answered": None, "confidence": "none"}
    answered = int(item.get("answered") or 0)
    degree = item.get("degree")
    if status == "unseen" or answered <= 0:
        degree = None
    elif isinstance(degree, (int, float)):
        degree = round(float(degree), 2)
    else:
        degree = None
    return {
        "status": status,
        "degree": degree,
        "answered": answered,
        "confidence": (
            "none" if status in {"unseen", "ambiguous"}
            else (confidence or _mastery_confidence(status, answered))
        ),
    }


def _card_payload(
    node: dict[str, Any] | None,
    cards: list[dict[str, Any]],
    *,
    extended: bool = True,
    compact: bool = False,
) -> dict[str, Any]:
    tier = card_tier_for(node, cards)
    card = cards[0] if cards else {}
    if tier == "none":
        return {"tier": "none", "summary": "", "common_errors": [], "exam_tips": []}
    payload: dict[str, Any] = {
        "tier": tier,
        "summary": _text(card.get("summary"), MAX_CARD_SUMMARY_CHARS),
    }
    if tier == "full" and extended:
        payload["common_errors"] = [
            _text(item, MAX_COMMON_ERROR_CHARS) for item in (card.get("common_errors") or [])
            if _text(item)
        ][:(2 if compact else 4)]
        payload["exam_tips"] = [
            _text(item, MAX_EXAM_TIP_CHARS) for item in (card.get("exam_tips") or [])
            if _text(item)
        ][:(1 if compact else 3)]
    else:
        payload["common_errors"] = []
        payload["exam_tips"] = []
    return payload


def _card_quote(
    cards: list[dict[str, Any]], chunk_texts: dict[str, str] | None,
) -> dict[str, Any] | None:
    if not cards:
        return None
    evidence = cards[0].get("evidence")
    if not isinstance(evidence, list):
        return None
    for entry in evidence:
        if not isinstance(entry, dict):
            continue
        quote = _text(entry.get("quote"))
        chunk_id = _text(entry.get("chunk_id"))
        if quote and _verified_quote(quote, chunk_id, chunk_texts):
            return {"quote": quote, "chunk_id": chunk_id}
    return None


def _section_context(
    nodes: list[dict[str, Any]], edges: list[dict[str, Any]],
    node: dict[str, Any], requested_uid: str | None,
) -> tuple[str | None, str | None]:
    """返回 (section_uid, section_code)，只认直接包含关系，缺失时不猜。"""
    section_uid = None
    section_name = ""
    try:
        index = build_index({"nodes": nodes, "edges": edges})
        sections = direct_sections(index, node)
        if len(sections) == 1:
            section_uid = _text(sections[0].get("uid")) or _text(sections[0].get("id")) or None
            section_name = _text(sections[0].get("name"))
    except Exception:  # noqa: BLE001 — 老图/测试夹具没有包含边时退回节点属性
        section_uid, section_name = None, ""
    if not section_name:
        section_name = _text(node.get("primary_section_uid"))
    if not section_uid:
        section_uid = requested_uid or (_text(node.get("primary_section_uid")) or None)
    match = _SECTION_CODE.match(section_name)
    if match:
        return section_uid, match.group(1)
    return section_uid, None


def _node_identity_lookup(
    nodes: Iterable[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_uid: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    _, uid_groups, name_groups = node_maps(nodes)
    for uid, rows in uid_groups.items():
        if len(rows) == 1:
            by_uid[uid] = rows[0]
    for name, rows in name_groups.items():
        if len(rows) == 1:
            by_name[name] = rows[0]
    return by_uid, by_name


def _find_node(
    uid: str | None, name: str | None,
    by_uid: dict[str, dict[str, Any]], by_name: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if uid and uid in by_uid:
        return by_uid[uid]
    if name and name in by_name:
        return by_name[name]
    return None


def _node_excluded(node: dict[str, Any]) -> bool:
    node_type = str(node.get("type") or "").strip().lower()
    role = str(node.get("node_role") or "").strip().lower()
    return node_type in EXCLUDED_NODE_TYPES or role in CARD_LIGHT_ROLES


def _counterparts(
    *,
    message: str,
    current_id: str,
    current_uid: str | None,
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    mastery_by_uid: dict[str, list[Any]],
    mastery_by_name: dict[str, list[Any]],
    chunk_texts: dict[str, str] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """对比问题里提到的其它图谱节点（最多 3 个）及其与当前点的关系/证据。

    只认图谱已有节点名（不造名字/节点）；没有直接边时 relation 为 null，
    供模型区分“图谱已登记关系”与“图谱未登记、需通用知识说明”。
    """
    text = _text(message)
    if not text:
        return [], []
    mentioned_names: list[tuple[int, dict[str, Any]]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_id = _text(node.get("id"))
        if not node_id or node_id == current_id or _node_excluded(node):
            continue
        name = _text(node.get("name"))
        if len(name) < 2 or name not in text or not _text(node.get("uid")):
            continue
        mentioned_names.append((len(name), node))
    # 从长到短取，去掉被更长节点名包含的噪声名（如“排序”之于“冒泡排序”、“算法”之于“KMP算法”）。
    mentioned: list[dict[str, Any]] = []
    seen: set[str] = set()
    longer: set[str] = set()
    current_name = next((_text(n.get("name")) for n in nodes if str(n.get("id") or "") == current_id), "")
    if current_name and current_name in text:
        longer.add(current_name)
    for _, node in sorted(mentioned_names, key=lambda pair: -pair[0]):
        node_id = _text(node.get("id"))
        name = _text(node.get("name"))
        if node_id in seen or any(name in other for other in longer):
            continue
        mentioned.append(node)
        seen.add(node_id)
        longer.add(name)
        if len(mentioned) >= 3:
            break
    counterparts: list[dict[str, Any]] = []
    refs: list[dict[str, Any]] = []
    for other in mentioned:
        other_id = _text(other.get("id"))
        other_uid = _text(other.get("uid")) or None
        other_name = _text(other.get("name")) or other_id
        best_edge = None
        best_score = None
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            source, target = str(edge.get("source") or ""), str(edge.get("target") or "")
            if {source, target} != {current_id, other_id}:
                continue
            layer = edge_layer_of(edge)
            if layer not in NEIGHBOR_LAYERS:
                continue
            evidence = _edge_evidence(edge, chunk_texts)
            score = (0 if layer == FACT_LAYER else 1,
                     0 if evidence["status"] == "quoted" else 1)
            if best_score is None or score < best_score:
                best_score = score
                best_edge = (edge, layer, evidence, "in" if target == current_id else "out")
        cards = parse_fact_cards(other)
        payload: dict[str, Any] = {
            "node_uid": other_uid,
            "node_name": other_name,
            "node_type": _text(other.get("type")) or None,
            "relation": None,
            "direction": None,
            "layer": None,
            "evidence_status": "none",
            "card_tier": card_tier_for(other, cards),
            "mastery": _project_mastery(
                mastery_for_node(other_uid, other_name, mastery_by_uid, mastery_by_name),
            ),
        }
        if best_edge is not None:
            edge, layer, evidence, direction = best_edge
            payload.update({
                "relation": _text(edge.get("relationship_name")),
                "direction": direction,
                "layer": layer,
                "evidence_status": evidence["status"],
            })
            if evidence["status"] == "quoted":
                refs.append({
                    "kind": "edge_quote", "node_uid": other_uid,
                    "quote": evidence["quote"], "chunk_id": evidence["chunk_id"],
                })
        counterparts.append(payload)
    return counterparts, refs


def _neighbor_candidates(
    *,
    current_id: str,
    edges: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    by_uid: dict[str, dict[str, Any]],
    by_name: dict[str, dict[str, Any]],
    mastery_by_uid: dict[str, list[Any]],
    mastery_by_name: dict[str, list[Any]],
    chunk_texts: dict[str, str] | None,
) -> list[dict[str, Any]]:
    candidates: dict[str, dict[str, Any]] = {}
    scores: dict[str, tuple[int, int, str, str]] = {}
    for edge in edges:
        if not isinstance(edge, dict):
            continue
        source, target = str(edge.get("source") or ""), str(edge.get("target") or "")
        if source != current_id and target != current_id:
            continue
        if source == target:
            continue
        layer = edge_layer_of(edge)
        if layer not in NEIGHBOR_LAYERS:
            continue
        direction = "in" if target == current_id else "out"
        neighbor_id = source if direction == "in" else target
        neighbor = nodes_by_id.get(neighbor_id)
        if not neighbor or _node_excluded(neighbor):
            continue
        if neighbor_id in candidates:
            continue
        uid = _text(neighbor.get("uid")) or None
        name = _text(neighbor.get("name")) or neighbor_id
        evidence = _edge_evidence(edge, chunk_texts)
        cards = parse_fact_cards(neighbor)
        mastery = _project_mastery(mastery_for_node(uid, name, mastery_by_uid, mastery_by_name))
        relation = _text(edge.get("relationship_name"))
        candidates[neighbor_id] = {
            "node_uid": uid,
            "node_name": name,
            "relation": relation,
            "direction": direction,
            "layer": layer,
            "evidence_status": evidence["status"],
            "card_tier": card_tier_for(neighbor, cards),
            "mastery": mastery,
        }
        scores[neighbor_id] = (
            0 if layer == FACT_LAYER else 1,
            0 if evidence["status"] == "quoted" else 1,
            name,
            relation,
        )
    ordered = sorted(candidates.items(), key=lambda item: scores[item[0]])
    return [candidates[key] for key, _ in ordered[:MAX_NEIGHBORS]]


def _micro_topics(
    *,
    resolved_links: dict[str, list[dict[str, Any]]] | None,
    current_uid: str | None,
    current_name: str,
    section_code: str | None,
    micro_topics: Iterable[Any] | None = None,
) -> list[dict[str, Any]]:
    if not resolved_links:
        return []
    registry: dict[str, Any] = {}
    if micro_topics is None:
        from app.services.learning_micro_topics import MICRO_TOPIC_BY_ID
        registry = dict(MICRO_TOPIC_BY_ID)
    else:
        for item in micro_topics:
            if isinstance(item, dict):
                registry[_text(item.get("id"))] = item
            else:
                registry[_text(getattr(item, "id", ""))] = item

    picked: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    for order, (micro_id, links) in enumerate(resolved_links.items()):
        topic = registry.get(micro_id)
        if topic is None:
            continue
        best_rank: tuple[int, int, int] | None = None
        link_status = ""
        for link in links or []:
            if not isinstance(link, dict):
                continue
            status = str(link.get("status") or "").strip()
            if status not in {"ok", "matched_by_name"}:
                continue
            matches_current = (
                (current_uid and link.get("node_uid") == current_uid)
                or (current_name and link.get("node_name") == current_name)
            )
            matches_section = bool(
                section_code and status == "ok"
                and str(link.get("section_code") or "") == section_code
            )
            if not matches_current and not matches_section:
                continue
            role_rank = 0 if str(link.get("role") or "") == "primary" else 1
            rank = (
                0 if matches_current else 2,
                0 if status == "ok" else 1,
                role_rank,
            )
            if best_rank is None or rank < best_rank:
                best_rank = rank
                link_status = status
        if best_rank is None or not link_status:
            continue
        if isinstance(topic, dict):
            label = _text(topic.get("label")) or micro_id
            misconceptions = topic.get("misconceptions") or []
        else:
            label = _text(getattr(topic, "label", "")) or micro_id
            misconceptions = getattr(topic, "misconceptions", ()) or ()
        items = []
        for misconception in misconceptions:
            if isinstance(misconception, dict):
                mid = _text(misconception.get("id"))
                claim = _text(misconception.get("claim"), 90)
                if mid and claim:
                    items.append({"id": mid, "claim": claim})
        picked.append(((*best_rank[:2], order), {
            "id": micro_id,
            "label": label,
            "link_status": link_status,
            "misconceptions": items,
        }))
    picked.sort(key=lambda item: item[0])
    return [item for _, item in picked[:MAX_MICRO_TOPICS]]


def allowed_actions_for(
    capability: str | None,
    allowed_action_names: Iterable[str] | None = None,
) -> list[str]:
    return _allowed_actions(capability, allowed_action_names)


def _allowed_actions(
    capability: str | None, allowed_action_names: Iterable[str] | None,
) -> list[str]:
    names = list(ALLOWED_ACTION_ORDER)
    if capability == "task":
        return []
    if allowed_action_names is not None:
        allowed = set(allowed_action_names)
        names = [name for name in names if name in allowed]
    return names[:MAX_ACTIONS]


def _prerequisite_payload(
    gap: dict[str, Any],
    *,
    by_uid: dict[str, dict[str, Any]],
    by_name: dict[str, dict[str, Any]],
    mastery_by_uid: dict[str, list[Any]],
    mastery_by_name: dict[str, list[Any]],
    chunk_texts: dict[str, str] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    uid = _text(gap.get("node_uid")) or None
    name = _text(gap.get("node_name"))
    node = _find_node(uid, name, by_uid, by_name)
    cards = parse_fact_cards(node)
    raw_evidence = gap.get("evidence") if isinstance(gap.get("evidence"), dict) else {}
    quote = _text(raw_evidence.get("text"))
    chunk_id = _text(raw_evidence.get("chunk_id"))
    if quote and _verified_quote(quote, chunk_id, chunk_texts):
        evidence = {"status": "quoted", "quote": _quote_text(quote), "chunk_id": chunk_id}
    else:
        evidence = {"status": "relation_only"}
    mastery = gap.get("mastery") if isinstance(gap.get("mastery"), dict) else {}
    projected_mastery = _project_mastery(
        mastery,
        confidence=_text(gap.get("confidence")) or None,
    )
    probe = gap.get("probe") if isinstance(gap.get("probe"), dict) else {}
    if probe.get("available") is True:
        probe_payload = {
            "status": "available",
            "topic_key": _text(probe.get("topic_key")) or None,
            "section_code": _text(probe.get("section_code")) or None,
        }
    else:
        probe_payload = {"status": "unavailable"}
    payload = {
        "node_uid": uid,
        "node_name": name,
        "depth": int(gap.get("depth") or 1),
        "relation": _text(gap.get("relation")),
        "relation_kind": _text(gap.get("relation_kind")) or "hard",
        "strength": _text(gap.get("strength")) or "hard",
        "layer": _text(gap.get("layer")),
        "review_status": _text(gap.get("review_status")),
        "evidence": evidence,
        "why": _available_text(gap.get("why")),
        "where": _available_text(gap.get("where")),
        "what_if_missing": _available_text(gap.get("what_if_missing")),
        "mastery": projected_mastery,
        "card": _card_payload(node, cards, compact=True),
        "probe": probe_payload,
    }
    card_quote = _card_quote(cards, chunk_texts)
    raw = {"node_uid": uid, "quote": quote if evidence["status"] == "quoted" else "",
           "chunk_id": chunk_id if evidence["status"] == "quoted" else "",
           "card_quote": card_quote}
    return payload, raw


def _empty_pack(course_id: int, status: str) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "course_id": course_id,
        "graph": {"name": "", "snapshot_version": "", "stale": None},
        "current": None,
        "prerequisites": [],
        "neighbors": [],
        "counterparts": [],
        "allowed_actions": [],
        "evidence_refs": [],
        "personal": None,
        "limits": {
            "max_depth": MAX_DEPTH,
            "max_upstream": MAX_UPSTREAM,
            "max_neighbors": MAX_NEIGHBORS,
            "max_micro_topics": MAX_MICRO_TOPICS,
            "max_actions": MAX_ACTIONS,
            "max_json_bytes": MAX_JSON_BYTES,
            "trusted_edges_only": True,
            "unseen_is_not_weak": True,
        },
    }


def empty_knowledge_pack(course_id: int, status: str = "graph_unavailable") -> dict[str, Any]:
    return _empty_pack(course_id, status)


def _trim_to_budget(pack: dict[str, Any]) -> dict[str, Any]:
    """按固定顺序裁剪直到满足 MAX_JSON_BYTES，不伪装证据状态。"""
    current = pack.get("current") or {}
    pack["current"] = current
    prerequisites: list[dict[str, Any]] = pack.setdefault("prerequisites", [])
    neighbors: list[dict[str, Any]] = pack.setdefault("neighbors", [])
    evidence_refs: list[dict[str, Any]] = pack.setdefault("evidence_refs", [])

    def prune_refs() -> None:
        kept = {current.get("node_uid")} if current.get("node_uid") else set()
        kept.update(item.get("node_uid") for item in prerequisites if item.get("node_uid"))
        kept.update(item.get("node_uid") for item in pack.get("neighbors") or [] if item.get("node_uid"))
        kept.update(item.get("node_uid") for item in pack.get("counterparts") or [] if item.get("node_uid"))
        pack["evidence_refs"] = [
            ref for ref in evidence_refs
            if not ref.get("node_uid") or ref.get("node_uid") in kept
        ]
        evidence_refs[:] = pack["evidence_refs"]

    if pack_bytes(pack) > MAX_JSON_BYTES:
        current["micro_topics"] = []
    if pack_bytes(pack) > MAX_JSON_BYTES:
        neighbors.clear()
        prune_refs()
    if pack_bytes(pack) > MAX_JSON_BYTES:
        for card in [current.get("card"), *(item.get("card") for item in prerequisites)]:
            if isinstance(card, dict):
                card.pop("common_errors", None)
                card.pop("exam_tips", None)
    if pack_bytes(pack) > MAX_JSON_BYTES:
        # 重排上游项：先裁掉最深/软先修，并同步删掉对应证据引用。
        order = sorted(
            list(prerequisites),
            key=lambda item: (
                -int(item.get("depth") or 0),
                0 if item.get("strength") == "soft" else 1,
            ),
            reverse=True,
        )
        for item in order:
            if pack_bytes(pack) <= MAX_JSON_BYTES:
                break
            if item in prerequisites:
                prerequisites.remove(item)
            prune_refs()
    if pack_bytes(pack) > MAX_JSON_BYTES:
        personal = pack.get("personal")
        if isinstance(personal, dict):
            attachments = personal.get("attachments")
            if isinstance(attachments, list):
                while attachments and pack_bytes(pack) > MAX_JSON_BYTES:
                    attachments.pop()
            wrong_nodes = personal.get("wrong_nodes")
            if isinstance(wrong_nodes, list):
                while wrong_nodes and pack_bytes(pack) > MAX_JSON_BYTES:
                    wrong_nodes.pop()
            if personal.get("status") == "ok" and not attachments and not wrong_nodes:
                personal["status"] = "none"
    if pack_bytes(pack) > MAX_JSON_BYTES:
        # 卡片扩展与上游项都裁完后仍超限时，只保留当前点最小信息与最少引用。
        pack["evidence_refs"] = [
            ref for ref in pack["evidence_refs"] if ref.get("kind") == "edge_quote"
        ][:2]
    if pack_bytes(pack) > MAX_JSON_BYTES:
        card = current.get("card") if isinstance(current.get("card"), dict) else {}
        card.pop("common_errors", None)
        card.pop("exam_tips", None)
        if isinstance(card.get("summary"), str):
            card["summary"] = _truncate(card["summary"], 120)
    if pack_bytes(pack) > MAX_JSON_BYTES:
        pack["evidence_refs"] = []
    while pack_bytes(pack) > MAX_JSON_BYTES and int(current.get("description") and len(current["description"]) or 0) > 40:
        current["description"] = _truncate(str(current.get("description") or ""), max(40, len(str(current.get("description") or "")) // 2))
    if pack_bytes(pack) > MAX_JSON_BYTES:
        card = current.get("card") if isinstance(current.get("card"), dict) else {}
        if isinstance(card.get("summary"), str):
            card["summary"] = _truncate(card["summary"], 60)
        current["description"] = _truncate(str(current.get("description") or ""), 80)
    return pack


def _build_pack_and_gap(
    *,
    course_id: int,
    graph: dict[str, Any] | None,
    nodes: Iterable[dict[str, Any]],
    edges: Iterable[dict[str, Any]],
    current_uid: str | None = None,
    current_name: str | None = None,
    section_uid: str | None = None,
    focus: str | None = None,
    step: int | None = None,
    field: str | None = None,
    chosen: str | None = None,
    expected: str | None = None,
    message: str = "",
    mastery_rows: Iterable[dict[str, Any]] | None = None,
    probes: dict[str, dict[str, Any]] | None = None,
    prerequisite_closure: dict[str, Any] | None = None,
    resolved_links: dict[str, list[dict[str, Any]]] | None = None,
    chunk_texts: dict[str, str] | None = None,
    capability: str | None = None,
    allowed_action_names: Iterable[str] | None = None,
    max_depth: int = MAX_DEPTH,
    micro_topics: Iterable[Any] | None = None,
    apply_budget: bool = True,
    personal: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    node_list = [node for node in (nodes or []) if isinstance(node, dict)]
    edge_list = [edge for edge in (edges or []) if isinstance(edge, dict)]
    if not node_list:
        return _empty_pack(course_id, "graph_unavailable"), None

    node, status = resolve_current_node(node_list, current_uid, current_name)
    if node is None and not current_uid and not current_name and message:
        node = resolve_node_by_text(node_list, message)
        status = "ok" if node is not None else "identity_unresolved"
    if node is None:
        pack = _empty_pack(course_id, status if status in {"ambiguous", "identity_unresolved"} else "identity_unresolved")
        pack["graph"] = dict(graph or {"name": "", "snapshot_version": "", "stale": None})
        return pack, None

    current_id = str(node.get("id") or "").strip()
    uid = _text(node.get("uid")) or None
    name = _text(node.get("name")) or current_id
    section_uid_value, section_code = _section_context(node_list, edge_list, node, section_uid)
    by_uid, by_name = _node_identity_lookup(node_list)
    by_id, _, _ = node_maps(node_list)
    mastery_by_uid, mastery_by_name = mastery_index(mastery_rows or [])
    depth_limit = max(1, min(MAX_DEPTH, int(max_depth or MAX_DEPTH)))

    closure_result = prerequisite_closure
    if not isinstance(closure_result, dict):
        closure_result = {
            "schema_version": "prerequisite-closure.v1",
            "status": "ok" if uid else "identity_unresolved",
            "message": "",
            "current": {"node_id": current_id, "node_uid": uid, "node_name": name},
            "closure": [],
        }
    gap = build_prerequisite_gap(
        closure_result=closure_result, section_uid=section_uid_value, focus=focus,
        step=step, field=field, chosen=chosen, expected=expected,
        mastery_rows=mastery_rows or [], max_depth=depth_limit, probes=probes or {},
    )
    gap["course_id"] = course_id
    gap["graph"] = dict(graph or {"name": "", "snapshot_version": "", "stale": None})

    current_cards = parse_fact_cards(node)
    current_mastery = _project_mastery(
        mastery_for_node(uid, name, mastery_by_uid, mastery_by_name),
    )
    current_payload: dict[str, Any] = {
        "node_uid": uid,
        "node_name": name,
        "node_type": _text(node.get("type")) or None,
        "section_uid": section_uid_value,
        "section_code": section_code,
        "description": _text(node.get("description"), MAX_DESCRIPTION_CHARS),
        "mastery": current_mastery,
        "card": _card_payload(node, current_cards),
        "micro_topics": _micro_topics(
            resolved_links=resolved_links, current_uid=uid, current_name=name,
            section_code=section_code, micro_topics=micro_topics,
        ),
    }

    prerequisites: list[dict[str, Any]] = []
    prerequisite_raws: list[dict[str, Any]] = []
    for item in (gap.get("gaps") or [])[:MAX_UPSTREAM]:
        if not isinstance(item, dict):
            continue
        payload, raw = _prerequisite_payload(
            item, by_uid=by_uid, by_name=by_name,
            mastery_by_uid=mastery_by_uid, mastery_by_name=mastery_by_name,
            chunk_texts=chunk_texts,
        )
        prerequisites.append(payload)
        if raw:
            prerequisite_raws.append(raw)

    neighbors = _neighbor_candidates(
        current_id=current_id, edges=edge_list, nodes_by_id=by_id,
        by_uid=by_uid, by_name=by_name,
        mastery_by_uid=mastery_by_uid, mastery_by_name=mastery_by_name,
        chunk_texts=chunk_texts,
    )
    counterparts, counterpart_refs = _counterparts(
        message=message, current_id=current_id, current_uid=uid,
        nodes=node_list, edges=edge_list,
        mastery_by_uid=mastery_by_uid, mastery_by_name=mastery_by_name,
        chunk_texts=chunk_texts,
    )

    evidence_refs: list[dict[str, Any]] = []

    def add_ref(kind: str, node_uid: str | None, quote: str, chunk_id: str) -> None:
        quote = _quote_text(quote)
        if not quote or not chunk_id:
            return
        evidence_refs.append({
            "id": f"ev:{len(evidence_refs) + 1}",
            "kind": kind,
            "node_uid": node_uid,
            "quote": quote,
            "chunk_id": chunk_id,
        })

    for item, raw in zip(prerequisites, prerequisite_raws):
        if item["evidence"].get("status") == "quoted":
            add_ref("edge_quote", item.get("node_uid"), raw.get("quote", ""), raw.get("chunk_id", ""))
    for ref in counterpart_refs:
        add_ref(ref["kind"], ref.get("node_uid"), ref.get("quote", ""), ref.get("chunk_id", ""))
    current_card_quote = _card_quote(current_cards, chunk_texts)
    if current_card_quote:
        add_ref("card_quote", uid, current_card_quote["quote"], current_card_quote["chunk_id"])
    for raw in prerequisite_raws:
        card_quote = raw.get("card_quote")
        if card_quote:
            add_ref("card_quote", raw.get("node_uid"), card_quote["quote"], card_quote["chunk_id"])

    pack = {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "course_id": course_id,
        "graph": dict(graph or {"name": "", "snapshot_version": "", "stale": None}),
        "current": current_payload,
        "prerequisites": prerequisites,
        "neighbors": neighbors,
        "counterparts": counterparts,
        "allowed_actions": _allowed_actions(capability, allowed_action_names),
        "evidence_refs": evidence_refs,
        "personal": personal,
        "limits": {
            "max_depth": MAX_DEPTH,
            "max_upstream": MAX_UPSTREAM,
            "max_neighbors": MAX_NEIGHBORS,
            "max_micro_topics": MAX_MICRO_TOPICS,
            "max_actions": MAX_ACTIONS,
            "max_json_bytes": MAX_JSON_BYTES,
            "trusted_edges_only": True,
            "unseen_is_not_weak": True,
        },
    }
    if apply_budget:
        _trim_to_budget(pack)
    return pack, gap


def build_knowledge_pack(**kwargs: Any) -> dict[str, Any]:
    """构建小包并返回合同 JSON；大小不超过 MAX_JSON_BYTES。"""
    pack, _ = _build_pack_and_gap(**kwargs)
    return pack


def build_knowledge_pack_and_gap(**kwargs: Any) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """同一次计算返回小包与 prerequisite-gap.v1 结果，避免两处重复算闭包。"""
    return _build_pack_and_gap(**kwargs)

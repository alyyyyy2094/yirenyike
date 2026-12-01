"""章节归属只读派生：规范章、笔记/专题、普通小节，以及知识点主归属。

只读模块：不写数据库、不改 AGE。新图在落库前可用 :func:`apply_primary_sections`
把派生结果写进节点属性；存量图在读口用 :func:`derive_primary_sections` 现算，
因此不依赖迁移即可先验证归属口径。

口径：
- 规范章：``第N章`` 或 ``N.N`` 形式；
- 根章：没有父章的章节点（通常是“数据结构”）；
- 笔记/专题：名字含“笔记/专题/结语/我的”，不参与主归属竞争；
- 普通小节：非规范名但能沿“包含”链上溯到规范章；
- 未挂接：非规范名且上溯不到规范章。
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from app.kg_pipeline.edge_relations import expand_edges

_UNORDERED = 10**9
_CANON_RE = re.compile(r"^\s*(?:第\s*(\d+)\s*章|(\d+)(?:\.\d+)*)")
_NOTE_HINTS = ("笔记", "专题", "结语", "我的")


def chapter_order(name: str) -> int:
    """教材序：``第N章`` 优先，``N.N`` 次之；无编号靠后。"""
    match = _CANON_RE.match(name or "")
    if not match:
        return _UNORDERED
    return int(match.group(1) or match.group(2))


def is_canonical_chapter(name: str) -> bool:
    return chapter_order(name) != _UNORDERED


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
    return expand_edges(result)


def _name(node: dict[str, Any], fallback: str = "") -> str:
    return str(node.get("name") or fallback or node.get("id") or "")


def derive_primary_sections(
    nodes: Any,
    edges: Iterable[Any],
) -> dict[str, dict[str, Any]]:
    """返回每个节点的 ``chapter_kind`` / ``primary_section_uid`` / ``primary_chapter_uid``。

    纯函数，不修改输入；同一张图重复调用结果稳定。
    """
    node_map = _node_map(nodes)
    edge_list = _edge_list(edges)
    chapter_ids = {
        nid for nid, node in node_map.items()
        if str(node.get("type") or "") == "Chapter"
    }

    parents: dict[str, set[str]] = {cid: set() for cid in chapter_ids}
    for edge in edge_list:
        if edge.get("relationship_name") != "包含":
            continue
        source, target = edge["source"], edge["target"]
        if source in chapter_ids and target in chapter_ids and source != target:
            parents[target].add(source)

    def parent_key(cid: str) -> tuple[int, int, str]:
        node = node_map.get(cid, {})
        name = _name(node, cid)
        return (
            0 if is_canonical_chapter(name) else 1,
            chapter_order(name),
            name,
        )

    def ancestors(cid: str) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        current = cid
        while current and current not in seen:
            seen.add(current)
            result.append(current)
            candidates = sorted(parents.get(current, ()), key=parent_key)
            current = candidates[0] if candidates else ""
        return result

    roots = sorted(
        (cid for cid in chapter_ids if not parents.get(cid)),
        key=lambda cid: (0 if _name(node_map[cid], cid) == "数据结构" else 1,
                         _name(node_map[cid], cid), cid),
    )
    root = roots[0] if roots else None

    def canonical_ancestor(cid: str) -> str | None:
        for ancestor in ancestors(cid):
            if is_canonical_chapter(_name(node_map.get(ancestor, {}), ancestor)):
                return ancestor
        return None

    def top_chapter(cid: str) -> str | None:
        canonical = [
            ancestor for ancestor in ancestors(cid)
            if is_canonical_chapter(_name(node_map.get(ancestor, {}), ancestor))
        ]
        return canonical[-1] if canonical else None

    result: dict[str, dict[str, Any]] = {}
    for nid, node in node_map.items():
        if nid not in chapter_ids:
            continue
        name = _name(node, nid)
        canonical = canonical_ancestor(nid)
        if nid == root:
            kind = "root"
        elif is_canonical_chapter(name):
            kind = "canonical"
        elif any(hint in name for hint in _NOTE_HINTS):
            kind = "note"
        elif canonical:
            kind = "section"
        else:
            kind = "unattached"
        top = top_chapter(nid)
        result[nid] = {
            "chapter_kind": kind,
            "primary_section_uid": canonical,
            "primary_section_name": _name(node_map[canonical], canonical) if canonical else None,
            "primary_chapter_uid": top,
            "primary_chapter_name": _name(node_map[top], top) if top else None,
        }

    # 直接“骨架章 --包含--> 知识点”的锚点；section/note 是主题标题，
    # 不参与主归属竞争（它们仍可沿包含链上溯到规范章）。
    def is_primary_anchor_source(cid: str) -> bool:
        return is_canonical_chapter(_name(node_map.get(cid, {}), cid)) or cid == root

    anchors: dict[str, set[str]] = {}
    for edge in edge_list:
        if edge.get("relationship_name") != "包含":
            continue
        if str(edge.get("anchor_role") or "") == "mention":
            continue
        source, target = edge["source"], edge["target"]
        if source in chapter_ids and target not in chapter_ids and is_primary_anchor_source(source):
            anchors.setdefault(target, set()).add(source)

    for nid, node in node_map.items():
        if nid in chapter_ids:
            continue
        explicit = str(node.get("primary_section_uid") or "").strip()
        best: str | None = None
        if explicit and explicit in chapter_ids:
            best = canonical_ancestor(explicit) or explicit
        if not best:
            candidates: list[str] = []
            for anchor in anchors.get(nid, ()):
                canonical = canonical_ancestor(anchor)
                if canonical:
                    candidates.append(canonical)
            unique = {candidate for candidate in candidates if candidate in chapter_ids}
            if unique:
                best = sorted(
                    unique,
                    key=lambda cid: (chapter_order(_name(node_map.get(cid, {}), cid)),
                                     _name(node_map.get(cid, {}), cid), cid),
                )[0]
        if not best:
            result[nid] = {
                "chapter_kind": None,
                "primary_section_uid": None,
                "primary_section_name": None,
                "primary_chapter_uid": None,
                "primary_chapter_name": None,
            }
            continue
        top = top_chapter(best)
        result[nid] = {
            "chapter_kind": None,
            "primary_section_uid": best,
            "primary_section_name": _name(node_map.get(best, {}), best),
            "primary_chapter_uid": top,
            "primary_chapter_name": _name(node_map[top], top) if top else None,
        }
    return result


def apply_primary_sections(graph: Any) -> dict[str, dict[str, Any]]:
    """把派生归属写进内存图节点属性（不落库），返回派生结果。"""
    nodes = [
        {"id": nid, **dict(attrs)}
        for nid, attrs in graph.nodes(data=True)
    ]
    edges = [
        {"source": source, "target": target, **dict(attrs)}
        for source, target, attrs in graph.edges(data=True)
    ]
    derived = derive_primary_sections(nodes, edges)
    for nid, info in derived.items():
        if nid not in graph:
            continue
        for key in ("chapter_kind", "primary_section_uid", "primary_chapter_uid"):
            graph.nodes[nid][key] = info.get(key)
    return derived

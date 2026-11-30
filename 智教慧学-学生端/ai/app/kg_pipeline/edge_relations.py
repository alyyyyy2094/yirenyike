"""同一对节点多关系的过渡表示与读写辅助。

背景：建图中间表示仍是 ``nx.DiGraph``（每对端点最多一条边），但业务上同一对
知识点可能既“包含”又“依赖”。直接按 ``(source, target)`` 覆盖会静默丢关系。
过渡期不引入 ``MultiDiGraph``：一条网络边保留主关系字段，同时用 ``relations``
列表保存该端点的全部关系；写入 AGE 时序列化为 JSON 字符串属性，读口解析后
以 ``relations`` 数组返回。需要全部语义的消费方用 :func:`expand_edges` 展开。

等边合同 v2 落地后，可把 ``relations`` 升级为独立边/独立表；本模块的
``relations_of`` / ``expand_edges`` 可继续作为兼容读层。
"""

from __future__ import annotations

import json
from typing import Any, Iterable

RELATIONS_KEY = "relations"


def _text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else str(value)


def relation_entry(relationship_name: str, description: Any = "", **extra: Any) -> dict[str, Any]:
    """构造一条关系条目。关系名去首尾空白，描述统一为字符串。"""
    entry: dict[str, Any] = {
        "relationship_name": _text(relationship_name).strip(),
        "description": _text(description),
    }
    entry.update(extra)
    return entry


def relations_of(attrs: dict[str, Any]) -> list[dict[str, Any]]:
    """返回一条网络边上的全部关系，主关系在前。

    兼容三种存量形态：
    - 新形态：``relations`` 为 list[dict]；
    - 落库形态：``relations`` 为 JSON 字符串；
    - 旧形态：只有 ``relationship_name`` / ``description``。

    关系条目上的扩展字段（如 evidence/confidence）原样保留，供边合同 v2 使用。
    """
    raw = attrs.get(RELATIONS_KEY)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = []
    if not isinstance(raw, list):
        raw = []

    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, dict):
            name = _text(item.get("relationship_name") or item.get("rel")).strip()
            desc = item.get("description", "")
            extra = {
                key: value for key, value in item.items()
                if key not in {"relationship_name", "rel", "description"}
            }
        elif isinstance(item, str):
            name, desc, extra = item.strip(), "", {}
        else:
            continue
        if not name or name in seen:
            continue
        seen.add(name)
        result.append(relation_entry(name, desc, **extra))

    primary = _text(attrs.get("relationship_name")).strip()
    if primary and primary not in seen:
        result.insert(0, relation_entry(primary, attrs.get("description", "")))
    return result


def primary_relation(attrs: dict[str, Any]) -> dict[str, str]:
    """主关系：优先保留既有 ``relationship_name``，否则取 relations 首项。"""
    relations = relations_of(attrs)
    return relations[0] if relations else relation_entry("related_to", "")


def add_edge_relation(
    graph: Any,
    source: str,
    target: str,
    relationship_name: str,
    description: Any = "",
    contract: dict[str, Any] | None = None,
) -> bool:
    """向 ``nx.DiGraph`` 添加/合并一条关系。

    同一对端点已存在时只追加关系，不覆盖主关系；返回是否新增了关系。
    主关系保持先到者，保证既有消费方（按 ``relationship_name`` 过滤）行为稳定。
    ``contract`` 为边合同 v2 字段（edge_uid/evidence/confidence/...）。
    """
    name = _text(relationship_name).strip()
    if not name:
        return False
    desc = _text(description)
    extra = dict(contract or {})

    if not graph.has_edge(source, target):
        entry = relation_entry(name, desc, **extra)
        graph.add_edge(
            source,
            target,
            relationship_name=name,
            description=desc,
            relations=[entry],
            **extra,
        )
        return True

    attrs = graph.edges[source, target]
    relations = relations_of(attrs)
    for item in relations:
        if item["relationship_name"] == name:
            changed = False
            if not item["description"] and desc:
                item["description"] = desc
                changed = True
            for key, value in extra.items():
                if not item.get(key) and value:
                    item[key] = value
                    changed = True
            if changed:
                attrs[RELATIONS_KEY] = relations
                if _text(attrs.get("relationship_name")).strip() == name and not _text(attrs.get("description")):
                    attrs["description"] = desc
            return False

    entry = relation_entry(name, desc, **extra)
    relations.append(entry)
    attrs[RELATIONS_KEY] = relations
    # 旧边没有主关系字段时，用首项补齐；已有主关系不改变。
    if not _text(attrs.get("relationship_name")).strip():
        attrs["relationship_name"] = relations[0]["relationship_name"]
        attrs["description"] = relations[0]["description"]
    for key, value in extra.items():
        attrs.setdefault(key, value)
    return True


def relations_json(attrs: dict[str, Any]) -> str:
    """把关系列表序列化为 AGE 可存的 JSON 字符串。"""
    return json.dumps(relations_of(attrs), ensure_ascii=False)


def merge_relation_lists(
    existing: Iterable[dict[str, Any]],
    incoming: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """按关系名合并两组关系；保留既有顺序和描述，补充新关系。"""
    merged: list[dict[str, Any]] = []
    index: dict[str, int] = {}
    for item in list(existing or []) + list(incoming or []):
        name = _text(item.get("relationship_name") or item.get("rel")).strip()
        if not name:
            continue
        desc = item.get("description", "")
        extra = {
            key: value for key, value in item.items()
            if key not in {"relationship_name", "rel", "description"}
        }
        if name in index:
            current = merged[index[name]]
            if not current.get("description") and desc:
                current["description"] = _text(desc)
            for key, value in extra.items():
                current.setdefault(key, value)
            continue
        index[name] = len(merged)
        merged.append(relation_entry(name, desc, **extra))
    return merged


def expand_edges(edges: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """把一条边的 ``relations`` 列表展开为多条只含单关系的边。

    审计、先修闭包等需要“全部关系语义”的只读消费方使用；前端总览仍可按
    一条边 + ``relations`` 数组渲染，避免重复画线。
    """
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in edges:
        source = _text(edge.get("source")).strip()
        target = _text(edge.get("target")).strip()
        if not source or not target:
            continue
        for relation in relations_of(edge):
            key = (source, target, relation["relationship_name"])
            if key in seen:
                continue
            seen.add(key)
            result.append({
                **edge,
                **relation,
                "source": source,
                "target": target,
                "relationship_name": relation["relationship_name"],
                "description": relation["description"],
            })
    return result

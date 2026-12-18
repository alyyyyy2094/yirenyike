"""先修闭包只读服务：在 AI 侧沿可信先修边回溯上游节点。

闭包计算复用 ``one_hop_context.select_upstream_closure``，可信边判定复用
``relation_specs``；本模块只解析当前节点身份并组装 ``prerequisite-closure.v1``
响应。掌握度 join、why/where、探针与决策仍由 backend 的只读服务完成。
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from app.kg_pipeline.one_hop_context import (
    MAX_CLOSURE_DEPTH,
    select_upstream_closure,
)
from app.kg_pipeline.queries import get_full_graph

SCHEMA_VERSION = "prerequisite-closure.v1"
MESSAGE_AMBIGUOUS = "图谱里有同名节点或 UID 冲突，先核对是哪一个，不推断先修。"
MESSAGE_IDENTITY_UNRESOLVED = "当前知识点的身份待核对，先不推断先修。"
MESSAGE_NO_EDGES = "教材里没有登记这条先修关系，不推断。"


def _node_maps(
    nodes: Iterable[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_id: dict[str, dict[str, Any]] = {}
    by_uid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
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


def resolve_current_node(
    nodes: Iterable[dict[str, Any]],
    uid: str | None,
    name: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """UID 优先；UID 明确但不存在时不回退同名；同名多节点返回 ambiguous。"""
    by_id = {str(node.get("id") or "").strip(): node for node in nodes or [] if isinstance(node, dict)}
    clean_uid = str(uid or "").strip()
    clean_name = str(name or "").strip()
    if clean_uid:
        matches = [node for node in by_id.values() if str(node.get("uid") or "").strip() == clean_uid]
        if len(matches) > 1:
            return None, "ambiguous"
        if matches:
            return matches[0], "ok"
        return None, "identity_unresolved"
    if clean_name:
        matches = [node for node in by_id.values() if str(node.get("name") or "").strip() == clean_name]
        if len(matches) > 1:
            return None, "ambiguous"
        if matches:
            return matches[0], "ok"
    return None, "identity_unresolved"


def build_prerequisite_closure(
    *,
    current_uid: str | None,
    current_name: str | None = None,
    max_depth: int = 2,
    nodes: Iterable[dict[str, Any]],
    edges: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    node_list = [node for node in (nodes or []) if isinstance(node, dict)]
    edge_list = [edge for edge in (edges or []) if isinstance(edge, dict)]
    depth_limit = max(1, min(MAX_CLOSURE_DEPTH, int(max_depth or 2)))
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "message": "",
        "current": {
            "node_id": None,
            "node_uid": str(current_uid or "").strip() or None,
            "node_name": str(current_name or "").strip(),
        },
        "closure": [],
        "limits": {"max_depth": depth_limit, "trusted_edges_only": True},
    }
    current, status = resolve_current_node(node_list, current_uid, current_name)
    if status == "ambiguous":
        result["status"] = "ambiguous"
        result["message"] = MESSAGE_AMBIGUOUS
        return result
    if current is None:
        result["status"] = "identity_unresolved"
        result["message"] = MESSAGE_IDENTITY_UNRESOLVED
        return result
    node_id = str(current.get("id") or "")
    result["current"] = {
        "node_id": node_id,
        "node_uid": str(current.get("uid") or "").strip() or None,
        "node_name": str(current.get("name") or node_id).strip(),
    }
    closure = select_upstream_closure(
        node_list, edge_list, node_id, max_depth=depth_limit,
    )
    if not closure:
        result["status"] = "no_prerequisite_edges"
        result["message"] = MESSAGE_NO_EDGES
        return result
    result["closure"] = closure
    return result


def get_prerequisite_closure(
    graph_name: str,
    *,
    node_uid: str | None,
    node_name: str | None = None,
    max_depth: int = 2,
) -> dict[str, Any]:
    """读取整图并返回闭包；图不可用或读取失败由调用方映射 503。"""
    graph = get_full_graph(graph_name)
    result = build_prerequisite_closure(
        current_uid=node_uid,
        current_name=node_name,
        max_depth=max_depth,
        nodes=graph.get("nodes") or [],
        edges=graph.get("edges") or [],
    )
    result["graph"] = {"name": graph_name}
    return result

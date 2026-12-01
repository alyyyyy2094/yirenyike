"""微知识点与现有图谱节点的只读关联。

映射表是审校后的静态 JSON；运行期只核对 UID、名字和归属小节，不新增节点、
边、掌握度或路线。名字来自图谱的既有出口，backend 不另造归一化规则。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.services.course_scope import load_scope
from app.services.learning_target_service import build_index


@dataclass(frozen=True)
class MicroTopicGraphLink:
    micro_topic_id: str
    node_uid: str
    node_name: str
    section_code: str
    section_uid: str
    role: str
    review_status: str
    evidence: str = ""


@lru_cache(maxsize=1)
def _registry() -> dict:
    path = Path(__file__).with_name("learning_micro_topic_graph_links.json")
    return json.loads(path.read_text(encoding="utf-8"))


def links() -> tuple[MicroTopicGraphLink, ...]:
    return tuple(MicroTopicGraphLink(**item) for item in _registry()["links"])


def links_for(topic_id: str) -> tuple[MicroTopicGraphLink, ...]:
    return tuple(item for item in links() if item.micro_topic_id == topic_id)


def _section_code(value: str | None) -> str:
    return str(value or "").split(" ", 1)[0]


def resolve_links(graph_data: dict) -> dict[str, list[dict]]:
    """按 UID 优先、唯一名字兜底；无法确认时保留 missing/stale，不猜。"""
    index = build_index(graph_data)
    result: dict[str, list[dict]] = {}
    for link in links():
        node = index.nodes_by_uid.get(link.node_uid) if link.node_uid else None
        status = "ok"
        if node is None:
            node = index.nodes_by_name.get(link.node_name)
            status = "matched_by_name" if node else "missing"
        if node is not None and (node.get("name") or "").strip() != link.node_name:
            status = "stale"
        if node is not None and _section_code(node.get("primary_section_uid")) != link.section_code:
            status = "stale"
        result.setdefault(link.micro_topic_id, []).append({
            "node_uid": str(node.get("uid") or link.node_uid) if node else link.node_uid,
            "node_name": str((node or {}).get("name") or link.node_name),
            "section_code": link.section_code,
            "section_uid": link.section_uid,
            "role": link.role,
            "review_status": link.review_status,
            "status": status,
        })
    return result


async def public_graph_links(db, course_id: int | None = None) -> tuple[dict[str, list[dict]], str]:
    """读取当前课程 base 图并解析映射；任何图谱不可用都只降级，不阻断目录。"""
    try:
        _, graph_data, _ = await load_scope(db, course_id)
    except Exception:  # noqa: BLE001 — 选读图谱失败只降级，不阻断微知识点目录
        return {}, "unavailable"
    resolved = resolve_links(graph_data)
    statuses = {item["status"] for items in resolved.values() for item in items}
    if "stale" in statuses:
        return resolved, "stale"
    if "missing" in statuses:
        return resolved, "missing"
    return resolved, "ok"

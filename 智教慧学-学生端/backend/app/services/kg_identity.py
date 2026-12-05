"""知识点稳定身份：UID 优先、名字回退的单一解析入口。

图谱节点身份以 AGE `n.uid` 为准，`kg_node_name` 只作旧数据和旧图的兼容回退。
本模块不生成名字、不做第二套归一化；名字始终使用图谱接口的既有出口。
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from sqlalchemy import and_, or_

MAX_NODE_UID_LENGTH = 36


def normalize_uid(value: Any) -> str | None:
    """校验并返回可落库的 UID；空值返回 None，超长或非字符串值拒绝。"""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("节点UID格式异常")
    uid = value.strip()
    if not uid:
        return None
    if len(uid) > MAX_NODE_UID_LENGTH:
        raise ValueError("节点UID格式异常")
    return uid


def node_uid(node: dict | None) -> str | None:
    return normalize_uid(node.get("uid")) if isinstance(node, dict) else None


class GraphIdentityIndex:
    """按 UID/唯一名字索引一张图的节点。

    - UID 存在时只认 UID；UID 在图中找不到不会回退到同名节点，避免把重建后的
      同名新节点误认成旧节点。
    - UID 为空时才按唯一名字回退；同名多节点视为身份不唯一。
    - 图节点本身缺少 UID 时，允许旧数据按唯一名字继续读取。
    """

    def __init__(self, nodes: Iterable[dict]):
        self.name_groups: dict[str, list[dict]] = defaultdict(list)
        self.uid_groups: dict[str, list[dict]] = defaultdict(list)
        for node in nodes:
            if not isinstance(node, dict):
                continue
            name = str(node.get("name") or "").strip()
            if name:
                self.name_groups[name].append(node)
            try:
                uid = normalize_uid(node.get("uid"))
            except ValueError:
                uid = None
            if uid:
                self.uid_groups[uid].append(node)
        self.by_name = {
            name: rows[0] for name, rows in self.name_groups.items() if len(rows) == 1
        }
        self.by_uid = {
            uid: rows[0] for uid, rows in self.uid_groups.items() if len(rows) == 1
        }

    @classmethod
    def from_graph_data(cls, data: dict | None) -> "GraphIdentityIndex":
        return cls((data or {}).get("nodes", []))

    def resolve(self, name: str | None, uid: str | None) -> dict | None:
        """返回当前图节点；UID 优先，空 UID 才按唯一名字回退。"""
        try:
            normalized = normalize_uid(uid)
        except ValueError:
            return None
        clean_name = str(name or "").strip()
        if normalized:
            if normalized in self.uid_groups and normalized not in self.by_uid:
                return None
            node = self.by_uid.get(normalized)
            if node is not None:
                return node
            # 旧图节点没有 UID 时，历史记录仍可按唯一名字读取；有 UID 的同名节点
            # 不能在这里回退，否则会把旧记录挂到重建后的新身份上。
            fallback = self.by_name.get(clean_name)
            if fallback is not None and not node_uid(fallback):
                return fallback
            return None
        return self.by_name.get(clean_name)

    def current_name(self, name: str | None, uid: str | None) -> str | None:
        node = self.resolve(name, uid)
        return str(node.get("name") or "").strip() if node else None


def identity_clause(model, name: str | None, uid: str | None):
    """构造 UID 优先、空 UID 名字回退的 SQLAlchemy 过滤条件。"""
    clean_name = str(name or "").strip()
    try:
        normalized = normalize_uid(uid)
    except ValueError:
        normalized = None
    name_clause = (
        model.kg_node_name == clean_name
        if clean_name
        else model.kg_node_name.is_(None)
    )
    if normalized:
        return or_(
            model.kg_node_uid == normalized,
            and_(model.kg_node_uid.is_(None), name_clause),
        )
    return name_clause


def same_identity(
    name_a: str | None,
    uid_a: str | None,
    name_b: str | None,
    uid_b: str | None,
) -> bool:
    """两条记录是否指向同一节点；双方都有 UID 时 UID 是唯一依据。"""
    try:
        left = normalize_uid(uid_a)
        right = normalize_uid(uid_b)
    except ValueError:
        return False
    if left and right:
        return left == right
    return str(name_a or "").strip() == str(name_b or "").strip()


@dataclass(frozen=True)
class IdentityDecision:
    """一条已有业务记录的 UID 回填判定。"""

    status: str
    node_name: str | None = None
    node_uid: str | None = None
    proposed_uid: str | None = None


def plan_identity(
    name: str | None,
    uid: str | None,
    index: GraphIdentityIndex,
) -> IdentityDecision:
    """只读判定一条记录能否按当前图补齐 UID；不修改任何数据。"""
    clean_name = str(name or "").strip()
    try:
        normalized = normalize_uid(uid)
    except ValueError:
        return IdentityDecision("invalid_uid")
    node = index.resolve(clean_name, normalized)
    if normalized:
        if node is None:
            return IdentityDecision("stale_uid", node_name=clean_name, node_uid=normalized)
        current_name = str(node.get("name") or "").strip() or None
        current_uid = node_uid(node)
        if current_uid != normalized:
            return IdentityDecision(
                "graph_uid_missing",
                node_name=current_name,
                node_uid=current_uid,
            )
        if current_name != clean_name:
            return IdentityDecision(
                "renamed",
                node_name=current_name,
                node_uid=current_uid,
            )
        return IdentityDecision("ok", node_name=current_name, node_uid=current_uid)
    if not clean_name:
        return IdentityDecision("missing_name")
    if clean_name not in index.name_groups:
        return IdentityDecision("missing_node", node_name=clean_name)
    if len(index.name_groups[clean_name]) != 1:
        return IdentityDecision("ambiguous_name", node_name=clean_name)
    node = index.by_name[clean_name]
    current_uid = node_uid(node)
    current_name = str(node.get("name") or "").strip() or None
    if not current_uid:
        return IdentityDecision("node_without_uid", node_name=current_name)
    return IdentityDecision(
        "fillable",
        node_name=current_name,
        node_uid=current_uid,
        proposed_uid=current_uid,
    )

"""节点级诊断规则目录：从 232 个完整事实卡的 ``common_errors`` 扩展而来。

只读、不写掌握度、不创建任务；规则来源与运行期不计分误区检查一致
（事实卡 ``common_errors``），``review_status`` 保持 ``unreviewed``，
不代表教师审校。适合诊断的节点定义为事实卡登记了非空 ``common_errors``
的完整知识点；没有登记常见错误的节点显式列在 coverage.excluded_nodes。
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

_RULES_FILE = Path(__file__).with_name("learning_node_diagnostic_rules.json")


@dataclass(frozen=True)
class NodeDiagnosticRule:
    id: str
    node_uid: str
    node_name: str
    node_type: str
    section_code: str
    topic_key: str
    label: str
    summary: str
    probe: str
    hint: str
    candidates: tuple[dict[str, str], ...]
    common_errors: tuple[str, ...]
    evidence: tuple[dict[str, Any], ...]
    review_status: str
    source: str

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "node_uid": self.node_uid,
            "node_name": self.node_name,
            "node_type": self.node_type,
            "section_code": self.section_code,
            "topic_key": self.topic_key,
            "label": self.label,
            "candidate_ids": [item["id"] for item in self.candidates],
            "candidate_count": len(self.candidates),
            "source": self.source,
            "review_status": self.review_status,
        }


@lru_cache(maxsize=1)
def _registry() -> dict[str, Any]:
    return json.loads(_RULES_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def rules() -> tuple[NodeDiagnosticRule, ...]:
    return tuple(
        NodeDiagnosticRule(
            id=str(item["id"]),
            node_uid=str(item["node_uid"]),
            node_name=str(item["node_name"]),
            node_type=str(item.get("node_type") or ""),
            section_code=str(item.get("section_code") or ""),
            topic_key=str(item.get("topic_key") or ""),
            label=str(item.get("label") or ""),
            summary=str(item.get("summary") or ""),
            probe=str(item.get("probe") or ""),
            hint=str(item.get("hint") or ""),
            candidates=tuple(dict(c) for c in (item.get("candidates") or [])),
            common_errors=tuple(str(x) for x in (item.get("common_errors") or [])),
            evidence=tuple(dict(e) for e in (item.get("evidence") or [])),
            review_status=str(item.get("review_status") or "unreviewed"),
            source=str(item.get("source") or "fact_card.common_errors"),
        )
        for item in (_registry().get("rules") or [])
    )


@lru_cache(maxsize=1)
def _by_uid() -> dict[str, NodeDiagnosticRule]:
    return {rule.node_uid: rule for rule in rules()}


@lru_cache(maxsize=1)
def _by_name() -> dict[str, NodeDiagnosticRule]:
    return {rule.node_name: rule for rule in rules()}


def coverage() -> dict[str, Any]:
    data = dict(_registry().get("coverage") or {})
    data["excluded_nodes"] = [dict(item) for item in (data.get("excluded_nodes") or [])]
    return data


def rule_for_node(
    *, node_uid: str | None = None, node_name: str | None = None,
) -> NodeDiagnosticRule | None:
    """UID 优先且不回退同名；只有未给 UID 时才用唯一名字兜底，不猜。"""
    uid = str(node_uid or "").strip()
    if uid:
        return _by_uid().get(uid)
    name = str(node_name or "").strip()
    if name:
        return _by_name().get(name)
    return None


def public_node_diagnostic_rules() -> list[dict[str, Any]]:
    return [rule.public() for rule in rules()]


def validate() -> list[str]:
    problems: list[str] = []
    items = rules()
    cov = coverage()
    total = int(cov.get("total_knowledge_nodes") or 0)
    covered = int(cov.get("covered_nodes") or 0)
    suitable = int(cov.get("suitable_nodes") or 0)
    if total != 232:
        problems.append(f"完整知识点总数应为 232，实际 {total}")
    if covered != len(items) or suitable != len(items):
        problems.append(f"规则数 {len(items)} 与覆盖口径 {covered}/{suitable} 不一致")
    excluded = cov.get("excluded_nodes") or []
    if len(excluded) + len(items) != total:
        problems.append("已覆盖规则数与排除节点数之和不等于完整知识点总数")
    if len({rule.id for rule in items}) != len(items):
        problems.append("节点规则 id 重复")
    if len({rule.node_uid for rule in items}) != len(items):
        problems.append("节点规则 node_uid 重复")
    for rule in items:
        if not rule.node_uid or not rule.node_name or not rule.section_code:
            problems.append(f"规则缺少身份字段：{rule.id}")
        if not rule.common_errors or not rule.candidates:
            problems.append(f"规则缺少常见错误候选：{rule.id}")
        if len(rule.candidates) != len(rule.common_errors):
            problems.append(f"规则候选数与 common_errors 不一致：{rule.id}")
        if not rule.evidence:
            problems.append(f"规则缺少事实卡证据：{rule.id}")
    return problems

"""五格能力维度定义与适用格解析（EP-3）。

五个能力格固定：remember 记得住、understand 看得懂/推得出、operate 做得出、
transfer 换个新题还会、explain 讲得清。默认适用格按 learning_two_evidence 的
方法族给出；支持按 kg_node_uid 显式覆盖；缺失方法族时回退 understand/operate/transfer。
只读内容与映射，不写掌握度、不新增第二套复习/判分。
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from app.services import learning_two_evidence as two_evidence

_DIMENSIONS_FILE = Path(__file__).with_name("learning_ability_dimensions.json")
_PROBE_TOPICS_FILE = Path(__file__).with_name("learning_prerequisite_probe_topics.json")

DIMENSION_IDS = ("remember", "understand", "operate", "transfer", "explain")
FAMILIES = ("concept", "operation", "process", "pattern")
STATUSES = ("unseen", "helped", "just_learned", "steady")
STATUS_LABELS = {
    "unseen": "未验证",
    "helped": "带帮助",
    "just_learned": "刚会",
    "steady": "稳",
}


@lru_cache(maxsize=1)
def registry() -> dict[str, Any]:
    return json.loads(_DIMENSIONS_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _probe_topics() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_PROBE_TOPICS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dict(data.get("topics") or {})


def dimensions() -> list[dict[str, str]]:
    return [
        {
            "id": str(item.get("id") or ""),
            "label": str(item.get("label") or ""),
            "description": str(item.get("description") or ""),
        }
        for item in (registry().get("dimensions") or [])
        if isinstance(item, dict)
    ]


def dimension_label(dimension: str) -> str:
    for item in dimensions():
        if item["id"] == dimension:
            return item["label"]
    return dimension


def _section_capability(topic_key: str | None) -> str:
    text = str(topic_key or "")
    if text.startswith("section:"):
        return "section." + text.split(":", 1)[1]
    if text.startswith("section."):
        return text
    return ""


def family_for(method: str = "", capability_id: str = "") -> str | None:
    """已知方法或小节能力映射到方法族；未知返回 None（调用方走回退）。"""
    method = str(method or "").strip()
    if method:
        if method in two_evidence.PROCESS_METHODS:
            return "process"
        if method in two_evidence.OPERATION_METHODS:
            return "operation"
        if method in two_evidence.CONCEPT_METHODS:
            return "concept"
        if method in two_evidence.PATTERN_METHODS:
            return "pattern"
    capability = str(capability_id or "").strip()
    if capability in two_evidence.SECTION_FAMILY:
        return two_evidence.SECTION_FAMILY[capability]
    return None


def infer_family(node_name: str | None = None, method: str = "",
                 capability_id: str = "") -> str | None:
    info = _probe_topics().get(str(node_name or "").strip()) or {}
    resolved_method = method or str(info.get("method") or "")
    resolved_capability = capability_id or _section_capability(info.get("topic_key"))
    return family_for(resolved_method, resolved_capability)


def _clean_dimensions(values, *, allow_empty: bool = False) -> list[str]:
    if not isinstance(values, list):
        return []
    result: list[str] = []
    for item in values:
        text = str(item)
        if text in DIMENSION_IDS and text not in result:
            result.append(text)
    return result


def dimensions_for_family(family: str | None, data: dict[str, Any] | None = None) -> list[str]:
    reg = data if data is not None else registry()
    defaults = reg.get("family_defaults") or {}
    chosen = _clean_dimensions(defaults.get(family)) if family else []
    if chosen:
        return chosen
    fallback = _clean_dimensions(reg.get("fallback"))
    return fallback or ["understand", "operate", "transfer"]


def dimensions_for_node(node_uid: str | None = None, node_name: str | None = None,
                        method: str = "", capability_id: str = "",
                        data: dict[str, Any] | None = None) -> list[str]:
    reg = data if data is not None else registry()
    uid = str(node_uid or "").strip()
    overrides = reg.get("overrides") or {}
    if uid and uid in overrides:
        raw = overrides[uid]
        value = raw.get("dimensions") if isinstance(raw, dict) else raw
        chosen = _clean_dimensions(value)
        if chosen:
            return chosen
    family = infer_family(node_name, method, capability_id)
    return dimensions_for_family(family, reg)


def known_complete_nodes() -> dict[str, str]:
    """232 个完整知识点（节点诊断规则覆盖 + 显式排除节点）的 UID→名字。"""
    from app.services.learning_node_diagnostic_rules import coverage, rules

    nodes = {rule.node_uid: rule.node_name for rule in rules()}
    for item in coverage().get("excluded_nodes") or []:
        uid = str(item.get("node_uid") or "").strip()
        if uid:
            nodes[uid] = str(item.get("node_name") or "")
    return nodes


def key_points_for_node(node_uid: str | None = None, node_name: str | None = None) -> list[str]:
    """remember/explain 关键点：优先 JSON 配置；缺省从节点诊断摘要拆出可核对要点。"""
    reg = registry()
    configured = reg.get("key_points") or {}
    uid = str(node_uid or "").strip()
    if uid and isinstance(configured.get(uid), list):
        return [str(item).strip() for item in configured[uid] if str(item).strip()]
    if uid:
        try:
            from app.services.learning_node_diagnostic_rules import rule_for_node

            rule = rule_for_node(node_uid=uid)
            if rule is not None:
                clauses = []
                for part in str(rule.summary or "").replace("；", "，").replace("。", "，").split("，"):
                    text = part.strip()
                    if 4 <= len(text) <= 80:
                        clauses.append(text)
                return clauses[:4]
        except Exception:
            pass
    return []


def match_key_points(text: str, required: list[str] | list[list[str]]) -> dict[str, Any]:
    """关键点模糊匹配：每个要点可由字符串或同义词列表表示，文本包含任一同义表达即命中。"""
    source = str(text or "").lower()
    matched: list[str] = []
    missing: list[str] = []
    for item in required or []:
        if isinstance(item, (list, tuple)):
            aliases = [str(alias).strip().lower() for alias in item if str(alias).strip()]
            label = aliases[0] if aliases else ""
        else:
            label = str(item).strip().lower()
            aliases = [label] if label else []
        if not aliases:
            continue
        if any(alias in source for alias in aliases):
            matched.append(label)
        else:
            missing.append(label)
    return {
        "matched": matched,
        "missing": missing,
        "all_hit": bool(required) and not missing and len(matched) == len([x for x in required if x]),
        "hit_count": len(matched),
        "required_count": len([x for x in required if x]),
    }


def validate(data: dict[str, Any] | None = None) -> list[str]:
    reg = data if data is not None else registry()
    problems: list[str] = []
    defs = reg.get("dimensions") or []
    ids = [str(item.get("id") or "") for item in defs if isinstance(item, dict)]
    if tuple(ids) != DIMENSION_IDS:
        problems.append(f"五格定义必须按固定顺序覆盖 {DIMENSION_IDS}，实际 {ids}")
    for item in defs:
        if not str(item.get("label") or "").strip():
            problems.append(f"能力格缺少中文名：{item.get('id')}")
    labels = {str(item.get("id")): str(item.get("label")) for item in defs if isinstance(item, dict)}
    expected_labels = {
        "remember": "记得住", "understand": "看得懂/推得出", "operate": "做得出",
        "transfer": "换个新题还会", "explain": "讲得清",
    }
    for key, label in expected_labels.items():
        if labels.get(key) != label:
            problems.append(f"能力格中文名不固定：{key} 应为 {label}")
    defaults = reg.get("family_defaults") or {}
    for family in FAMILIES:
        values = defaults.get(family)
        if not isinstance(values, list) or not values:
            problems.append(f"方法族 {family} 缺少默认适用格")
            continue
        if any(str(v) not in DIMENSION_IDS for v in values):
            problems.append(f"方法族 {family} 含未知能力格：{values}")
    fallback = reg.get("fallback") or []
    if not fallback or any(str(v) not in DIMENSION_IDS for v in fallback):
        problems.append("缺省回退能力格为空或含未知值")
    nodes = known_complete_nodes()
    if len(nodes) != 232:
        problems.append(f"完整知识点总数应为 232，实际 {len(nodes)}")
    for uid, value in (reg.get("overrides") or {}).items():
        if uid not in nodes:
            problems.append(f"覆盖引用了未知节点 UID：{uid}")
        raw = value.get("dimensions") if isinstance(value, dict) else value
        if not isinstance(raw, list) or not raw or any(str(v) not in DIMENSION_IDS for v in raw):
            problems.append(f"节点覆盖的适用格为空或未知：{uid}")
    for uid, node_name in nodes.items():
        applicable = dimensions_for_node(uid, node_name, data=reg)
        if not applicable:
            problems.append(f"节点无适用格：{uid} {node_name}")
    return problems

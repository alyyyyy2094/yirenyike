"""45 方法错误做法与反例规则目录（EP-4）。

内容来源复用 `learning_diagnostic_rules.json` 与 `learning_node_diagnostic_rules.json`
的既有方法/节点文案和 UID，不复制第二份同义诊断；5 条可演算规则调用
`learning_algorithms/` 内核。脚本校验通过仅代表结构与可运行性，不是教师审校。
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from app.services.learning_ability_dimensions import known_complete_nodes
from app.services.learning_methods.registry import METHOD_NAMES

_RULES_FILE = Path(__file__).with_name("learning_error_rules.json")
_DIAG_FILE = Path(__file__).with_name("learning_diagnostic_rules.json")
_NODE_DIAG_FILE = Path(__file__).with_name("learning_node_diagnostic_rules.json")

REQUIRED_FIELDS = (
    "id", "method", "title", "kind", "wrong_behavior", "observable",
    "support", "refutation", "probe", "source",
)
KINDS = ("simulate", "misconception")


@lru_cache(maxsize=1)
def _registry() -> dict[str, Any]:
    return json.loads(_RULES_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _diagnostic_index() -> dict[str, set[str]]:
    data = json.loads(_DIAG_FILE.read_text(encoding="utf-8"))
    return {
        str(skill.get("id")): {
            str(candidate.get("id")) for candidate in (skill.get("candidates") or [])
            if isinstance(candidate, dict)
        }
        for skill in (data.get("skills") or []) if isinstance(skill, dict)
    }


@lru_cache(maxsize=1)
def _node_diagnostic_ids() -> set[str]:
    data = json.loads(_NODE_DIAG_FILE.read_text(encoding="utf-8"))
    ids = {str(item.get("id")) for item in (data.get("rules") or []) if isinstance(item, dict)}
    ids.update(str(item.get("node_uid")) for item in (data.get("rules") or []) if isinstance(item, dict))
    coverage = data.get("coverage") or {}
    ids.update(str(item.get("node_uid")) for item in (coverage.get("excluded_nodes") or [])
               if isinstance(item, dict))
    return {value for value in ids if value}


def rules() -> list[dict[str, Any]]:
    return [dict(item) for item in (_registry().get("rules") or []) if isinstance(item, dict)]


def rule_by_id(rule_id: str) -> dict[str, Any] | None:
    for item in rules():
        if item.get("id") == rule_id:
            return item
    return None


def rules_for_method(method: str, kg_node_uid: str | None = None) -> list[dict[str, Any]]:
    uid = str(kg_node_uid or "").strip()
    result = [item for item in rules() if item.get("method") == method]
    if uid:
        result = [item for item in result if not item.get("kg_node_uid") or item.get("kg_node_uid") == uid]
    return result


def _source_reference_problem(rule: dict[str, Any]) -> str | None:
    source = str(rule.get("source") or "")
    if source.startswith("learning_diagnostic_rules.json:"):
        parts = source.split(":")
        if len(parts) != 3:
            return f"source 引用格式不完整：{rule.get('id')}"
        skill_id, candidate_id = parts[1], parts[2]
        candidates = _diagnostic_index().get(skill_id)
        if candidates is None or candidate_id not in candidates:
            return f"source 引用的诊断规则不存在：{rule.get('id')} -> {source}"
        return None
    if source.startswith("learning_node_diagnostic_rules.json:"):
        target = source.split(":", 1)[1]
        if target not in _node_diagnostic_ids():
            return f"source 引用的节点规则不存在：{rule.get('id')} -> {source}"
        return None
    if source.startswith("learning_algorithms."):
        return None
    if source.startswith("textbook_convention:"):
        method = source.split(":", 1)[1]
        if method != rule.get("method") or method not in METHOD_NAMES:
            return f"textbook_convention 方法引用不一致：{rule.get('id')}"
        return None
    return f"未知来源类型：{rule.get('id')} -> {source}"


def validate() -> list[str]:
    problems: list[str] = []
    items = rules()
    reg = _registry()
    if str(reg.get("version") or "") != "1":
        problems.append("错误规则版本应为 1")
    if len({item.get("id") for item in items}) != len(items):
        problems.append("错误规则 id 重复")
    known_nodes = known_complete_nodes()
    simulate_count = 0
    by_method: dict[str, list[dict[str, Any]]] = {method: [] for method in METHOD_NAMES}
    for item in items:
        rule_id = str(item.get("id") or "")
        method = str(item.get("method") or "")
        if method not in METHOD_NAMES:
            problems.append(f"规则方法不在 45 方法注册表：{rule_id} -> {method}")
            continue
        by_method[method].append(item)
        for field in REQUIRED_FIELDS:
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"规则缺少字段 {field}：{rule_id}")
        kind = item.get("kind")
        if kind not in KINDS:
            problems.append(f"规则 kind 非法：{rule_id}")
        uid = item.get("kg_node_uid")
        if uid is not None and str(uid) not in known_nodes:
            problems.append(f"规则 kg_node_uid 不在 232 完整知识点：{rule_id} -> {uid}")
        source_problem = _source_reference_problem(item)
        if source_problem:
            problems.append(source_problem)
        simulation = item.get("simulation")
        if kind == "simulate":
            simulate_count += 1
            if not isinstance(simulation, dict) or not str(simulation.get("adapter") or "").strip():
                problems.append(f"simulate 规则缺少适配器：{rule_id}")
            elif not isinstance(simulation.get("params"), dict):
                problems.append(f"simulate 规则缺少参数：{rule_id}")
        elif simulation not in (None, {}):
            problems.append(f"misconception 规则不应带仿真：{rule_id}")
    for method, method_rules in by_method.items():
        if len(method_rules) < 2:
            problems.append(f"方法 {method} 错误规则少于 2 条：{len(method_rules)}")
        simulated = [item for item in method_rules if item.get("kind") == "simulate"]
        misconceptions = [item for item in method_rules if item.get("kind") == "misconception"]
        if not simulated and len(misconceptions) < 2:
            problems.append(f"无适配器方法 {method} 的 misconception 规则少于 2 条")
    if len(METHOD_NAMES) != 45:
        problems.append(f"方法注册表数量应为 45，实际 {len(METHOD_NAMES)}")
    if simulate_count < 5:
        problems.append(f"simulate 规则总数应不少于 5 条，实际 {simulate_count}")
    return problems

"""依赖/前提边语义校验（只读，不写图）。

结构体检（dependency_audit.py）回答“环/方向/章序是否可疑”；本模块回答更具体的
“这条关系词是否用对”：

- keep：source 确实是 target 的学习先修；
- fix_relation：应改成属于/包含/使用/实现/基于/应用等；
- fix_direction：关系词可保留，但 source/target 应反转；
- delete：没有合适的先修/语义关系，建议删除；
- uncertain：端点粒度、教材依据或适用场景不明确，交人工裁决。

当前课程的具体判定放在
``docs/audits/kg-baseline-2026-11-29/dependency-overrides-2026-11-30.json``；
没有覆盖的新边走通用规则，默认 ``uncertain``，不自动改图。
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from app.kg_pipeline.dependency_audit import PREREQ_RELATIONS, chapter_order
from app.kg_pipeline.edge_relations import expand_edges
from app.kg_pipeline.primary_section import derive_primary_sections
from app.kg_pipeline.pruning import normalize_name

ACTIONS = ("fix_relation", "fix_direction", "delete", "uncertain", "keep")
ACTION_LABELS = {
    "fix_relation": "改关系",
    "fix_direction": "反方向",
    "delete": "建议删除",
    "uncertain": "待人工确认",
    "keep": "保留",
}
ACTION_PRIORITY = {action: index for index, action in enumerate(ACTIONS)}

_TAXONOMY_RE = re.compile(
    r"特例|一种特殊|一种具体|具体化|别称|简称|缩写|属于|是一种|是一类|推广形式"
)
_IMPLEMENT_RE = re.compile(
    r"实现|存储结构|存储方式|基于|通常使用|可以视为|应用于|应用|有助于|类似|密切相关"
)
_PART_RE = re.compile(
    r"属性|度量|组成|一部分|参数|编号|层次|高度|性质|结点|节点|指针|边数|最小连通|路径"
)
_POSITIVE_RE = re.compile(
    r"必须先|需要先|先掌握|先理解|先学|以.{0,8}为前提|是.{0,8}的前提|基础"
)


@dataclass(frozen=True)
class DependencyVerdict:
    action: str
    suggested_relation: str | None = None
    suggested_direction: str | None = None
    confidence: str = "medium"
    reason: str = ""
    source: str = "通用规则"
    # 端点也需修正时使用（如“链表→栈”实际应挂“链栈→链表”）。
    suggested_source: str | None = None
    suggested_target: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _node_map(nodes: Any) -> dict[str, dict[str, Any]]:
    if isinstance(nodes, dict):
        result = {}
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
    result = []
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


def edge_key(source_name: str, relation: str, target_name: str) -> str:
    return f"{_text(source_name).strip()}|{_text(relation).strip()}|{_text(target_name).strip()}"


def load_overrides(path: str | Path) -> dict[str, dict[str, Any]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("依赖边覆盖表必须是 {edge_key: verdict} 对象")
    return {str(key): dict(value) for key, value in raw.items()}


def parse_baseline_markdown(path: str | Path) -> dict[str, dict[str, str]]:
    """读取 annotator-A.md 的标注表：edge -> {label,error_type,confidence,note}。"""
    text = Path(path).read_text(encoding="utf-8")
    result: dict[str, dict[str, str]] = {}
    in_table = False
    for line in text.splitlines():
        if line.startswith("| edge_id |"):
            in_table = True
            continue
        if not in_table:
            continue
        if not line.startswith("|"):
            break
        if line.startswith("|---"):
            continue
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(parts) < 10:
            continue
        _edge_id, label, error_type, confidence, _basis, note, edge, *_ = parts
        match = re.match(r"^(.*?)\s+--(.+?)-->\s+(.*)$", edge)
        if not match:
            continue
        source, relation, target = (part.strip() for part in match.groups())
        result[edge_key(source, relation, target)] = {
            "label": label,
            "error_type": error_type,
            "confidence": confidence,
            "note": note,
        }
    return result


def _from_baseline(baseline: dict[str, str]) -> DependencyVerdict:
    label = baseline.get("label", "")
    error_type = baseline.get("error_type", "")
    confidence = baseline.get("confidence", "medium")
    note = baseline.get("note", "")
    if label == "correct":
        return DependencyVerdict("keep", confidence=confidence, reason=note or "预标 correct", source="A预标")
    if label == "uncertain":
        return DependencyVerdict("uncertain", confidence=confidence, reason=note or "预标 uncertain", source="A预标")
    if label == "wrong":
        if error_type == "direction":
            return DependencyVerdict(
                "fix_direction", "依赖", "reverse", confidence,
                note or "预标 direction：方向反了", "A预标",
            )
        if error_type == "duplicate":
            return DependencyVerdict("delete", confidence=confidence, reason=note or "预标 duplicate：重复边", source="A预标")
        if error_type == "relation_type":
            return DependencyVerdict(
                "fix_relation", None, "manual", confidence,
                note or "预标 relation_type：关系词用错", "A预标",
            )
        if error_type == "endpoint":
            return DependencyVerdict(
                "uncertain", None, "manual", confidence,
                note or "预标 endpoint：端点/同名节点需确认", "A预标",
            )
        return DependencyVerdict("uncertain", confidence=confidence, reason=note or f"预标 {error_type}", source="A预标")
    return DependencyVerdict("uncertain", reason="无预标结论", source="A预标")


def _generic_verdict(
    source_name: str,
    target_name: str,
    description: str,
    source_chapter_order: int | None,
    target_chapter_order: int | None,
) -> DependencyVerdict:
    text = description or ""
    source_norm = normalize_name(source_name)
    target_norm = normalize_name(target_name)

    if source_norm and source_norm == target_norm:
        return DependencyVerdict("delete", confidence="high", reason="源/目标同名，属于自环或别名重复", source="通用规则")

    if _TAXONOMY_RE.search(text):
        return DependencyVerdict(
            "fix_relation", "属于", "manual", "medium",
            "描述含分类/特例/推广/别称语义；需人工确认属于方向", "通用规则",
        )
    if _IMPLEMENT_RE.search(text):
        return DependencyVerdict(
            "fix_relation", "使用", "manual", "low",
            "描述含实现/存储/基于/应用语义；需人工确认使用/实现方向", "通用规则",
        )
    if _PART_RE.search(text):
        return DependencyVerdict(
            "fix_relation", "包含", "same", "low",
            "描述含属性/组成/度量语义；倾向改为包含，需人工确认", "通用规则",
        )
    if source_chapter_order and target_chapter_order:
        if source_chapter_order != 10**9 and target_chapter_order != 10**9 and source_chapter_order > target_chapter_order:
            return DependencyVerdict(
                "uncertain", confidence="medium",
                reason="源章序晚于目标章序，方向可能反了；也可能是多锚点噪声", source="通用规则",
            )
    if _POSITIVE_RE.search(text):
        return DependencyVerdict("keep", confidence="low", reason="描述含先修/基础语义，未命中其他冲突规则", source="通用规则")
    return DependencyVerdict("uncertain", confidence="low", reason="无覆盖规则，需人工判断", source="通用规则")


def classify_dependency(
    source_name: str,
    target_name: str,
    relation: str,
    description: str = "",
    *,
    source_chapter_order: int | None = None,
    target_chapter_order: int | None = None,
    override: dict[str, Any] | None = None,
    baseline: dict[str, str] | None = None,
) -> DependencyVerdict:
    """判定一条依赖/前提边；override > baseline > 通用规则。"""
    if override:
        return DependencyVerdict(
            action=str(override.get("action") or "uncertain"),
            suggested_relation=override.get("suggested_relation") or None,
            suggested_direction=override.get("suggested_direction") or None,
            confidence=str(override.get("confidence") or "medium"),
            reason=str(override.get("reason") or ""),
            source=str(override.get("source") or "种子规则"),
            suggested_source=override.get("suggested_source") or None,
            suggested_target=override.get("suggested_target") or None,
        )
    if baseline and baseline.get("label"):
        return _from_baseline(baseline)
    return _generic_verdict(
        source_name, target_name, description, source_chapter_order, target_chapter_order
    )


def audit_dependencies(
    nodes: Any,
    edges: Iterable[Any],
    *,
    overrides: dict[str, dict[str, Any]] | None = None,
    baseline: dict[str, dict[str, str]] | None = None,
    graph_name: str | None = None,
) -> dict[str, Any]:
    """对全部依赖/前提边做语义校验，返回报告。"""
    node_map = _node_map(nodes)
    edge_list = _edge_list(edges)
    derived = derive_primary_sections(node_map, edge_list)
    overrides = overrides or {}
    baseline = baseline or {}

    records: list[dict[str, Any]] = []
    for edge in edge_list:
        relation = edge.get("relationship_name", "")
        if relation not in PREREQ_RELATIONS:
            continue
        source_id = edge["source"]
        target_id = edge["target"]
        source = node_map.get(source_id, {})
        target = node_map.get(target_id, {})
        source_name = _text(source.get("name") or source_id)
        target_name = _text(target.get("name") or target_id)
        key = edge_key(source_name, relation, target_name)
        source_info = derived.get(source_id, {})
        target_info = derived.get(target_id, {})
        source_chapter_order = chapter_order(source_info.get("primary_chapter_name") or "")
        target_chapter_order = chapter_order(target_info.get("primary_chapter_name") or "")
        baseline_row = baseline.get(key)
        verdict = classify_dependency(
            source_name, target_name, relation,
            _text(edge.get("description")),
            source_chapter_order=source_chapter_order,
            target_chapter_order=target_chapter_order,
            override=overrides.get(key),
            baseline=baseline_row,
        )
        records.append({
            "key": key,
            "source_id": source_id,
            "source_name": source_name,
            "source_type": source.get("type") or "",
            "target_id": target_id,
            "target_name": target_name,
            "target_type": target.get("type") or "",
            "relation": relation,
            "description": _text(edge.get("description")),
            "source_chapter": source_info.get("primary_chapter_name") or "未挂接",
            "target_chapter": target_info.get("primary_chapter_name") or "未挂接",
            "baseline_label": (baseline_row or {}).get("label"),
            "baseline_error_type": (baseline_row or {}).get("error_type"),
            **verdict.to_dict(),
        })

    records.sort(key=lambda row: (
        ACTION_PRIORITY.get(row["action"], 99),
        chapter_order(row["source_chapter"]),
        row["source_name"],
        row["target_name"],
    ))
    dependencies = [row for row in records if row["relation"] == "依赖"]
    premises = [row for row in records if row["relation"] == "前提"]
    for index, row in enumerate(dependencies, 1):
        row["index"] = index
        row["index_label"] = f"D{index}"
    for index, row in enumerate(premises, 1):
        row["index"] = index
        row["index_label"] = f"P{index}"
    counts = {action: sum(1 for row in records if row["action"] == action) for action in ACTIONS}
    by_relation = {
        relation: {
            action: sum(1 for row in records if row["relation"] == relation and row["action"] == action)
            for action in ACTIONS
        }
        for relation in ("依赖", "前提")
    }
    by_source = {}
    for row in records:
        by_source.setdefault(row["source"], {action: 0 for action in ACTIONS})
        by_source[row["source"]][row["action"]] += 1

    return {
        "graph_name": graph_name,
        "summary": {
            "total": len(records),
            "dependencies": len(dependencies),
            "premises": len(premises),
            "actions": counts,
            "by_relation": by_relation,
            "by_source": by_source,
            "override_coverage": sum(1 for row in records if row["source"] != "通用规则") / max(1, len(records)),
        },
        "dependencies": dependencies,
        "premises": premises,
    }


def _cell(value: Any) -> str:
    text = _text(value).replace("\r", "").replace("\n", "<br>")
    return text.replace("|", "\\|").strip() or " "


def _action_text(row: dict[str, Any]) -> str:
    label = ACTION_LABELS.get(row["action"], row["action"])
    if row["action"] == "fix_relation":
        relation = row.get("suggested_relation") or "?"
        direction = row.get("suggested_direction") or ""
        source = row.get("source_name") or ""
        target = row.get("target_name") or ""
        if direction == "reverse":
            source, target = target, source
        source = row.get("suggested_source") or source
        target = row.get("suggested_target") or target
        if source and target:
            return f"改关系：{source} --{relation}--> {target}"
        return f"改关系：{relation}"
    if row["action"] == "fix_direction":
        return "反方向"
    return label


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    actions = summary["actions"]
    lines = [
        "# 依赖边语义校验清单（2026-11-30）",
        "",
        "> 类型：审计附件 | 状态：机器初筛，待人工确认 | 创建：2026-11-30 | 更新：2026-11-30 | 负责人：项目维护者",
        "> 关联：[基线抽样说明](知识图谱边基线抽样-2026-11-29.md) · [AI 预标结果](kg-baseline-2026-11-29/result-annotator-A.md) · [修复计划](../plans/一人一课-知识图谱可信地基修复计划-2026-11-29.md)",
        "> 边界：只读校验，不改图。A 预标与种子规则都不是真人真值；`keep` 也不是教材逐句核对，最终以人工复核为准。",
        "> 执行状态：本清单是执行前初筛；执行结果见[修复执行记录](依赖边修复执行记录-2026-11-30.md)。",
        "",
        "## 1. 怎么用",
        "",
        "1. 先看 83 条 `依赖` 主表；需要动作的依赖共 48 条（33 改关系 + 2 反方向 + 13 删除）。",
        "2. `uncertain` 不要自动解锁，保留 `unknown`；需要人工看端点和适用场景。",
        "3. 3 条 `前提` 单列在最后；它们样本里全部是 uncertain/wrong，不要当硬先修。",
        "4. 本清单是机器初筛；改图前必须逐条确认，尤其 `fix_relation` 的方向。",
        "",
        "## 2. 汇总",
        "",
        f"- 总数：{summary['total']}（依赖 {summary['dependencies']}，前提 {summary['premises']}）",
        f"- 覆盖：A 预标/种子规则 {summary['override_coverage']:.0%}；其余走通用规则。",
        "",
        "| 建议 | 数量 | 含义 |",
        "|---|---:|---|",
    ]
    for action in ACTIONS:
        lines.append(f"| `{action}` | {actions[action]} | {ACTION_LABELS[action]} |")
    lines.extend([
        "",
        "按关系拆分：",
        "",
        "| 关系 | keep | fix_relation | fix_direction | delete | uncertain |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for relation in ("依赖", "前提"):
        row = summary["by_relation"][relation]
        lines.append(
            f"| {relation} | {row['keep']} | {row['fix_relation']} | "
            f"{row['fix_direction']} | {row['delete']} | {row['uncertain']} |"
        )
    lines.extend([
        "",
        "## 3. 全量 83 条依赖",
        "",
        "| # | 边（source --依赖--> target） | 主章 | 建议 | 依据 |",
        "|---:|---|---|---|---|",
    ])
    for row in report["dependencies"]:
        edge = f"{row['source_name']} --依赖--> {row['target_name']}"
        reason = f"{row['source']}（{row['confidence']}）：{row['reason']}"
        lines.append(
            f"| {row['index']} | {_cell(edge)} | {_cell(row['source_chapter'])} | "
            f"{_cell(_action_text(row))} | {_cell(reason)} |"
        )
    lines.extend([
        "",
        "## 4. 前提 3 条",
        "",
        "| # | 边（source --前提--> target） | 主章 | 建议 | 依据 |",
        "|---:|---|---|---|---|",
    ])
    for row in report["premises"]:
        edge = f"{row['source_name']} --前提--> {row['target_name']}"
        reason = f"{row['source']}（{row['confidence']}）：{row['reason']}"
        lines.append(
            f"| {row['index_label']} | {_cell(edge)} | {_cell(row['source_chapter'])} | "
            f"{_cell(_action_text(row))} | {_cell(reason)} |"
        )
    lines.extend([
        "",
        "## 5. 逐条详情",
        "",
        "> 原始描述与预标标签放这里；表格只放动作，避免太宽。",
        "",
    ])
    for row in report["dependencies"] + report["premises"]:
        lines.append(f"### {row['index_label']}. {row['source_name']} --{row['relation']}--> {row['target_name']}")
        lines.append("")
        lines.append(f"- 建议：`{row['action']}`；{_action_text(row)}")
        lines.append(f"- 来源：{row['source']}；置信：{row['confidence']}")
        lines.append(f"- 主章：{row['source_chapter']} → {row['target_chapter']}")
        lines.append(f"- 类型：{row['source_type']} → {row['target_type']}")
        if row.get("baseline_label"):
            lines.append(f"- A 预标：{row['baseline_label']} / {row.get('baseline_error_type') or '—'}")
        lines.append(f"- 原始描述：{row['description'] or '—'}")
        lines.append(f"- 判定理由：{row['reason'] or '—'}")
        lines.append("")
    lines.extend([
        "## 6. 不能外推",
        "",
        "- 本清单只覆盖当前快照的 83 条 `依赖` + 3 条 `前提`，不代表其他图或未来抽边。",
        "- `fix_relation` 的替代关系是建议，不是已执行；改图前需人工确认方向和端点。",
        "- A 预标是 AI 判断，种子规则是课程规则；两者都不是真人真值。",
    ])
    return "\n".join(lines) + "\n"

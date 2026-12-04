"""全课程方法级覆盖矩阵：只读汇总可编辑算例、图示、验证规则和诊断关联。

矩阵只回答“这个方法现在能做什么、缺什么”，不创建任务、不判分、不写掌握度。
47 行由 45 个方法项和 2 个细目标组成；栈、普通队列、循环队列等小节级示例
单列在 supplement，避免把“小节可练”混成“方法可编辑”。
"""
from __future__ import annotations

from datetime import date

from app.services import learning_skill_diagnostics as diagnostics
from app.services.learning_examples.catalog import all_examples
from app.services.learning_goal_capabilities import FOCUS_BY_ID
from app.services.learning_methods.registry import METHOD_CAPABILITIES, METHOD_NAMES
from app.services.learning_interactive_examples import (
    available_forms,
    public_parameters,
)
from app.services.learning_method_support import SUPPORTS
from app.services.learning_micro_topic_graph_links import links, links_for
from app.services.learning_micro_topics import MICRO_TOPICS
from app.services.learning_verification_rules import (
    has_verification_rule,
    method_rule_id,
    rule_meta,
)
from app.services.teaching_runtime.p4.course_checkpoints import (
    course_registry,
    exercise_scope,
)

STATUSES = ("trace_ready", "visual_only", "rule_only", "not_applicable", "missing")

# 这些方法的目标本身不是“逐步状态轨迹”，强行造编辑算例会变成第二套判分。
NOT_APPLICABLE = {
    "traversal_space": "遍历算法的空间复杂度分析，没有可逐步编辑的数据结构状态。",
    "huffman_optimality": "哈夫曼最优性证明，观察对象是证明步骤而不是结构状态。",
    "binary_number": "二叉树编号与结点数计算，适合规则题，不需要逐节点操作轨迹。",
}


def _section_for(method: str) -> str:
    key = method if method in ("bfs", "quick_partition") else f"method:{method}"
    if key not in course_registry()[0]:
        key = method
    return exercise_scope(key)[1]


def _capability_for(method: str) -> str:
    if method in METHOD_CAPABILITIES:
        return METHOD_CAPABILITIES[method]
    key = f"method:{method}" if f"method:{method}" in course_registry()[0] else method
    return course_registry()[0][key].capability


def _verification_rule(method: str, capability: str) -> str:
    if rule := method_rule_id(capability, method):
        return rule
    if has_verification_rule(capability):
        try:
            return rule_meta(capability)[0]
        except KeyError:
            return ""
    return ""


def _examples_for(method: str):
    rows = []
    for example in all_examples():
        methods = set(example.methods) | {example.algorithm}
        if method in methods:
            rows.append(example)
    return rows


def _forms_for(example) -> list[str]:
    try:
        return available_forms(public_parameters(dict(example.arguments)))
    except (ValueError, KeyError):
        return []


def _diagnostic_rules_for(method: str) -> list[dict]:
    keys = {method, f"method:{method}"}
    return [rule for rule in diagnostics.public_diagnostic_rules() if rule["topic"] in keys]


def _micro_topics_for(method: str) -> list:
    aliases = {"bfs": {"bfs"}, "quick_partition": {"quick_partition"}}
    names = aliases.get(method, {method})
    return [topic for topic in MICRO_TOPICS if topic.method in names]


def _graph_links_for_topics(topics) -> list[dict]:
    rows = []
    for topic in topics:
        for link in links_for(topic.id):
            rows.append({
                "micro_topic_id": link.micro_topic_id,
                "node_uid": link.node_uid,
                "node_name": link.node_name,
                "role": link.role,
                "review_status": link.review_status,
            })
    return rows


def _status(*, examples, forms, visual, rule: str | None, not_applicable: str) -> tuple[str, str]:
    if examples and forms:
        ids = "、".join(item.id for item in examples)
        return "trace_ready", f"可编辑示例 {ids}；可用练法 {'/'.join(forms)}。"
    if not_applicable:
        return "not_applicable", not_applicable
    if examples and not forms:
        ids = "、".join(item.id for item in examples)
        return "visual_only", f"已有示例 {ids}，但当前没有可判分的单步核对。"
    if visual:
        return "visual_only", "已有确定性图示或步骤演示，但没有可编辑算例和判分练法。"
    if rule:
        return "rule_only", f"已有验证规则 {rule}；没有可编辑轨迹。"
    return "missing", "没有示例、图示或验证规则，需要登记或明确标注不适用。"


def _row(method: str, label: str, capability: str, section: str) -> dict:
    examples = _examples_for(method)
    forms = []
    for example in examples:
        for form in _forms_for(example):
            if form not in forms:
                forms.append(form)
    visual = method in SUPPORTS
    rule = _verification_rule(method, capability)
    status, reason = _status(
        examples=examples, forms=forms, visual=visual, rule=rule,
        not_applicable=NOT_APPLICABLE.get(method, ""),
    )
    topics = _micro_topics_for(method)
    graph_links = _graph_links_for_topics(topics)
    return {
        "method": method,
        "label": label,
        "capability_id": capability,
        "section_code": section,
        "status": status,
        "reason": reason,
        "example_ids": [item.id for item in examples],
        "practice_forms": forms,
        "visual": visual,
        "visual_diagram": SUPPORTS[method].diagram if visual else "",
        "verification_rule": rule or "",
        "diagnostic_rule_ids": [item["id"] for item in _diagnostic_rules_for(method)],
        "micro_topic_ids": [item.id for item in topics],
        "graph_links": graph_links,
        "graph_link_status": "ok" if graph_links else ("none" if not topics else "unmapped"),
        "pilot_diagnostic": method in {"bfs", "quick_partition"},
    }


def _section_examples(method_keys: set[str]) -> list[dict]:
    rows = []
    for example in all_examples():
        methods = set(example.methods) | {example.algorithm}
        if methods & method_keys:
            continue
        forms = _forms_for(example)
        rows.append({
            "example_id": example.id,
            "title": example.title,
            "algorithm": example.algorithm,
            "section_codes": list(example.section_codes),
            "methods": list(example.methods),
            "practice_forms": forms,
            "status": "trace_ready" if forms else "visual_only",
        })
    return rows


def _registry_summary() -> dict:
    rules = {item["id"]: item for item in diagnostics.public_diagnostic_rules()}
    micro_ids = [topic.id for topic in MICRO_TOPICS]
    shared = [ident for ident in micro_ids if ident in rules]
    micro_without_rule = [ident for ident in micro_ids if ident not in rules]
    rule_without_micro = [ident for ident in rules if ident not in micro_ids]
    micro_without_link = [topic.id for topic in MICRO_TOPICS if not links_for(topic.id)]
    return {
        "diagnostic_rules": len(rules),
        "micro_topics": len(micro_ids),
        "shared_ids": shared,
        "micro_without_rule": micro_without_rule,
        "rule_without_micro": rule_without_micro,
        "micro_without_graph_link": micro_without_link,
        "ok": not micro_without_rule,
    }


def build_method_coverage() -> dict:
    rows = []
    method_keys = set(METHOD_NAMES)
    for method, label in METHOD_NAMES.items():
        rows.append(_row(method, label, _capability_for(method), _section_for(method)))
    for focus_id, focus in FOCUS_BY_ID.items():
        _, section = exercise_scope(focus_id)
        rows.append(_row(focus_id, focus.label, focus.capability_id, section))

    counts = {status: sum(1 for row in rows if row["status"] == status) for status in STATUSES}
    gaps = {
        "no_trace": [row["method"] for row in rows if row["status"] != "trace_ready"],
        "trace_without_diagnostic": [
            row["method"] for row in rows
            if row["status"] == "trace_ready" and not row["diagnostic_rule_ids"]
        ],
        "trace_without_graph_link": [
            row["method"] for row in rows
            if row["status"] == "trace_ready" and not row["graph_links"]
        ],
    }
    return {
        "generated_at": date.today().isoformat(),
        "scope": "数据结构 45 个方法项 + 2 个细目标",
        "summary": {
            "total": len(rows),
            **counts,
            "examples": len(all_examples()),
            "section_examples": len(_section_examples(method_keys)),
            "diagnostic_rules": len(diagnostics.public_diagnostic_rules()),
            "micro_topics": len(MICRO_TOPICS),
            "graph_links": len(links()),
            "runtime_default": "仓库 .env.example 的 P4/P5 均为 false；本机 .env 可能单独开启，矩阵不读取运行环境。",
        },
        "registry": _registry_summary(),
        "methods": rows,
        "section_examples": _section_examples(method_keys),
        "gaps": gaps,
    }


def markdown_report(data: dict) -> str:
    summary = data["summary"]
    registry = data["registry"]
    lines = [
        "# 全课程方法级覆盖矩阵（2026-12-01）",
        "",
        f"> 类型：工程记录 | 状态：已实现（只读矩阵） | 创建：2026-12-01 | 更新：{data['generated_at']} | 负责人：实施 AI Agent",
        "> 来源：`backend/tools/audits/audit_method_coverage.py` 只读汇总课程方法、示例、练法、图示、验证规则和诊断关联。",
        "> 边界：`trace_ready` 只表示仓库内有可编辑示例和至少一种可判分练法，不代表教师审校、真人试学或教学效果。",
        "",
        "## 汇总",
        "",
        "| 指标 | 数量 |",
        "| --- | ---: |",
        f"| 方法级行 | {summary['total']}（{len(METHOD_NAMES)} 方法项 + {len(FOCUS_BY_ID)} 细目标） |",
        f"| trace_ready | {summary['trace_ready']} |",
        f"| visual_only | {summary['visual_only']} |",
        f"| rule_only | {summary['rule_only']} |",
        f"| not_applicable | {summary['not_applicable']} |",
        f"| missing | {summary['missing']} |",
        f"| 预置示例 | {summary['examples']} |",
        f"| 小节级示例 | {summary['section_examples']} |",
        f"| 诊断规则 | {summary['diagnostic_rules']} |",
        f"| 微知识点 | {summary['micro_topics']} |",
        f"| 图谱关联 | {summary['graph_links']} |",
        "",
        (
            f"默认配置：{summary['runtime_default']} 默认关闭时 `edit_example`、`practice_example`、`skill_practice` 会返回 409，"
            "本矩阵不代表默认入口可直接使用。"
        ),
        "",
        "## 注册表一致性",
        "",
        (
            f"- 微知识点 {registry['micro_topics']} 个，诊断规则 {registry['diagnostic_rules']} 条；"
            f"同名 ID {len(registry['shared_ids'])} 个。"
        ),
        f"- 微知识点缺诊断规则：{registry['micro_without_rule'] or '无'}。",
        f"- 有诊断规则但无微知识点：{registry['rule_without_micro'] or '无'}。",
        f"- 微知识点缺图谱关联：{registry['micro_without_graph_link'] or '无'}。",
        "",
        "## 逐方法矩阵",
        "",
        "| 方法 | 小节 | 状态 | 示例 | 练法 | 诊断规则 | 微知识点 | 图谱 | 说明 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in data["methods"]:
        lines.append(
            f"| {row['label']} | {row['section_code']} | {row['status']} | "
            f"{'、'.join(row['example_ids']) or '—'} | {'/'.join(row['practice_forms']) or '—'} | "
            f"{'、'.join(row['diagnostic_rule_ids']) or '—'} | "
            f"{'、'.join(row['micro_topic_ids']) or '—'} | "
            f"{row['graph_link_status']} | {row['reason']} |"
        )
    lines += [
        "",
        "## 小节级可编辑示例",
        "",
        f"这些示例有可编辑/可判分练法，但对应的是小节级能力，不计入上面的 {summary['total']} 个方法级行"
        f"（{len(METHOD_NAMES)} 方法项 + {len(FOCUS_BY_ID)} 细目标）。",
        "",
        "| 示例 | 小节 | 算法 | 练法 |",
        "| --- | --- | --- | --- |",
    ]
    for row in data["section_examples"]:
        lines.append(
            f"| {row['example_id']} | {'、'.join(row['section_codes'])} | {row['algorithm']} | "
            f"{'/'.join(row['practice_forms']) or '—'} |"
        )
    lines += [
        "",
        "## 缺口",
        "",
        f"- 还没有可编辑算例的方法级行：{len(data['gaps']['no_trace'])} 个。",
        f"- 已有可编辑算例但还没有诊断规则的方法：{data['gaps']['trace_without_diagnostic'] or '无'}。",
        f"- 已有可编辑算例但还没有图谱关联的方法：{data['gaps']['trace_without_graph_link'] or '无'}。",
        "",
        (
            "`rule_only` 和 `visual_only` 不是失败：前者表示只能做规则题，后者表示只能看图示；"
            "`not_applicable` 表示该目标本身不适合逐步编辑。下一步按 P1/P2 分批补 `trace_ready`，"
            "并逐方法补微知识点、候选错因和区分题。"
        ),
    ]
    return "\n".join(lines) + "\n"

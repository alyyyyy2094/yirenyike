# -*- coding: utf-8 -*-
"""对话工作台 47 小节 × 10 项能力矩阵。

只读聚合现有注册表、覆盖清单、方法演示、外部题源和检查点规则，不连接数据库、
不调用模型。矩阵用于回答三个问题：

1. 每个小节在“教材引用、先修、典型题型、可用输入、演示步骤、带练、错步核对、
   评分、独立验证、复习”十项上分别处于什么状态；
2. 哪些缺口是工程缺口，哪些只是待教师/子 Agent 审校；
3. 发布前还需要补哪些证据，避免把“有资源”写成“已教学验收”。

口径：
- `ready`：仓库内已有可复算或可核对的实现/证据；
- `partial`：有部分实现，但缺方法级、题源或真实数据；
- `review`：工程链路存在，内容/适用性需审校；
- `missing`：没有实现或没有登记；
- `n/a`：课程不要求该维度。
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from app.services.learning_checkpoint_coaching import checkpoint_rule_ids
from app.services.learning_evaluation_methods import modes_for
from app.services.learning_examples.catalog import all_examples
from app.services.learning_external_exercises import EXTERNAL_EXERCISES
from app.services.learning_method_visuals import list_methods
from app.services.learning_prerequisites import SECTION_PREREQUISITES
from app.services.learning_public_resources import RESOURCES
from app.services.learning_source_review import SOURCE_REVIEWS
from app.services.learning_visual_inputs import section_input_kind, section_read_only_reason

DIMENSIONS = (
    "textbook", "prerequisite", "question_types", "input", "demo",
    "practice", "misstep", "scoring", "verification", "review",
)
DIMENSION_LABELS = {
    "textbook": "教材引用",
    "prerequisite": "先修",
    "question_types": "典型题型",
    "input": "可用输入",
    "demo": "演示步骤",
    "practice": "带练",
    "misstep": "错步核对",
    "scoring": "评分",
    "verification": "独立验证",
    "review": "复习",
}
STATUS_LABELS = {
    "ready": "ready", "partial": "partial", "review": "review",
    "missing": "missing", "n/a": "n/a",
}
DETERMINISTIC_MODES = frozenset({"single_choice", "fill_blank", "operation_sequence", "trace_steps"})
RUBRIC_MODES = frozenset({"concept_rubric", "proof_rubric", "programming_static"})
# 方法级可编辑算例的练法 → 矩阵题型/判分口径。只映射已有可判分形式，不把演示当成判分。
PRACTICE_FORM_MODES = {
    "operation": "operation_sequence",
    "state": "fill_blank",
    "fault": "single_choice",
    "order": "operation_sequence",
}
DEFAULT_COVERAGE = (
    Path(__file__).resolve().parents[3]
    / "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json"
)
GRAPH_PREREQUISITES = (
    Path(__file__).resolve().parents[3]
    / "docs/engineering/coverage/graph-prerequisites-2026-12-02.json"
)
REPO_ROOT = Path(__file__).resolve().parents[3]


def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


@dataclass(frozen=True)
class MatrixCell:
    status: str
    reason: str
    evidence: tuple[str, ...] = ()

    def public(self) -> dict[str, Any]:
        return {"status": self.status, "reason": self.reason, "evidence": list(self.evidence)}


def _cell(status: str, reason: str, *evidence: str) -> MatrixCell:
    assert status in STATUS_LABELS, status
    return MatrixCell(status=status, reason=reason, evidence=tuple(item for item in evidence if item))


def _resource_sections(resource: Any) -> set[str]:
    codes: set[str] = set()
    for raw in getattr(resource, "section_codes", ()) or ():
        code = str(raw)
        if code.endswith(".*"):
            prefix = code[:-2]
            codes.update(f"{prefix}.{index}" for index in range(1, 10))
        elif code:
            codes.add(code)
    return codes


def _external_by_section() -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = defaultdict(list)
    for row in EXTERNAL_EXERCISES:
        code = str(row.get("section_code") or "")
        if code:
            result[code].append(row)
    return result


def _demo_by_section() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = defaultdict(lambda: {"methods": [], "examples": []})
    for method in list_methods():
        code = str(method.get("section_code") or "")
        if code:
            result[code]["methods"].append(str(method.get("method") or ""))
    for example in all_examples():
        for code in example.section_codes:
            result[str(code)]["examples"].append(example.id)
    return result


@lru_cache(maxsize=1)
def _method_coverage() -> dict[str, Any]:
    """读取 12-02 方法级矩阵；放在函数内避免与运行时模块形成导入环。"""
    from app.services.learning_method_coverage import build_method_coverage

    return build_method_coverage()


def _interactive_by_section() -> dict[str, dict[str, Any]]:
    """把方法级练法、示例和诊断规则按小节聚合，供逐节矩阵消费。

    只读聚合，不把方法级 `trace_ready` 直接等同于小节级 ready；
    小节是否 ready 仍由 `_practice_status` 结合审核题和证据判断。
    """
    coverage = _method_coverage()
    result: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "methods": set(),
            "practice_forms": set(),
            "example_ids": set(),
            "diagnostic_rule_ids": set(),
        }
    )
    for row in coverage.get("methods") or ():
        code = str(row.get("section_code") or "")
        if not code:
            continue
        result[code]["methods"].add(str(row.get("method") or ""))
        result[code]["practice_forms"].update(row.get("practice_forms") or ())
        result[code]["example_ids"].update(row.get("example_ids") or ())
        result[code]["diagnostic_rule_ids"].update(row.get("diagnostic_rule_ids") or ())
    for row in coverage.get("section_examples") or ():
        for code in row.get("section_codes") or ():
            code = str(code or "")
            if not code:
                continue
            result[code]["practice_forms"].update(row.get("practice_forms") or ())
            if row.get("example_id"):
                result[code]["example_ids"].add(str(row["example_id"]))
    return {
        code: {
            "methods": sorted(value for value in item["methods"] if value),
            "practice_forms": sorted(value for value in item["practice_forms"] if value),
            "example_ids": sorted(value for value in item["example_ids"] if value),
            "diagnostic_rule_ids": sorted(value for value in item["diagnostic_rule_ids"] if value),
        }
        for code, item in result.items()
    }


def _checkpoint_rules() -> frozenset[str]:
    try:
        return checkpoint_rule_ids()
    except Exception:
        return frozenset()


@lru_cache(maxsize=1)
def _graph_prerequisites() -> tuple[dict[str, list[dict]], dict[str, Any]]:
    """读取只读图谱先修快照；文件不存在时退回静态先修表。"""
    if not GRAPH_PREREQUISITES.exists():
        return {}, {}
    data = json.loads(GRAPH_PREREQUISITES.read_text(encoding="utf-8"))
    rows = {
        str(code): list(item.get("incoming") or ())
        for code, item in (data.get("sections") or {}).items()
    }
    return rows, data.get("summary") or {}


def _verification_status(item: dict, method_rows: list[dict]) -> MatrixCell:
    status = (item.get("dimension_status") or {}).get("verify") or {}
    if status.get("status") == "ready":
        return _cell("ready", status.get("reason") or "已有整节确定性验证规则。",
                     "docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json")
    if item.get("rule_available") or any(row.get("verify_status") == "ready" for row in method_rows):
        return _cell("ready", "已有可复算的独立验证规则；教师审校、真实未见题和隔日复测仍是外部边界。",
                     "backend/app/services/learning_verification_rules.py")
    if method_rows and all(row.get("reading_only") for row in method_rows):
        return _cell("n/a", "课程内只要求阅读/理解，不进入独立验证。",
                     "backend/app/services/learning_goal_focus.py")
    return _cell("missing", status.get("reason") or "没有可用的独立验证规则。",
                 "backend/app/services/learning_verification_rules.py")


def _practice_modes(interactive: dict[str, Any]) -> set[str]:
    return {
        PRACTICE_FORM_MODES[form]
        for form in interactive.get("practice_forms") or ()
        if form in PRACTICE_FORM_MODES
    }


def _scoring_status(modes: Iterable[str], method_rows: list[dict],
                    interactive: dict[str, Any]) -> MatrixCell:
    values = {str(mode) for mode in modes if mode}
    for row in method_rows:
        values.update(str(mode) for mode in row.get("evaluation_modes") or () if mode)
    values.update(_practice_modes(interactive))
    deterministic = values & DETERMINISTIC_MODES
    rubric = values & RUBRIC_MODES
    if deterministic and not rubric:
        return _cell("ready", "已有客观题/结构化答案的确定性判分。",
                     "backend/app/services/learning_evaluation_methods.py")
    if deterministic and rubric:
        return _cell("partial", "客观部分可确定性判分；概念/证明/编程仍走量表或静态预检。",
                     "backend/app/services/learning_evaluation_methods.py")
    if rubric:
        return _cell("review", "只有量表/静态预检，正式评价需人工或子 Agent 复核。",
                     "backend/app/services/learning_evaluation_methods.py")
    return _cell("missing", "没有登记评分方式。",
                 "backend/app/services/learning_evaluation_methods.py")


def _misstep_status(item: dict, method_rows: list[dict], checkpoints: frozenset[str]) -> MatrixCell:
    rule_ids = {str(item.get("rule_id") or "")}
    rule_ids.update(str(row.get("rule_id") or "") for row in method_rows)
    hits = sorted(rule for rule in rule_ids if rule and rule in checkpoints)
    if hits == ["section.8.1.v1"]:
        return _cell("partial", "只有排序稳定性单选，不是步骤级首个差异定位。",
                     "backend/app/services/learning_checkpoint_coaching.py")
    if hits:
        return _cell("ready", "已有可复算的检查点/错步定位。",
                     "backend/app/services/learning_checkpoint_coaching.py", *hits[:3])
    if any(rule for rule in rule_ids if rule):
        return _cell("partial", "有整节规则，但缺少方法级错步或首个差异定位。",
                     "backend/app/services/learning_checkpoint_coaching.py")
    return _cell("missing", "没有登记错步核对规则。",
                 "backend/app/services/learning_checkpoint_coaching.py")


def _approved_inline(code: str) -> int:
    count = 0
    for row in EXTERNAL_EXERCISES:
        if str(row.get("section_code") or "") != code:
            continue
        review = SOURCE_REVIEWS.get(str(row.get("id") or ""))
        if review and review.decision == "approved" and "inline_practice" in review.allowed_uses:
            count += 1
    return count


def _practice_status(item: dict, external: list[dict], demos: dict[str, Any],
                     interactive: dict[str, Any]) -> MatrixCell:
    reviewed = int((item.get("practice") or {}).get("reviewed_question_count") or 0)
    live = int((item.get("practice") or {}).get("live_total") or 0)
    practice_examples = [
        example_id for example_id in demos.get("examples", ())
        if any(getattr(example, "id", "") == example_id and example.supports_practice
               for example in all_examples())
    ]
    approved_inline = _approved_inline(str(item.get("section_code") or ""))
    interactive_forms = list(interactive.get("practice_forms") or ())
    interactive_examples = list(interactive.get("example_ids") or ())
    has_practice_path = bool(practice_examples or interactive_forms or approved_inline)
    if reviewed and has_practice_path:
        return _cell(
            "ready",
            f"审核题 {reviewed} 道；可带练示例 {len(practice_examples)} 个；"
            f"方法级练法 {('/'.join(interactive_forms) or '无')}；"
            f"approved inline {approved_inline} 条；外部入口 {len(external)} 条（含 link_only）。",
            "backend/app/services/learning_reviewed_questions.py",
            "backend/app/services/learning_examples/catalog.py",
            "backend/app/services/learning_method_coverage.py",
            "backend/app/services/learning_source_review.py",
        )
    if reviewed or live or external or practice_examples or interactive_forms:
        detail = (
            f"审核题 {reviewed}、实库题 {live}、可带练示例 {len(practice_examples)}、"
            f"方法级练法 {('/'.join(interactive_forms) or '无')}、"
            f"approved inline {approved_inline}、外部入口 {len(external)}"
        )
        if interactive_forms and not reviewed:
            detail += "；已有确定性练法，但缺审核题或教师审校"
        else:
            detail += "；题源/许可/方法匹配仍需复核"
        return _cell(
            "partial",
            detail + "。",
            "backend/app/services/learning_reviewed_questions.py",
            "backend/app/services/learning_method_coverage.py",
            "backend/app/services/learning_external_exercises.py",
        )
    return _cell("missing", "没有直接关联题或外部练习入口。",
                 "backend/app/services/learning_reviewed_questions.py")


def _demo_status(item: dict, demos: dict[str, Any], method_rows: list[dict]) -> MatrixCell:
    code = str(item.get("section_code") or "")
    methods = set(demos.get("methods") or ())
    if code == "8.4" and methods == {"heap_sort"}:
        if any("selection-sort" in str(item) for item in demos.get("examples", ())):
            return _cell("ready", "已登记堆排序方法演示和简单选择排序逐趟示例。",
                         "backend/app/services/learning_method_visuals.py",
                         "backend/app/services/learning_examples/catalog.py")
        return _cell("partial", "只有堆排序演示，未覆盖本节主 action 的简单选择排序。",
                     "backend/app/services/learning_method_visuals.py")
    if demos.get("methods") or demos.get("examples") or method_rows:
        count = len(demos.get("methods", ())) + len(demos.get("examples", ()))
        return _cell("ready" if count else "partial",
                     f"已登记 {len(demos.get('methods', ()))} 个方法演示、{len(demos.get('examples', ()))} 个随机示例。",
                     "backend/app/services/learning_method_visuals.py",
                     "backend/app/services/learning_examples/catalog.py")
    if item.get("independent_recompute") != "yes":
        return _cell("n/a", "纯概念/目录/比较章节，课程不要求算法过程演示。",
                     "backend/app/services/learning_method_visuals.py")
    return _cell("review", "有独立复算但未登记演示；是否适用需按小节审校，不能直接判为缺失。",
                 "backend/app/services/learning_method_visuals.py",
                 "backend/app/services/learning_examples/catalog.py")


def _input_status(item: dict) -> MatrixCell:
    code = str(item.get("section_code") or "")
    kind = section_input_kind(code)
    if kind:
        return _cell("ready", f"已静态登记输入类型：{kind}；前端/API 消费仍需逐项走查。",
                     "backend/app/services/learning_visual_inputs.py")
    if item.get("independent_recompute") == "yes":
        return _cell("missing", section_read_only_reason(code) or "有独立复算但没有输入路径。",
                     "backend/app/services/learning_visual_inputs.py")
    return _cell("n/a", section_read_only_reason(code), "backend/app/services/learning_visual_inputs.py")


def _question_types_status(item: dict, method_rows: list[dict],
                           interactive: dict[str, Any]) -> MatrixCell:
    modes = {str(mode) for mode in item.get("evaluation_modes") or () if mode}
    for row in method_rows:
        modes.update(str(mode) for mode in row.get("evaluation_modes") or () if mode)
    modes.update(_practice_modes(interactive))
    if not modes:
        return _cell("missing", "没有登记题型/评价方式。",
                     "backend/app/services/learning_evaluation_methods.py")
    if len(modes) == 1:
        return _cell("partial", f"目前只有 {next(iter(modes))}，题型覆盖偏窄。",
                     "backend/app/services/learning_evaluation_methods.py")
    return _cell("ready", "已登记多种题型/评价方式：" + "、".join(sorted(modes)) + "。",
                 "backend/app/services/learning_evaluation_methods.py",
                 "backend/app/services/learning_method_coverage.py")


def _textbook_status(item: dict) -> MatrixCell:
    textbook = item.get("textbook") or {}
    visible = int(textbook.get("visible_chunk_count") or 0)
    count = int(textbook.get("chunk_count") or 0)
    private = int(textbook.get("private_chunk_count") or 0)
    source = str(textbook.get("source") or "corpus/数据结构教材.md")
    if textbook.get("section_present") and visible:
        extra = f"，其中 {private} 条为私人切片" if private else ""
        return _cell("ready", f"实库可见教材切片 {visible}/{count} 条{extra}。", source)
    if textbook.get("section_present"):
        return _cell("partial", f"教材有本节，但可见切片 {visible}/{count}。", source)
    return _cell("missing", "教材中没有定位到本节。", source)


def _prerequisite_status(prerequisites: list[str], graph_edges: list[dict]) -> MatrixCell:
    values = [str(item) for item in prerequisites if str(item).strip()]
    if graph_edges:
        sources = sorted({str(row.get("source_section") or "") for row in graph_edges if row.get("source_section")})
        return _cell(
            "review",
            (f"静态先修快照：{'、'.join(values) or '未登记'}；"
             f"图谱先修边 {len(graph_edges)} 条已登记（来源小节 {'、'.join(sources)}）；"
             "教师/教材前置确认待做。"),
            "backend/app/services/learning_prerequisites.py",
            "docs/engineering/coverage/graph-prerequisites-2026-12-02.json",
        )
    if values:
        return _cell(
            "partial",
            "静态先修快照已登记：" + "、".join(values) + "；图谱先修边、教材前置和教师确认仍是外部边界。",
            "backend/app/services/learning_prerequisites.py",
        )
    return _cell(
        "n/a",
        "课程起始节或该节没有登记先修；不是遗漏。",
        "backend/app/services/learning_prerequisites.py",
    )


def _review_status(item: dict) -> MatrixCell:
    status = (item.get("dimension_status") or {}).get("review") or {}
    value = str(status.get("status") or "")
    reason = str(status.get("reason") or "")
    if value == "ready":
        return _cell("ready", reason or "已有方法级复习/延迟复测。", "backend/app/api/consolidation.py")
    if value in {"partial", "manual_review"}:
        return _cell("partial", reason or "有通用 SM-2，但方法级延迟复测和真实数据未验证。",
                     "backend/app/api/consolidation.py")
    return _cell("missing", reason or "没有登记复习路径。", "backend/app/api/consolidation.py")


def _section_matrix(item: dict, *, external: dict[str, list[dict]], demos: dict[str, dict[str, Any]],
                    checkpoints: frozenset[str], prerequisites: list[str],
                    interactive: dict[str, dict[str, Any]],
                    graph_prerequisites: dict[str, list[dict]]) -> dict[str, Any]:
    method_rows = list(item.get("method_items") or ())
    code = str(item.get("section_code") or "")
    interaction = interactive.get(code, {})
    values = {
        "textbook": _textbook_status(item),
        "prerequisite": _prerequisite_status(prerequisites, graph_prerequisites.get(code, [])),
        "question_types": _question_types_status(item, method_rows, interaction),
        "input": _input_status(item),
        "demo": _demo_status(item, demos.get(code, {}), method_rows),
        "practice": _practice_status(item, external.get(code, []), demos.get(code, {}), interaction),
        "misstep": _misstep_status(item, method_rows, checkpoints),
        "scoring": _scoring_status(item.get("evaluation_modes") or (), method_rows, interaction),
        "verification": _verification_status(item, method_rows),
        "review": _review_status(item),
    }
    return {
        "section_code": code,
        "section_title": item.get("section_title"),
        "chapter": item.get("chapter"),
        "methods": [
            {"method": row.get("method"), "label": row.get("label"), "reading_only": row.get("reading_only")}
            for row in method_rows
        ],
        "interactive": {
            **interaction,
            "modes": sorted(_practice_modes(interaction)),
        },
        "graph_prerequisites": {
            "incoming": len(graph_prerequisites.get(code, [])),
            "sources": sorted({
                str(row.get("source_section") or "")
                for row in graph_prerequisites.get(code, [])
                if row.get("source_section")
            }),
        },
        "dimensions": {name: values[name].public() for name in DIMENSIONS},
        "gaps": [
            {"dimension": name, "status": values[name].status, "reason": values[name].reason}
            for name in DIMENSIONS if values[name].status in {"missing", "partial"}
        ],
        "review_queue": [
            {"dimension": name, "status": values[name].status, "reason": values[name].reason}
            for name in DIMENSIONS if values[name].status == "review"
        ],
    }


def _section_sort_key(item: dict) -> tuple[int, int, int]:
    code = str(item.get("section_code") or "0.0")
    parts = code.split(".")
    try:
        first = int(parts[0])
        second = int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        first, second = 999, 999
    return first, second, int(item.get("chapter") or 0)


def build_matrix(coverage_path: str | Path | None = None) -> dict[str, Any]:
    """构建 47 小节 × 10 维矩阵；返回可直接落盘的 JSON 结构。"""
    path = Path(coverage_path) if coverage_path else DEFAULT_COVERAGE
    data = json.loads(path.read_text(encoding="utf-8"))
    if len(data.get("items") or ()) != 47:
        raise ValueError(f"覆盖清单应有 47 个小节，实际 {len(data.get('items') or ())}")
    external = _external_by_section()
    demos = _demo_by_section()
    checkpoints = _checkpoint_rules()
    interactive = _interactive_by_section()
    graph_prerequisites, graph_summary = _graph_prerequisites()
    sections = [
        _section_matrix(
            item, external=external, demos=demos, checkpoints=checkpoints,
            prerequisites=list(SECTION_PREREQUISITES.get(str(item.get("section_code") or ""), ())),
            interactive=interactive, graph_prerequisites=graph_prerequisites,
        )
        for item in sorted(data["items"], key=_section_sort_key)
    ]
    counts: dict[str, Counter] = {name: Counter() for name in DIMENSIONS}
    for section in sections:
        for name in DIMENSIONS:
            counts[name][section["dimensions"][name]["status"]] += 1
    gaps = [
        {"section_code": section["section_code"], **gap}
        for section in sections for gap in section["gaps"]
    ]
    review_queue = [
        {"section_code": section["section_code"], **item}
        for section in sections for item in section["review_queue"]
    ]
    coverage = _method_coverage()
    return {
        "schema_version": "workbench-capability-matrix/1.1.0",
        "source": _relative(path),
        "method_coverage_source": "backend/app/services/learning_method_coverage.py",
        "method_coverage": {
            "summary": coverage.get("summary") or {},
            "registry_ok": bool((coverage.get("registry") or {}).get("ok")),
        },
        "graph_prerequisites": {
            "source": "docs/engineering/coverage/graph-prerequisites-2026-12-02.json",
            **(graph_summary or {}),
        },
        "dimensions": [
            {"id": name, "label": DIMENSION_LABELS[name], "counts": dict(counts[name])}
            for name in DIMENSIONS
        ],
        "summary": {
            "sections": len(sections),
            "dimensions": len(DIMENSIONS),
            "ready_cells": sum(counts[name]["ready"] for name in DIMENSIONS),
            "partial_cells": sum(counts[name]["partial"] for name in DIMENSIONS),
            "missing_cells": sum(counts[name]["missing"] for name in DIMENSIONS),
            "review_cells": sum(counts[name]["review"] for name in DIMENSIONS),
            "na_cells": sum(counts[name]["n/a"] for name in DIMENSIONS),
            "gaps": len(gaps),
            "review_queue": len(review_queue),
        },
        "sections": sections,
        "gaps": gaps,
        "review_queue": review_queue,
    }


def _status_text(value: str) -> str:
    return {
        "ready": "ready", "partial": "partial", "missing": "missing",
        "review": "review", "n/a": "n/a",
    }.get(value, value)


def to_markdown(report: dict[str, Any]) -> str:
    """生成适合 docs/audits 阅读的宽表。"""
    method_summary = (report.get("method_coverage") or {}).get("summary") or {}
    graph_summary = report.get("graph_prerequisites") or {}
    lines = [
        "# 对话工作台 47 小节 × 10 项能力矩阵（2026-12-02）",
        "",
        "> 类型：审计 | 状态：工程盘点 | 创建：2026-12-01 | 更新：2026-12-02 | 负责人：实施 AI Agent",
        "> 来源：`docs/engineering/coverage/curriculum-coverage-2026-11-22-p6b5.json`；方法级练法来自 `learning_method_coverage.py`。",
        "> 边界：只读聚合；`ready` 表示仓库内已有实现/登记，不代表教师签核、真人试学或生产发布通过。",
        "",
        "## 汇总",
        "",
        "| 维度 | ready | partial | missing | review | n/a |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for item in report["dimensions"]:
        counts = item["counts"]
        lines.append(
            f"| {item['label']} | {counts.get('ready', 0)} | {counts.get('partial', 0)} | "
            f"{counts.get('missing', 0)} | {counts.get('review', 0)} | {counts.get('n/a', 0)} |"
        )
    summary = report["summary"]
    lines += [
        "",
        f"共 {summary['sections']} 小节 × {summary['dimensions']} 维 = "
        f"{summary['sections'] * summary['dimensions']} 格；ready {summary['ready_cells']}、"
        f"partial {summary['partial_cells']}、missing {summary['missing_cells']}、"
        f"review {summary['review_cells']}、n/a {summary['na_cells']}。",
        "",
        (
            f"方法级接线：{method_summary.get('trace_ready', 0)}/{method_summary.get('total', 0)} "
            f"行 trace_ready、{method_summary.get('not_applicable', 0)} 行 n/a；"
            f"{method_summary.get('diagnostic_rules', 0)} 条诊断规则。"
            "方法级练法已计入逐节“典型题型/带练/评分”，但不把方法可编辑直接写成小节教学验收。"
        ),
        (
            f"先修接线：图谱快照 {graph_summary.get('sections_with_incoming', 0)} 节、"
            f"{graph_summary.get('mapped_edges', 0)} 条已映射边；有图谱边的小节标 `review`，"
            "教师/教材前置确认仍未完成。"
        ),
        "",
        "## 逐节矩阵",
        "",
        "| 小节 | 教材 | 先修 | 题型 | 输入 | 演示 | 带练 | 错步 | 评分 | 验证 | 复习 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for section in report["sections"]:
        values = [
            _status_text(section["dimensions"][name]["status"]) for name in DIMENSIONS
        ]
        lines.append(f"| {section['section_code']} {section['section_title']} | " + " | ".join(values) + " |")
    lines += [
        "",
        "## 需要审校的格子",
        "",
    ]
    if not report["review_queue"]:
        lines.append("无。")
    else:
        for item in report["review_queue"][:80]:
            lines.append(
                f"- `{item['section_code']}` / {DIMENSION_LABELS[item['dimension']]}：{item['reason']}"
            )
        if len(report["review_queue"]) > 80:
            lines.append(f"- ……其余 {len(report['review_queue']) - 80} 条见 JSON。")
    lines += [
        "",
        "## 工程缺口（missing/partial）",
        "",
    ]
    if not report["gaps"]:
        lines.append("无。")
    else:
        for item in report["gaps"][:120]:
            lines.append(
                f"- `{item['section_code']}` / {DIMENSION_LABELS[item['dimension']]}："
                f"{_status_text(item['status'])}，{item['reason']}"
            )
        if len(report["gaps"]) > 120:
            lines.append(f"- ……其余 {len(report['gaps']) - 120} 条见 JSON。")
    lines += [
        "",
        "## 判读规则",
        "",
        "- `ready`：仓库内已有可复算/可核对实现；不等于教学效果或教师签核。",
        "- `partial`：有部分实现，缺方法级、题源、真实数据或独立审校。",
        "- `review`：工程链路存在，内容适用性/先修关系需教师或子 Agent 审校。",
        "- `missing`：没有实现或没有登记。",
        "- `n/a`：课程不要求该维度。",
        "",
    ]
    return "\n".join(lines)

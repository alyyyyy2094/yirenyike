# -*- coding: utf-8 -*-
"""P6/A603 机器核验的审核题库目录。

题目来自确定性验证规则，固定种子可复现；每题带结构签名，供“未见题”排除。
本模块只生成目录，不写业务库；落库由 tools/runbook/install_p6_reviewed_questions.py 显式执行。
教师审校状态保持 pending，不能把 machine_checked 写成人工签核。
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
import json
import re

from app.services.learning_capabilities import CAPABILITIES
from app.services.learning_goal_focus import METHOD_CAPABILITIES
from app.services.learning_micro_topics import misconceptions_for
from app.services.learning_section_rules import METHOD_RULES
from app.services.learning_method_support import SUPPORTS
from app.services.learning_verification_rules import (
    generate_variants,
    has_verification_rule,
    instance_content,
    method_rule_id,
)

P6_REVIEW_SEED = "p6-review-20261122"
SECTIONS_PER_CATALOG = 4
METHODS_PER_CATALOG = 2
REPO_ROOT = Path(__file__).resolve().parents[3]
TEACHER_REVIEW_LEDGER = REPO_ROOT / "docs/engineering/coverage/p6-teacher-review-ledger-2026-11-22.json"


@lru_cache(maxsize=1)
def teacher_review_status() -> str:
    """审校账本全 pass 时记为 owner_confirmed；不冒充独立教师签名。"""
    if not TEACHER_REVIEW_LEDGER.exists():
        return "pending"
    data = json.loads(TEACHER_REVIEW_LEDGER.read_text(encoding="utf-8"))
    summary = data.get("summary") or {}
    if summary.get("reviewed") == summary.get("total_in_catalog") and summary.get("pass") == summary.get("total_in_catalog"):
        return "owner_confirmed"
    return "pending"


@dataclass(frozen=True)
class ReviewedQuestion:
    question_id: str
    section_code: str
    method: str
    knowledge_id: str
    question_type: str
    description: str
    options: dict[str, str]
    answer: str
    explanation: str
    hint: str
    difficulty: int
    structure_signature: str
    rule_id: str
    item_kind: str
    review_status: str
    teacher_review: str
    source: dict
    answer_fields: tuple[str, ...] = ()
    # 选项级误区绑定：{"B": {"id": "...", "claim": "..."}}；只用于错答反馈。
    option_misconceptions: dict[str, dict[str, str]] = field(default_factory=dict)


def _bind_misconceptions(options: dict[str, str], answer: str,
                         section_code: str, method: str) -> dict[str, dict[str, str]]:
    items = misconceptions_for(section_code, method)
    if not items or not options:
        return {}
    answer_letters = set(re.findall(r"[A-Za-z]", (answer or "").upper()))
    wrong = [letter for letter in options if letter.upper() not in answer_letters]
    return {letter: items[index % len(items)] for index, letter in enumerate(wrong)}


def _section_capabilities() -> dict[str, str]:
    result: dict[str, str] = {}
    for capability in CAPABILITIES:
        if len(capability.section_names) != 1:
            continue
        code = capability.section_names[0].split(" ", 1)[0]
        result[code] = capability.capability_id
    if len(result) != 47:
        raise ValueError(f"应覆盖 47 个小节，实际 {len(result)}")
    return result


def _from_instance(instance, section_code: str, method: str, item_kind: str) -> ReviewedQuestion:
    content = instance_content(instance)
    question_type = str(content.get("question_type") or "single_choice")
    options = dict(content.get("question_options") or {})
    answer_fields = tuple(content.get("answer_fields") or ())
    question_id = f"p6.{section_code}.{method or 'section'}.{instance.signature[:10]}"
    return ReviewedQuestion(
        question_id=question_id,
        section_code=section_code,
        method=method,
        knowledge_id=f"ds.{section_code}" + (f".{method}" if method else ""),
        question_type=question_type,
        description=str(content.get("question_description") or ""),
        options=options,
        answer=str(content.get("question_answer") or ""),
        explanation=str(content.get("question_explanation") or ""),
        hint=str(content.get("hint") or ""),
        difficulty=int(instance.difficulty),
        structure_signature=instance.signature,
        rule_id=instance.rule_id,
        item_kind=item_kind,
        review_status="machine_checked",
        teacher_review=teacher_review_status(),
        source=dict(instance.source),
        answer_fields=answer_fields,
        option_misconceptions=_bind_misconceptions(options, str(content.get("question_answer") or ""),
                                                   section_code, method),
    )


@lru_cache(maxsize=1)
def catalog() -> tuple[ReviewedQuestion, ...]:
    """47 小节各 4 题，P6 新增方法各 2 题；按结构签名全局去重。"""
    sections = _section_capabilities()
    seen: set[str] = set()
    rows: list[ReviewedQuestion] = []

    def add(instance, section_code: str, method: str, item_kind: str) -> None:
        if instance.signature in seen:
            return
        seen.add(instance.signature)
        rows.append(_from_instance(instance, section_code, method, item_kind))

    for code, capability_id in sections.items():
        if not has_verification_rule(capability_id):
            continue
        variants = generate_variants(capability_id, SECTIONS_PER_CATALOG,
                                     f"{P6_REVIEW_SEED}:section:{code}", minimum=3)
        for index, instance in enumerate(variants):
            add(instance, code, "", "practice" if index % 2 == 0 else "independent_check")

    for method in sorted(SUPPORTS):
        capability_id = METHOD_CAPABILITIES[method]
        if not method_rule_id(capability_id, method):
            continue
        variants = generate_variants(capability_id, METHODS_PER_CATALOG,
                                     f"{P6_REVIEW_SEED}:method:{method}",
                                     method=method, minimum=METHODS_PER_CATALOG)
        for instance in variants:
            add(instance, support_section(method), method, "independent_check")
    return tuple(rows)


def support_section(method: str) -> str:
    support = SUPPORTS.get(method)
    if support is None:
        raise KeyError(method)
    return support.section_code


@lru_cache(maxsize=1)
def by_section() -> dict[str, tuple[ReviewedQuestion, ...]]:
    result: dict[str, list[ReviewedQuestion]] = {}
    for row in catalog():
        result.setdefault(row.section_code, []).append(row)
    return {code: tuple(rows) for code, rows in result.items()}


@lru_cache(maxsize=1)
def by_method() -> dict[str, tuple[ReviewedQuestion, ...]]:
    result: dict[str, list[ReviewedQuestion]] = {}
    for row in catalog():
        if row.method:
            result.setdefault(row.method, []).append(row)
    return {method: tuple(rows) for method, rows in result.items()}


@lru_cache(maxsize=64)
def practice_variants(section_code: str, method: str, question_type: str = "") -> tuple[ReviewedQuestion, ...]:
    """用已登记规则补足对话练习。固定种子让待答题能跨刷新复算。"""
    from app.services.learning_goal_plan import METHOD_SECTION

    if method not in METHOD_RULES or METHOD_SECTION.get(method) != section_code:
        return ()
    seed = f"chat-practice-v1:{section_code}:{method}"
    if question_type == "Fill_blanks" and method == "merge_sort_full":
        seed += ":sequence-fill"
    variants = generate_variants(METHOD_CAPABILITIES[method], 6, seed, method=method, minimum=1)
    rows = [
        replace(_from_instance(instance, section_code, method, "practice"), teacher_review="pending")
        for instance in variants
    ]
    if question_type == "Fill_blanks" and method == "merge_sort_full":
        # 复用已核验的归并结果轨迹，显式改为逐项填写，供对话带练恢复与判分。
        rows = [
            replace(row, question_type=question_type, options={}, option_misconceptions={},
                    item_kind="practice_sequence_fill",
                    description=row.description.removesuffix("（ ）。") + "什么？请按顺序填写整数，以逗号分隔。",
                    answer=",".join(map(str, row.source["instance"]["result"])))
            for row in rows
        ]
    return tuple(row for row in rows if not question_type or row.question_type == question_type)


def signatures() -> set[str]:
    return {row.structure_signature for row in catalog()}


def summary() -> dict:
    sections = _section_capabilities()
    per_section = by_section()
    return {
        "schema": "p6-reviewed-questions/1.0.0",
        "seed": P6_REVIEW_SEED,
        "sections": len(sections),
        "sections_with_catalog": len(per_section),
        "questions": len(catalog()),
        "methods": len(by_method()),
        "min_per_section": min((len(per_section.get(code, ())) for code in sections), default=0),
        "underfilled_sections": sorted(
            code for code in sections if len(per_section.get(code, ())) < 3
        ),
        "teacher_review": teacher_review_status(),
        "note": "machine_checked 只表示程序复算与结构签名通过；owner_confirmed 表示项目负责人确认，不等于独立教师签名。",
    }


def validate() -> list[str]:
    errors: list[str] = []
    sections = _section_capabilities()
    rows = catalog()
    if len(rows) < 141:
        errors.append(f"审核题库至少应有 141 题，实际 {len(rows)}")
    per_section = by_section()
    for code in sorted(sections):
        if len(per_section.get(code, ())) < 3:
            errors.append(f"小节 {code} 的审核题库少于 3 题")
    if len(per_section.get("5.7", ())) < 3:
        errors.append("5.7 并查集必须至少有 3 道审核题")
    ids: set[str] = set()
    signatures_seen: set[str] = set()
    for row in rows:
        owner = f"题目 {row.question_id}"
        if row.question_id in ids:
            errors.append(f"{owner} 的 question_id 重复")
        ids.add(row.question_id)
        if row.structure_signature in signatures_seen:
            errors.append(f"{owner} 的结构签名重复")
        signatures_seen.add(row.structure_signature)
        if row.question_type not in {"single_choice", "Fill_blanks"}:
            errors.append(f"{owner} 的题型未登记：{row.question_type!r}")
        if row.question_type == "single_choice":
            if set(row.options) != set("ABCD"):
                errors.append(f"{owner} 的单选选项不是 A/B/C/D")
            elif row.answer not in row.options:
                errors.append(f"{owner} 的答案不在选项中")
        elif not row.answer_fields:
            errors.append(f"{owner} 的填空缺少 answer_fields")
        if not row.description.strip():
            errors.append(f"{owner} 缺少题面")
        if not row.explanation.strip():
            errors.append(f"{owner} 缺少解析")
        if not 1 <= row.difficulty <= 5:
            errors.append(f"{owner} 的难度越界")
        if row.review_status != "machine_checked":
            errors.append(f"{owner} 的 review_status 必须保持 machine_checked")
        if row.teacher_review not in {"pending", "owner_confirmed"}:
            errors.append(f"{owner} 的 teacher_review 状态非法：{row.teacher_review}")
        if teacher_review_status() == "pending" and row.teacher_review == "owner_confirmed":
            errors.append(f"{owner} 不能在没有审校账本时标 owner_confirmed")
        if row.method and not method_rule_id(METHOD_CAPABILITIES[row.method], row.method):
            errors.append(f"{owner} 的方法规则未注册")
    return errors

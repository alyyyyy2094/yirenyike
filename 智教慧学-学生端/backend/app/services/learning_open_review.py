"""开放题反馈以作答原话为证据，保留版本化量表和待复核状态。"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.learning_evaluation_methods import RUBRICS
from app.services.security import sanitize_assistant_reply


PROFILES = {
    "concept": (
        ("概念与结论", "说明概念并区分容易混淆的定义。"),
        ("解释与例证", "用适当例子解释定义或结论的含义。"),
        ("适用条件", "指出假设、约定或不适用的情况。"),
    ),
    "reasoning": (
        ("结论与目标", "给出清晰结论并回应题目要求。"),
        ("推理步骤", "交代初始条件、关键步骤以及步骤之间的依据。"),
        ("边界和反例", "检查特殊输入、多解或反例是否影响结论。"),
    ),
    "proof": (
        ("假设与待证结论", "写清对象、前提、量词和要得到的结论。"),
        ("推导依据", "说明关键等价、归纳、不变量或反证依赖的理由。"),
        ("覆盖与严谨性", "检查初始情形、分类完整性与反例。"),
    ),
    "complexity": (
        ("输入规模与结论", "定义规模变量和被比较的代价。"),
        ("计数或递推依据", "从循环次数、递推式或摊还分析推出界。"),
        ("复杂度口径与边界", "区分最坏、平均、摊还和额外空间等口径。"),
    ),
    "programming": (
        ("输入输出与约束", "说明输入范围、可变状态和期望输出。"),
        ("实现思路与不变量", "检查关键状态更新、终止条件和副作用。"),
        ("边界用例", "指出适合验证的空输入、极端输入和失败用例。"),
    ),
    "writing": (
        ("观点与任务", "看是否回应问题并给出清楚、可辨认的观点。"),
        ("材料与论据", "区分可核对的证据、个人判断和推论。"),
        ("结构与表达", "检查段落组织、概念指代与表述是否清楚。"),
    ),
}
_P6_RUBRICS = {row.rubric_id: row for row in RUBRICS.values()}
KEYS = ("answer", "evidence", "limits")
_GRADE_LANGUAGE = re.compile(r"\d+(?:\.\d+)?\s*(?:分(?:$|[，。；！、\s])|/\s*\d+)|正式得分|判定通过|达到掌握")


class OpenReviewFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    criterion: Literal["answer", "evidence", "limits"]
    quote: str = Field(default="", max_length=250)
    suggestion: str = Field(min_length=1, max_length=220)


class OpenReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    profile: Literal["concept", "reasoning", "proof", "complexity", "programming", "writing"]
    response: str = Field(min_length=1, max_length=4000)
    findings: list[OpenReviewFinding] = Field(min_length=1, max_length=3)
    rubric_id: str | None = Field(default=None, max_length=80)


def open_review(args: OpenReviewInput, sources: list[tuple[str, str]]) -> dict:
    response = args.response.strip()
    source_turn = next((ref for ref, text in sources if response and response in text), None)
    if source_turn is None:
        raise ValueError("请使用学生提交的完整作答原话或已确认的附件摘录。")
    findings = {item.criterion: item for item in args.findings}
    if len(findings) != len(args.findings):
        raise ValueError("每项反馈只能出现一次。")
    p6 = _P6_RUBRICS.get(args.rubric_id or "")
    if args.rubric_id and not p6:
        raise ValueError("该专题量表未登记。可以使用通用开放题量表。")
    if p6 and (p6.mode == "programming_static") != (args.profile == "programming"):
        raise ValueError("该专题量表与当前作答类型不匹配。")
    criteria = []
    for key, (label, expectation) in zip(KEYS, PROFILES[args.profile]):
        finding = findings.get(key)
        quote = finding.quote.strip() if finding else ""
        if quote and quote not in response:
            raise ValueError(f"「{label}」的引文无法在学生原话中核对。")
        suggestion = sanitize_assistant_reply(finding.suggestion).strip() if finding else ""
        if _GRADE_LANGUAGE.search(suggestion):
            raise ValueError("逐项建议中不能给正式分数或通过判定。")
        criteria.append({
            "id": key,
            "label": label,
            "expectation": expectation,
            "quote": quote or None,
            "suggestion": suggestion or "这项证据不足，待进一步复核。",
        })
    return {
        "rubric_id": f"open.{args.profile}.v1", "profile": args.profile,
        "topic_rubric_id": p6.rubric_id if p6 else None,
        "topic_checkpoints": [label for label, _ in p6.claims] if p6 else [],
        "source_turn": source_turn, "criteria": criteria,
        "review_status": "pending_manual_review", "formal_score": None, "recorded_grade": False,
    }

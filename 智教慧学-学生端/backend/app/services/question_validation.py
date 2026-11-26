"""生成题独立校验：答案一致性、选项歧义、近似重复和来源提示。

生成器只产草稿；本模块做确定性复核，不调用模型。它只给结论和理由，
不替人工确认，也不自动改判分口径。
"""
from __future__ import annotations

import hashlib
import re

from sqlalchemy import select

from app.models.question import Question
from app.services.question_lint import lint_question

_OPTION_PREFIX = re.compile(r"^\s*([A-D])[\.、,:：]?\s*(.*)$", re.S)
_SPACE = re.compile(r"\s+")
_PUNCT = re.compile(r"[\s，。！？；：、“”‘’（）()\[\]【】,.!?;:'\"]+")


def normalize_stem(text: str) -> str:
    return _PUNCT.sub("", (text or "").strip().lower())


def signature(text: str, options: list[str] | None = None) -> str:
    parts = [normalize_stem(text)]
    for option in options or []:
        body = _OPTION_PREFIX.match(str(option))
        parts.append(normalize_stem(body.group(2) if body else str(option)))
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def _option_bodies(options: list[str]) -> list[str]:
    bodies = []
    for option in options:
        match = _OPTION_PREFIX.match(str(option))
        bodies.append((match.group(2) if match else str(option)).strip())
    return bodies


def validate_draft(*, question_type: str, description: str, answer: str,
                   options: list[str] | None, explanation: str | None = None,
                   difficulty: int = 3, existing_signatures: set[str] | None = None) -> dict:
    """校验一道生成草稿；返回 status/reasons/signature。"""
    reasons: list[str] = []
    hard: list[str] = []
    qtype = (question_type or "").strip()
    description = (description or "").strip()
    answer = (answer or "").strip()
    options = [str(item).strip() for item in (options or []) if str(item).strip()]
    existing = existing_signatures or set()

    if not description:
        hard.append("题干为空")
    if not answer:
        hard.append("答案为空")
    if not 1 <= int(difficulty or 0) <= 5:
        reasons.append("难度不在 1～5，按 3 处理")

    if qtype in {"single_choice", "multiple_choice"}:
        if len(options) < 2:
            hard.append("选择题至少要有 2 个选项")
        elif len(options) != 4:
            reasons.append("选择题不是 4 个选项，需人工确认")
        bodies = _option_bodies(options)
        normalized = [_SPACE.sub("", body) for body in bodies]
        if len(normalized) != len(set(normalized)):
            hard.append("选项重复")
        letters = set(re.findall(r"[A-Za-z]", answer.upper()))
        prefixes = {match.group(1) for option in options if (match := _OPTION_PREFIX.match(option))}
        if not letters:
            hard.append("选择题答案必须是选项字母")
        if letters - prefixes:
            hard.append("答案字母不在选项中")
        if qtype == "single_choice" and len(letters) != 1:
            hard.append("单选题只能有一个答案字母")
        if qtype == "multiple_choice" and len(letters) < 2:
            reasons.append("多选题答案少于两个字母")
        # 选项内嵌解释/推导容易泄底，交给人工确认而不是直接拒绝。
        for warning in lint_question(qtype, description, options, answer):
            if "泄底" in warning or "重复" in warning:
                reasons.append(warning)

    sig = signature(description, options)
    if sig in existing:
        hard.append("与本课程已有题目近似重复")
    if explanation and normalize_stem(explanation) and normalize_stem(explanation) == normalize_stem(description):
        reasons.append("解析与题干文本完全重合，需人工确认")

    status = "rejected" if hard else ("needs_review" if reasons else "accepted")
    return {
        "status": status,
        "reasons": [*hard, *reasons][:8],
        "signature": sig,
    }


async def validate_batch(db, items: list, course_id: int) -> list[dict]:
    """批量校验；和本课程现有题目及同批草稿做近似重复检查。"""
    rows = (await db.execute(select(Question.question_description, Question.question_options)
                             .where(Question.course_id == course_id))).all()
    seen = {signature(description, _as_options(options)) for description, options in rows}
    results = []
    for item in items:
        options = getattr(item, "question_options", None)
        result = validate_draft(
            question_type=getattr(item, "question_type", ""),
            description=getattr(item, "question_description", ""),
            answer=getattr(item, "question_answer", ""),
            options=_as_options(options),
            explanation=getattr(item, "question_explanation", None),
            difficulty=int(getattr(item, "question_difficulty", 3) or 3),
            existing_signatures=seen,
        )
        seen.add(result["signature"])
        results.append(result)
    return results


def _as_options(value) -> list[str] | None:
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, tuple):
        return [str(item) for item in value]
    return None

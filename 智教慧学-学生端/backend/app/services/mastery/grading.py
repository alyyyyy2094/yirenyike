"""题型映射、确定性判分与错因分类。

模型只能预检/建议；单选/填空由确定性答案判分，概念/证明/编程必须人工复核。
"""
from __future__ import annotations

from typing import Any, Literal

QuestionType = Literal["MEMORY", "PROCEDURE", "CONCEPT", "DESIGN"]
EvaluationMode = Literal["single_choice", "fill_blank", "concept", "proof", "program", "manual"]
ErrorClass = Literal["structural", "deviation", "application", "metacognitive"]


def classify_question(*, question_type: str = "", mode: str = "") -> QuestionType:
    text = f"{question_type} {mode}".lower()
    if any(key in text for key in ("concept", "概念", "feynman", "复述")):
        return "CONCEPT"
    if any(key in text for key in ("design", "设计", "开放", "编程", "program")):
        return "DESIGN"
    if any(key in text for key in ("procedure", "步骤", "算法", "证明")):
        return "PROCEDURE"
    return "MEMORY"


def evaluation_mode(question_type: QuestionType) -> EvaluationMode:
    return {
        "MEMORY": "single_choice",
        "PROCEDURE": "proof",
        "CONCEPT": "concept",
        "DESIGN": "program",
    }[question_type]


def grade_deterministic(*, mode: str, answer: str, expected: str) -> dict[str, Any]:
    """只对确定性题型判分；其余返回 needs_review，不冒充通过。"""
    normalized_mode = mode.lower()
    if normalized_mode in {"single_choice", "choice"}:
        actual = answer.strip().upper()
        target = expected.strip().upper()
        return {"status": "graded", "correct": actual == target, "expected": target}
    if normalized_mode in {"fill_blank", "blank", "text"}:
        actual = "".join(answer.split()).lower()
        target = "".join(expected.split()).lower()
        return {"status": "graded", "correct": actual == target, "expected": expected}
    if normalized_mode in {"concept", "proof", "program", "manual"}:
        return {
            "status": "needs_review", "correct": None, "expected": None,
            "requires_manual_review": True,
            "message": "该题型只做预检，必须人工复核；模型不能单独宣布通过。",
        }
    return {"status": "needs_review", "correct": None, "expected": None,
            "requires_manual_review": True}


def classify_error(*, expected: str = "", actual: str = "", mode: str = "",
                   answer_fields: list[str] | None = None) -> ErrorClass:
    """粗粒度错因提示，进入诊断/P7 证据，不直接改掌握度。"""
    del mode
    if answer_fields and len(answer_fields) > 1:
        left = [item.strip() for item in actual.split(",")]
        if len(left) != len(answer_fields):
            return "structural"
    if expected and actual and len(actual.strip()) == len(expected.strip()):
        differences = sum(a != b for a, b in zip(actual.strip(), expected.strip()))
        if 0 < differences <= max(1, len(expected) // 3):
            return "deviation"
    if expected and actual and expected.strip() and actual.strip() and expected[0] == actual[0]:
        return "application"
    return "metacognitive"

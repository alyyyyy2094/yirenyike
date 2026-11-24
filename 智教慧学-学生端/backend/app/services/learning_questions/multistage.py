"""多阶段出题：Explore → Plan → Quiz，题库优先，动态只做选题/变式。

本模块不调用模型、不限自由生成；返回的题面公开字段不包含答案/解析/提示。
正式练习/验证仍走原任务与 P6 评价边界。
"""
from __future__ import annotations

import random
from typing import Any

from app.services.fill_grading import score_fill
from app.services.learning_reviewed_questions import ReviewedQuestion, by_section, catalog


def _public(question) -> dict[str, Any]:
    return {
        "question_id": question.question_id,
        "section_code": question.section_code,
        "method": question.method,
        "question_type": question.question_type,
        "knowledge_id": question.knowledge_id,
        "description": question.description,
        "options": dict(question.options or {}),
        "answer_fields": list(question.answer_fields or ()),
        "difficulty": question.difficulty,
        "rule_id": question.rule_id,
        "review_status": question.review_status,
        "teacher_review": question.teacher_review,
        "source": {
            "kind": (question.source or {}).get("kind"),
            "rule_id": (question.source or {}).get("rule_id"),
        },
    }


def explore(section_code: str | None = None, *, limit: int = 8) -> dict[str, Any]:
    """Explore：只读统计当前题库覆盖，不生成题。"""
    if section_code:
        rows = list(by_section().get(section_code, ()))
        return {"section_code": section_code, "available": len(rows),
                "methods": sorted({row.method for row in rows if row.method})}
    rows = list(catalog())
    return {
        "available": len(rows),
        "sections": len({row.section_code for row in rows}),
        "methods": len({row.method for row in rows if row.method}),
        "limit": max(1, min(limit, 30)),
    }


def plan_quiz(section_code: str, *, count: int = 3, difficulty: int | None = None,
              seed: int | None = None) -> dict[str, Any]:
    """Plan：从已审核题库选题；不足时明确 gap，不用模型补题。"""
    rows = [row for row in by_section().get(section_code, ())
            if difficulty is None or row.difficulty == difficulty]
    if not rows:
        return {
            "section_code": section_code, "items": [], "gap": "no_reviewed_question",
            "fallback": "使用 P6 题库或先补题；本模块不生成无审核题目。",
        }
    rng = random.Random(seed if seed is not None else 0)
    chosen = list(rows)
    rng.shuffle(chosen)
    items = chosen[:max(1, min(count, 10))]
    return {
        "section_code": section_code,
        "items": [{
            "question_id": item.question_id,
            "question_type": item.question_type,
            "difficulty": item.difficulty,
            "method": item.method,
        } for item in items],
        "explore": explore(section_code),
        "source": "reviewed_question_bank",
    }


def quiz(section_code: str, *, count: int = 3, difficulty: int | None = None,
         seed: int | None = None) -> dict[str, Any]:
    """Quiz：返回公开题面；答案/解析/提示不进入公开载荷。"""
    plan = plan_quiz(section_code, count=count, difficulty=difficulty, seed=seed)
    by_id = {row.question_id: row for row in by_section().get(section_code, ())}
    return {
        "section_code": section_code,
        "questions": [_public(by_id[item["question_id"]]) for item in plan["items"]
                      if item["question_id"] in by_id],
        "gap": plan.get("gap"),
        "source": "reviewed_question_bank",
        "answer_policy": "withhold_until_submit",
    }


def grade(question_id: str, answer: str) -> dict[str, Any]:
    """用既有规则判分选择和填空。其余题型返回人工复核边界。"""
    row = next((item for item in catalog() if item.question_id == question_id), None)
    if row is None:
        return {"status": "not_found", "correct": None}
    return grade_question(row, answer)


def grade_question(row: ReviewedQuestion, answer: str) -> dict[str, Any]:
    if row.question_type == "single_choice":
        actual = (answer or "").strip().upper()
        correct = actual == str(row.answer or "").strip().upper()
        return {
            "status": "graded", "correct": correct,
            "expected": str(row.answer or "").strip().upper(),
            "explanation": row.explanation,
            "hint": row.hint,
            "source": _public(row)["source"],
        }
    if row.question_type in {"fill", "Fill_blanks"}:
        score = score_fill(row.answer, answer)
        return {
            "status": "graded", "correct": score == 10.0,
            "expected": row.answer, "explanation": row.explanation,
            "hint": row.hint, "source": _public(row)["source"],
        }
    return {
        "status": "needs_review", "correct": None,
        "requires_manual_review": True,
        "question_type": row.question_type,
        "message": "该题型只做预检，必须人工复核。",
    }

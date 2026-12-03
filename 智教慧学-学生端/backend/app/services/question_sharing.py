"""题库共享决策：只公开人工核对通过的少量单选试卷题。

2026-11-08 决策：94 道 `owner_id IS NULL,is_public=false` 的试卷题不批量公开；
只把下列 10 道与八章 47 小节直接相关、L0+L1 体检通过、内容经人工核对的
单选题开放为普通练习。公开题不进入 independent_check，独立验证仍只来自
规则族或旧双专题受控资源。

工具 `tools/archive/share_reviewed_questions.py` 默认 dry-run；`--apply` 才写库。
"""
from __future__ import annotations

import hashlib
import json
import re

from app.services.answer_verify import verify_question
from app.services.learning_capabilities import CAPABILITIES

# 题号 -> 内容哈希（题干 + 选项 + 答案，去空白后规范化）
REVIEWED_SHARED_QUESTIONS: dict[int, str] = {
    53: "d537d62c8d76e3d8",
    54: "a5176cbce6e9a231",
    55: "bd87fd55b0a77b71",
    56: "0563306b5b123c07",
    57: "7092fbddc239d9cd",
    58: "9b0a2e79a7d00973",
    59: "c9fef2b0b32492da",
    60: "05721fba4ffb8591",
    76: "b3767b68c6df02a4",
    77: "24e73c0857f3c7da",
}

REVIEWED_SHARED_IDS = frozenset(REVIEWED_SHARED_QUESTIONS)
REVIEWED_SECTION_NODES = frozenset(
    name
    for capability in CAPABILITIES
    for name in capability.practice_node_names
)


def normalize_content(value) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def question_content_hash(description, options, answer) -> str:
    if isinstance(options, dict):
        payload_options = {str(key): normalize_content(value) for key, value in sorted(options.items())}
    elif isinstance(options, list):
        payload_options = [normalize_content(item) for item in options]
    else:
        payload_options = options
    payload = json.dumps({
        "description": normalize_content(description),
        "options": payload_options,
        "answer": normalize_content(answer),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def share_decision(row) -> tuple[bool, str]:
    """判断一行题库记录是否可按本轮决策共享；返回 (eligible, reason)。"""
    question_id = getattr(row, "question_id", None)
    expected = REVIEWED_SHARED_QUESTIONS.get(question_id)
    if expected is None:
        return False, "not_in_allowlist"
    if getattr(row, "owner_id", None) is not None:
        return False, "not_shared_owner"
    if getattr(row, "question_type", None) != "single_choice":
        return False, "not_single_choice"
    if getattr(row, "kg_node_name", None) not in REVIEWED_SECTION_NODES:
        return False, "outside_47_sections"
    actual = question_content_hash(
        getattr(row, "question_description", ""),
        getattr(row, "question_options", None),
        getattr(row, "question_answer", ""),
    )
    if actual != expected:
        return False, "content_changed"
    result = verify_question(row)
    if result.verdict != "ok":
        return False, f"answer_verification_{result.verdict}"
    if getattr(row, "is_public", False):
        return True, "already_public"
    return True, "eligible"


def decision_report(rows) -> list[dict]:
    report = []
    for row in rows:
        eligible, reason = share_decision(row)
        report.append({
            "question_id": row.question_id,
            "kg_node_name": row.kg_node_name,
            "question_type": row.question_type,
            "owner_id": row.owner_id,
            "is_public": row.is_public,
            "content_hash": question_content_hash(
                row.question_description, row.question_options, row.question_answer
            ),
            "eligible": eligible,
            "reason": reason,
        })
    return report

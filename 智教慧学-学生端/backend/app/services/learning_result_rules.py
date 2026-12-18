"""作答记录的统一判定：跳过哨兵、对错结果与当前题身份校验。

学情、刷题流与推荐入口共用这一份判断，避免各处各自解释
`__skipped__`、未判分行和身份不匹配的旧记录。
"""
from __future__ import annotations

import math

from app.services.kg_identity import same_identity

SKIPPED_ANSWER_SENTINEL = "__skipped__"
PASS_SCORE = 6.0


def is_skipped_record(record) -> bool:
    """跳过落痕行：哨兵答案且两项判分均为空。"""
    return (
        getattr(record, "do_stu_answer", None) == SKIPPED_ANSWER_SENTINEL
        and getattr(record, "do_isTrue", None) is None
        and getattr(record, "do_score", None) is None
    )


def _judge(is_correct, score, answer) -> str | None:
    if answer == SKIPPED_ANSWER_SENTINEL and is_correct is None and score is None:
        return "skipped"
    if isinstance(is_correct, bool):
        return "right" if is_correct else "wrong"
    if isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score):
        return "right" if score >= PASS_SCORE else "wrong"
    return None


def record_result(record) -> str | None:
    """返回 right / wrong / skipped；未判分返回 None。"""
    return _judge(
        getattr(record, "do_isTrue", None),
        getattr(record, "do_score", None),
        getattr(record, "do_stu_answer", None),
    )


def result_from_fields(is_correct, score, answer) -> str | None:
    return _judge(is_correct, score, answer)


def record_matches_question(record, question) -> bool:
    if record is None:
        return False
    if (record.course_id, record.kg_id) != (question.course_id, question.kg_id):
        return False
    return same_identity(
        record.kg_node_name, record.kg_node_uid,
        question.kg_node_name, question.kg_node_uid,
    )


def latest_state(record, question) -> str:
    """最新记录相对当前题的状态：untouched / right / wrong / skipped。

    身份不匹配或未判分都按 untouched 处理，不能回退到更早的成绩。
    """
    if not record_matches_question(record, question):
        return "untouched"
    return record_result(record) or "untouched"


def state_from_fields(record_id, record_course, record_graph, record_node, record_uid,
                      is_correct, score, answer, question) -> str:
    """SQL 投影行版本的最新状态判定（与 latest_state 同口径）。"""
    if record_id is None:
        return "untouched"
    if record_course != question.course_id or record_graph != question.kg_id:
        return "untouched"
    if not same_identity(record_node, record_uid,
                         question.kg_node_name, question.kg_node_uid):
        return "untouched"
    return result_from_fields(is_correct, score, answer) or "untouched"

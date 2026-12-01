"""微知识点试点的只读练习/验证投影。

不新建第二套题库：从现有审核题目录按小节取题，并把已有的选项误区绑定
和验证规则映射到 4 个微知识点。它回答“这个微知识点能不能练、能不能验证”，
不创建任务、不判分、不写掌握度。
"""
from __future__ import annotations

from app.services.learning_micro_topics import MICRO_TOPICS, MicroTopic
from app.services.learning_reviewed_questions import by_section


def drill_for(topic: MicroTopic) -> dict:
    questions = by_section().get(topic.section_code, ())
    question_ids = [item.question_id for item in questions[:4]]
    misconception_ids: list[str] = []
    for item in questions:
        for value in item.option_misconceptions.values():
            ident = str(value.get("id") or "")
            if ident and ident not in misconception_ids:
                misconception_ids.append(ident)
    can_verify = bool(topic.verification_rule and question_ids)
    return {
        "id": topic.id,
        "label": topic.label,
        "section_code": topic.section_code,
        "verification_rule": topic.verification_rule,
        "question_ids": question_ids,
        "misconception_ids": misconception_ids[:8],
        "can_verify": can_verify,
        "basis": "复用现有审核题、选项误区和验证规则；不新建题库或题包。",
    }


def public_micro_topic_drills() -> list[dict]:
    return [drill_for(topic) for topic in MICRO_TOPICS]

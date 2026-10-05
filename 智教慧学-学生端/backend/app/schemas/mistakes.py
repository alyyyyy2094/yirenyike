"""错题统计契约：客观汇总，不宣称诊断了具体误区。"""
from datetime import datetime
from pydantic import BaseModel


class MistakePattern(BaseModel):
    course_id: int | None
    kg_id: int | None
    node_name: str | None
    wrong_question_count: int
    question_type_counts: dict[str, int]
    last_recorded_at: datetime | None
    summary: str


class MistakePatternsResponse(BaseModel):
    total_wrong_questions: int
    total_patterns: int
    items: list[MistakePattern]
    basis: str = "每道题最后保存的答题结果；非作答次数或误区诊断"

"""学习过程事件 ORM 模型（迁移 063）。

只记录白名单内的学习动作（打开题目、改答案、看提示、自评、错因确认等），
不记录鼠标轨迹、按键内容或剪贴板；每条事件按 (stu_id, client_event_id) 幂等。
"""
from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index,
    Integer, JSON, String, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")
_JSONB = JSONB().with_variant(JSON(), "sqlite")

EVENT_TYPES = (
    "question_opened",
    "answer_changed",
    "hint_viewed",
    "explanation_viewed",
    "self_assessment",
    "ability_check",
    "misconception_feedback",
    "review_recalled",
    "review_rated",
)
SOURCE_TYPES = ("practice", "operation", "review", "runtime", "study")


class LearningProcessEvent(Base):
    __tablename__ = "learning_process_events"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    course_id = Column(BigInteger, nullable=True)
    kg_id = Column(BigInteger, nullable=True)
    kg_node_uid = Column(String(36), nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    source_type = Column(String(24), nullable=False)
    source_id = Column(String(64), nullable=True)
    event_type = Column(String(40), nullable=False)
    client_event_id = Column(String(64), nullable=False)
    occurred_at = Column(DateTime, nullable=False)
    server_at = Column(DateTime, nullable=False, server_default=func.now())
    payload = Column(_JSONB, nullable=True)

    __table_args__ = (
        UniqueConstraint("stu_id", "client_event_id", name="uq_learning_process_event_client"),
        CheckConstraint(
            "event_type IN ('question_opened','answer_changed','hint_viewed',"
            "'explanation_viewed','self_assessment','ability_check',"
            "'misconception_feedback','review_recalled','review_rated')",
            name="ck_learning_process_event_type",
        ),
        CheckConstraint(
            "source_type IN ('practice','operation','review','runtime','study')",
            name="ck_learning_process_event_source",
        ),
        Index("ix_learning_process_events_stu_server", "stu_id", "server_at"),
        Index("ix_learning_process_events_stu_occurred", "stu_id", "occurred_at"),
        Index(
            "ix_learning_process_events_stu_course_node",
            "stu_id", "course_id", "kg_node_uid", "occurred_at",
        ),
    )

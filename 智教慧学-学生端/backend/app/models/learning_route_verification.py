"""学生主动核验试点：路线步骤旁的「我会了，先考我」。

只保存一次可复核的短题、作答摘要和结果，不写掌握度、正式判分或任务账本。
每道题绑定学生、课程、路线版本和步骤；路线变化后旧核验只能提示刷新。
"""
from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)

from app.core.database import Base

_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class LearningRouteVerification(Base):
    __tablename__ = "learning_route_verifications"

    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    plan_id = Column(BigInteger, ForeignKey("learning_study_plans.id", ondelete="CASCADE"), nullable=False)
    plan_version = Column(Integer, nullable=False)
    step_id = Column(BigInteger, ForeignKey("learning_study_plan_steps.id", ondelete="CASCADE"), nullable=False)
    section_uid = Column(String(160), nullable=False)
    topic = Column(String(80), nullable=False)
    question_shape = Column(String(200), nullable=False)
    question = Column(JSON, nullable=False)
    status = Column(String(16), nullable=False, default="open", server_default="open")
    hinted = Column(Integer, nullable=False, default=0, server_default="0")
    answer_digest = Column(String(64), nullable=True)
    request_id = Column(String(100), nullable=False)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)
    result = Column(JSON, nullable=True)

    __table_args__ = (
        UniqueConstraint("stu_id", "request_id", name="uq_route_verification_request"),
        CheckConstraint(
            "status IN ('open','passed','failed','assisted','exited','stale')",
            name="ck_route_verification_status",
        ),
        Index("ix_route_verifications_owner", "stu_id", "course_id", "created_at"),
        Index("ix_route_verifications_plan_step", "plan_id", "step_id", "created_at"),
    )

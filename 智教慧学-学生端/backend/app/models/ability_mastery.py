"""五格能力状态表 ORM 模型（迁移 064）。

五个能力格：remember/understand/operate/transfer/explain；
四档状态：unseen/helped/just_learned/steady。
只记录可核对的维度状态与次数，不替代 student_knowledge_mastery 的 0～5 标量总账，
不另建复习/判分账本；新写入必须有 kg_node_uid，缺 UID 旧数据不回填不猜测。
"""
from sqlalchemy import (
    BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Index,
    Integer, String, UniqueConstraint, func,
)

from app.core.database import Base

_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class StudentAbilityMastery(Base):
    __tablename__ = "student_ability_mastery"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    course_id = Column(BigInteger, nullable=False)
    kg_id = Column(BigInteger, nullable=True)
    kg_node_uid = Column(String(36), nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    dimension = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False, default="unseen", server_default="unseen")
    evidence_count = Column(Integer, nullable=False, default=0, server_default="0")
    independent_count = Column(Integer, nullable=False, default=0, server_default="0")
    helped_count = Column(Integer, nullable=False, default=0, server_default="0")
    last_evidence_at = Column(DateTime, nullable=True)
    last_independent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint(
            "stu_id", "course_id", "kg_node_uid", "dimension",
            name="uq_student_ability_node_dimension",
        ),
        CheckConstraint(
            "dimension IN ('remember','understand','operate','transfer','explain')",
            name="ck_ability_dimension",
        ),
        CheckConstraint(
            "status IN ('unseen','helped','just_learned','steady')",
            name="ck_ability_status",
        ),
        Index("ix_student_ability_mastery_stu_course", "stu_id", "course_id"),
        Index("ix_student_ability_mastery_node", "stu_id", "course_id", "kg_node_uid"),
    )

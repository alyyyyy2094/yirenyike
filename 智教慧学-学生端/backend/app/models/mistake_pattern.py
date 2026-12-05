"""错题共性条目——把"总在哪类地方错"从展示层升级为落库学习状态。

与卡点同纪律：按 stu_id 行级隔离，只记本人；软证据，不进掌握度账本、不影响判分与排序。
消费口见 ai_gateway 的对话注入（与卡点同款 `_build_stuck_context` 通道）。
"""
from sqlalchemy import (
    BigInteger,
    Integer,
    Column,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.orm import synonym

from app.core.database import Base


class MistakePattern(Base):
    __tablename__ = "mistake_patterns"

    # SQLite（内存测试库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 不受影响
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="SET NULL"), nullable=True)
    kg_id = Column(BigInteger, ForeignKey("kg_graphs.id", ondelete="SET NULL"), nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    node_name = synonym("kg_node_name")
    kg_node_uid = Column(String(36), nullable=True, index=True)
    # 粒度＝知识点 × 题型：题型可空（如未挂接或跨题型共性）
    question_type = Column(String(32), nullable=True)
    description = Column(Text, nullable=False)            # 共性误区（一句话理解偏差）
    suggestion = Column(Text, nullable=False, default="", server_default="")  # 补救动作
    evidence = Column(Text, nullable=False, default="", server_default="")    # 证据摘录
    source = Column(String(16), nullable=False, default="insight", server_default="insight")
    status = Column(String(16), nullable=False, default="active", server_default="active")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    # 弱点生命周期：首次出现/最近出现；解析时间仍由 resolved_at 表示。
    first_seen = Column(DateTime(timezone=True), nullable=True)
    last_seen = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('active', 'resolved')", name="ck_mistake_pattern_status"),
        CheckConstraint("source IN ('insight', 'manual')", name="ck_mistake_pattern_source"),
        CheckConstraint("(status = 'active' AND resolved_at IS NULL) OR "
                        "(status = 'resolved' AND resolved_at IS NOT NULL)",
                        name="ck_mistake_pattern_resolved_at"),
        Index("ix_mistake_patterns_stu_status", "stu_id", "status"),
        Index("ix_mistake_patterns_node", "kg_node_name"),
    )

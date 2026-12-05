"""学生确认的卡点记录，不承担掌握度或复习记账。"""
from sqlalchemy import BigInteger, Integer, Column, String, Text, DateTime, ForeignKey, CheckConstraint, Index, func
from app.core.database import Base
from sqlalchemy.orm import synonym


class StuckPoint(Base):
    __tablename__ = "stuck_points"

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    kg_id = Column(BigInteger, ForeignKey("kg_graphs.id", ondelete="SET NULL"), nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    node_name = synonym("kg_node_name")
    kg_node_uid = Column(String(36), nullable=True, index=True)
    description = Column(Text, nullable=False)
    evidence = Column(Text, nullable=False, default="", server_default="")
    source = Column(String(16), nullable=False, default="manual", server_default="manual")
    status = Column(String(16), nullable=False, default="open", server_default="open")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("status IN ('open', 'resolved')", name="ck_stuck_status"),
        CheckConstraint("source IN ('manual', 'chat', 'feedback', 'review', 'operation')", name="ck_stuck_source"),
        CheckConstraint("(status = 'open' AND resolved_at IS NULL) OR "
                        "(status = 'resolved' AND resolved_at IS NOT NULL)", name="ck_stuck_points_resolved_at"),
        Index("ix_stuck_points_student_graph_status", "stu_id", "kg_id", "status"),
        Index("ix_stuck_points_stu", "stu_id", "status"),
        Index("ix_stuck_points_node", "kg_node_name"),
    )

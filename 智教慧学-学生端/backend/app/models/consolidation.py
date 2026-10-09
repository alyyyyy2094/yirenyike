"""P1 巩固闭环 ORM 模型 — 卡点本 / SM-2 复习队列 / 用户偏好

对应 alembic 010；数据模型来自《个性化落地方案》方向三 3.1 / 方向四 4.2。
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func, CheckConstraint, Index, true
from app.core.database import Base

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class StuckPoint(Base):
    __tablename__ = "stuck_points"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    kg_id = Column(BigInteger, nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    description = Column(Text, nullable=False)
    evidence = Column(Text, nullable=True)
    status = Column(String(16), nullable=False, default="open", server_default="open")
    source = Column(String(16), nullable=False, default="chat", server_default="chat")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("status IN ('open','resolved')", name="ck_stuck_status"),
        CheckConstraint("source IN ('chat','review')", name="ck_stuck_source"),
        Index("ix_stuck_points_stu", "stu_id", "status"),
        Index("ix_stuck_points_node", "kg_node_name"),
    )


class ReviewItem(Base):
    """SM-2 复习项：target_type=question 挂 question_id，=node 挂 kg_node_name。

    调度纯本地零 LLM：间隔阶梯 1 → 6 → ×EF（EF 下限 1.3，见 ReviewService.grade）。
    """
    __tablename__ = "review_items"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    target_type = Column(String(16), nullable=False)
    question_id = Column(BigInteger, ForeignKey("questions.question_id"), nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    ease_factor = Column(Float, nullable=False, default=2.5, server_default="2.5")
    interval_days = Column(Integer, nullable=False, default=0, server_default="0")
    reps = Column(Integer, nullable=False, default=0, server_default="0")
    due_date = Column(DateTime, nullable=False, server_default=func.now())
    last_result = Column(String(16), nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("target_type IN ('question','node')", name="ck_review_target"),
        CheckConstraint("ease_factor >= 1.3", name="ck_review_ease"),
        UniqueConstraint("stu_id", "target_type", "question_id", "kg_node_name", name="uq_review_target"),
        Index("ix_review_items_due", "stu_id", "due_date"),
    )


class UserPreference(Base):
    """偏好档位：全部可选，缺失走默认档（直答优先、解释风格中性）。"""
    __tablename__ = "user_preferences"

    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), primary_key=True)
    exam_date = Column(DateTime, nullable=True)
    goal = Column(String(255), nullable=True)
    explanation_style = Column(String(16), nullable=False, default="neutral", server_default="neutral")
    strictness = Column(String(16), nullable=False, default="direct", server_default="direct")
    personalization = Column(Boolean, nullable=False, default=True, server_default=true())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("explanation_style IN ('neutral','example','exam')", name="ck_pref_style"),
        CheckConstraint("strictness IN ('direct','socratic')", name="ck_pref_strictness"),
    )

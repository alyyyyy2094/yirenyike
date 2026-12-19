"""P1 巩固闭环 ORM 模型 — 卡点本 / SM-2 复习队列 / 用户偏好

对应 alembic 010；数据模型来自《个性化落地方案》方向三 3.1 / 方向四 4.2。
review_items 的卡片扩展（target_type='card' + card_meta）与评分流水表
review_grade_log 对应 alembic 016/017（知识点闪卡 + 学习日历周报）。
"""
from datetime import datetime, timedelta, timezone
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, func, CheckConstraint, Index, true, false, text
from sqlalchemy.dialects.postgresql import JSONB
from app.core.database import Base

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")

# JSONB 列在 SQLite 测试库回退普通 JSON（与 014 迁移的 snapshot 列同款处理）
_JSONB = JSONB().with_variant(JSON(), "sqlite")


from app.models.stuck_point import StuckPoint  # 兼容主线导入，同一个ORM映射


class ReviewItem(Base):
    """SM-2 复习项：target_type=question 挂 question_id，=node 挂 kg_node_name，
    =card 为概念闪卡（kg_node_name + card_meta 内容快照，零 LLM 生成零幻觉）。

    调度纯本地零 LLM：间隔阶梯 1 → 6 → ×EF（EF 下限 1.3，见 ReviewService.grade）。
    """
    __tablename__ = "review_items"

    # with_variant 与同文件惯例对齐（PG 不受影响），同时让 SQLite 测试库可建表
    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    target_type = Column(String(16), nullable=False)
    question_id = Column(BigInteger, ForeignKey("questions.question_id"), nullable=True)
    kg_node_name = Column(String(128), nullable=True)
    ease_factor = Column(Float, nullable=False, default=2.5, server_default="2.5")
    interval_days = Column(Integer, nullable=False, default=0, server_default="0")
    reps = Column(Integer, nullable=False, default=0, server_default="0")
    due_date = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1), server_default=func.now())
    last_result = Column(String(16), nullable=True)
    # 闪卡内容快照（生成时定格：图谱描述 / 教材章节路径 / 教材文件名）；非卡行为 NULL
    card_meta = Column(_JSONB, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("target_type IN ('question','node','card')", name="ck_review_target"),
        CheckConstraint("ease_factor >= 1.3", name="ck_review_ease"),
        UniqueConstraint("stu_id", "target_type", "question_id", "kg_node_name", name="uq_review_target"),
        Index("uq_review_card_name", "stu_id", "kg_node_name", unique=True,
              postgresql_where=text("target_type='card' AND kg_node_name IS NOT NULL"),
              sqlite_where=text("target_type='card' AND kg_node_name IS NOT NULL")),
        Index("ix_review_items_due", "stu_id", "due_date"),
    )


class ReviewGradeLog(Base):
    """SM-2 评分流水（学习周报"复习完成数"数据源）。

    评分行为本身的同事务流水，非钩子；2026-10-11 起积累，不回溯——
    此前日期的"复习完成"无流水可查，周报该维度如实按流水统计。
    不设 review_items 外键：删除复习项不影响历史完成计数（分析日志语义）。
    course_id 为迁移 056 新增：新流水从卡片快照或题目归属解析课程写库；
    旧流水推不出课程时保留 NULL，课程级长期归因不计入这部分历史。
    """
    __tablename__ = "review_grade_log"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    review_item_id = Column(BigInteger, nullable=False)
    target_type = Column(String(16), nullable=False)
    grade = Column(String(16), nullable=False)
    course_id = Column(BigInteger, nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_review_grade_log_stu_time", "stu_id", "created_at"),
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
    # 教学偏好：答案策略、例子优先、节奏；只影响教学建议，不改判分和账本。
    answer_policy = Column(String(16), nullable=False, default="full", server_default="full")
    examples_first = Column(Boolean, nullable=False, default=False, server_default=false())
    pace = Column(String(16), nullable=False, default="normal", server_default="normal")
    # 学习过程记录开关（默认开）：关闭后不落新过程事件/有效时间，原有判分账本不受影响。
    process_recording_enabled = Column(Boolean, nullable=False, default=True, server_default=true())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("explanation_style IN ('neutral','example','exam')", name="ck_pref_style"),
        CheckConstraint("strictness IN ('direct','socratic')", name="ck_pref_strictness"),
        CheckConstraint("answer_policy IN ('full','hints_only')", name="ck_pref_answer_policy"),
        CheckConstraint("pace IN ('slow','normal','fast')", name="ck_pref_pace"),
    )

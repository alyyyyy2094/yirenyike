"""课程学情导航计划 ORM 模型 — 计划只提供导航，不创建或绑定学习任务。

与旧 `learning_plans`/`plan_items` 分开：
- 旧计划项按知识点掌握度自动核销，属于历史周计划口径；
- 新计划只保存章节/小节导航步骤与生成时证据快照，进展在读取时按现有学习账本重算，
  不写任务外键、不写作答或复习账本，也不回写掌握度。
"""
from sqlalchemy import (
    BigInteger, CheckConstraint, Column, Date, DateTime, ForeignKey, Index,
    Integer, JSON, String, Text, UniqueConstraint, func, text,
)

from app.core.database import Base

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class LearningStudyPlan(Base):
    """一份可追溯的课程学情计划版本；同一学生/课程只保留一份 active。"""

    __tablename__ = "learning_study_plans"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), nullable=False)
    kg_id = Column(BigInteger, nullable=True)
    status = Column(String(16), nullable=False, default="draft", server_default="draft")
    plan_version = Column(Integer, nullable=True)
    goal_text = Column(Text, nullable=True)
    deadline = Column(Date, nullable=True)
    weekly_minutes = Column(Integer, nullable=False, default=120, server_default="120")
    summary = Column(Text, nullable=False, default="", server_default="")
    rationale = Column(Text, nullable=False, default="", server_default="")
    evidence_version = Column(String(80), nullable=False, default="", server_default="")
    evidence_captured_at = Column(DateTime, nullable=True)
    request_id = Column(String(80), nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("status IN ('draft','active','superseded','archived','ended')",
                        name="ck_study_plan_status"),
        CheckConstraint("weekly_minutes >= 20 AND weekly_minutes <= 1200",
                        name="ck_study_plan_weekly_minutes"),
        UniqueConstraint("stu_id", "course_id", "request_id",
                         name="uq_study_plan_request"),
        Index("ix_learning_study_plans_stu_course_status",
              "stu_id", "course_id", "status"),
        # 同一学生/课程最多一份 active；并发确认由数据库兜底。
        Index("uq_learning_study_plans_active", "stu_id", "course_id", unique=True,
              postgresql_where=text("status = 'active'"),
              sqlite_where=text("status = 'active'")),
    )


class LearningStudyPlanStep(Base):
    """计划步骤只保存导航坐标与生成时证据快照；当前进展读取时重算。"""

    __tablename__ = "learning_study_plan_steps"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    plan_id = Column(BigInteger, ForeignKey("learning_study_plans.id"), nullable=False)
    position = Column(Integer, nullable=False)
    chapter_uid = Column(String(160), nullable=False)
    chapter_name = Column(String(160), nullable=False)
    section_uid = Column(String(160), nullable=False)
    section_name = Column(String(160), nullable=False)
    capability_id = Column(String(120), nullable=True)
    action = Column(String(16), nullable=False, default="start", server_default="start")
    stage = Column(String(16), nullable=False, default="new", server_default="new")
    reason_code = Column(String(48), nullable=False, default="", server_default="")
    reason_text = Column(Text, nullable=False, default="", server_default="")
    estimated_minutes = Column(Integer, nullable=False, default=20, server_default="20")
    evidence_snapshot = Column(JSON, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("plan_id", "position", name="uq_study_plan_step_position"),
        CheckConstraint("action IN ('start','continue','review','verify')",
                        name="ck_study_plan_step_action"),
        CheckConstraint("stage IN ('continue','weak','new','verify')",
                        name="ck_study_plan_step_stage"),
        CheckConstraint("estimated_minutes >= 1 AND estimated_minutes <= 120",
                        name="ck_study_plan_step_minutes"),
        Index("ix_learning_study_plan_steps_plan", "plan_id", "position"),
        Index("ix_learning_study_plan_steps_section", "section_uid"),
    )

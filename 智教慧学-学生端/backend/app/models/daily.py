"""每日画像 / 每日一题 ORM 模型 — 每日触达定时任务（STATUS 已知问题 1 收口）

对应 alembic 014。快照为展示层数据：从掌握度账本/做题记录聚合而来，
不参与掌握度计算（账本口径不变）；当日行缺失时由 GET /api/daily/today
惰性兜底生成，定时任务（ai APScheduler）只是预热。
"""
from sqlalchemy import BigInteger, Column, Date, DateTime, ForeignKey, Integer, JSON, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")

# JSONB 与 JSON 的方言适配：PostgreSQL 用 JSONB，SQLite（测试）用 JSON
JSONType = JSONB().with_variant(JSON(), "sqlite")


class DailyProfile(Base):
    """每日画像快照：每学生每天一行，snapshot 为聚合结果（展示层，不回写账本）"""
    __tablename__ = "daily_profiles"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    profile_date = Column(Date, nullable=False)
    # {courses: [{course_id, course_name, mastery_avg, process, weak_top: [{node, mastery}],
    #             answered_yesterday, correct_yesterday}], generated_at}
    snapshot = Column(JSONType, nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("stu_id", "profile_date", name="uq_daily_profile_stu_date"),
    )


class DailyQuestion(Base):
    """每日一题：每学生每天一题（加权抽题选出后固定，当日重开不变）"""
    __tablename__ = "daily_questions"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    question_date = Column(Date, nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), nullable=False)
    question_id = Column(BigInteger, ForeignKey("questions.question_id"), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("stu_id", "question_date", name="uq_daily_question_stu_date"),
    )

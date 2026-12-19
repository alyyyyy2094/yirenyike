"""学习时长流水 ORM 模型 — time-on-task（alembic 018）

口径（docs/plans/一人一课-学习时长埋点-time-on-task.md 拍板）：
- "学习时长" = 页面可见时长近似（visibilitychange 时钟），非键鼠级监控；
- 三闸防虚增：客户端单段 ≤30min 封顶 / 服务端 clamp ≤3600s / 批量上限；
- 上报失败安静丢弃（非关键路径），数据为下界非精确值；
- 时钟 UTC（与全库 DateTime 列同纪律）。
"""
from sqlalchemy import JSON, BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, false, func
from sqlalchemy.dialects.postgresql import JSONB

from app.core.database import Base

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")

# JSONB 列在 SQLite 测试库回退普通 JSON（与 consolidation 模型同款处理）
_JSONB = JSONB().with_variant(JSON(), "sqlite")

SCENE_PRACTICE = "practice"
SCENE_REVIEW = "review"
SCENE_KNOWLEDGE = "knowledge"
SCENES = (SCENE_PRACTICE, SCENE_REVIEW, SCENE_KNOWLEDGE)


class StudyTimeLog(Base):
    __tablename__ = "study_time_log"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    scene = Column(String(16), nullable=False)
    duration_seconds = Column(Integer, nullable=False)
    question_id = Column(BigInteger, nullable=True)
    effective_seconds = Column(Integer, nullable=True)
    effective_capped = Column(Boolean, nullable=False, default=False, server_default=false())
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime, nullable=False)
    meta = Column(_JSONB, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("duration_seconds >= 0", name="ck_study_time_nonneg"),
        Index("ix_study_time_stu_time", "stu_id", "started_at"),
    )

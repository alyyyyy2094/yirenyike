"""学习计划 ORM 模型 — 结构化计划项挂图谱坐标 + 做题自动核销

对应 alembic 013；数据模型来自《个性化落地方案》方向五。
计划项的 kg_node_name 来自掌握度账本/图谱接口出口的名字（红线 6：
不引入第二套归一化，通道内不改动名字字符串）。
"""
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, JSON, CheckConstraint, Index, func

from app.core.database import Base

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class LearningPlan(Base):
    """一期学习计划（每学科一份；新生成使旧 active 计划转为 superseded，可追溯不删除）"""
    __tablename__ = "learning_plans"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), nullable=False)
    kg_id = Column(BigInteger, nullable=True)  # 生成时课程绑定的基准图（图谱坐标的图身份）
    week_label = Column(String(16), nullable=False)  # 生成周期标签，如 2026-W41
    overall_goal = Column(Text, nullable=True)  # 本学科总体目标（LLM 生成）
    plan_detail = Column(JSON, nullable=True)  # 讲义文字部分（weekly_plan/weak_points 等），展示用
    status = Column(String(16), nullable=False, default="active", server_default="active")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("status IN ('active','superseded')", name="ck_plan_status"),
        Index("ix_learning_plans_stu", "stu_id", "status"),
        Index("ix_learning_plans_course", "stu_id", "course_id", "status"),
    )


class PlanItem(Base):
    """计划项：挂知识点坐标，掌握度跨过 target 即由做题钩子自动核销（方向五）"""
    __tablename__ = "plan_items"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    plan_id = Column(BigInteger, ForeignKey("learning_plans.id"), nullable=False)
    kg_node_name = Column(String(128), nullable=False)
    current_mastery = Column(Float, nullable=False, default=0.0, server_default="0")  # 生成时快照 0~1
    target_mastery = Column(Float, nullable=False, default=0.7, server_default="0.7")  # 0~1
    actions = Column(JSON, nullable=True)  # [{type, note}] 建议动作（展示层文本）
    status = Column(String(16), nullable=False, default="pending", server_default="pending")
    done_at = Column(DateTime, nullable=True)
    done_reason = Column(String(16), nullable=True)  # mastery_reached=做题核销 / manual=人工标记
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("status IN ('pending','done')", name="ck_plan_item_status"),
        CheckConstraint("target_mastery >= 0 AND target_mastery <= 1", name="ck_plan_item_target"),
        CheckConstraint("current_mastery >= 0 AND current_mastery <= 1", name="ck_plan_item_current"),
        Index("ix_plan_items_plan", "plan_id", "status"),
        Index("ix_plan_items_node", "kg_node_name"),
    )

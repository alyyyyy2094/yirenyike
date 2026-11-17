"""结构操作交互题 ORM 模型 — 过程性知识载体（M1 栈/队列）

对应 alembic 019；设计见 docs/plans/一人一课-结构操作交互题-过程性知识载体.md。
独立小表：不并入五题型判分口径与 questions 表（题型码白名单不受影响）。
题目 = 结构类型 + 初始结构（序列槽位模型）+ 期望操作序列，
判分是纯规则状态机（operation_service），零 LLM。
"""
from sqlalchemy import (BigInteger, Boolean, Column, DateTime, ForeignKey, Integer,
                        JSON, SmallInteger, String, Text, CheckConstraint, Index, func)
from sqlalchemy.dialects.postgresql import JSONB
from app.core.database import Base
from app.core.ownership import OwnedResource

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；与 consolidation 模型同款处理
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")

# JSONB 列在 SQLite 测试库回退普通 JSON
_JSONB = JSONB().with_variant(JSON(), "sqlite")


class OperationQuestion(OwnedResource, Base):
    """平台级操作题（不挂 stu_id，同 questions 惯例）。

    course_id 可空：NULL = 通用结构操作题（不限课程）——迁移内置种子题
    不依赖具体课程存在。structure_type 白名单四类，M1 只启用 stack/queue，
    linked_list/tree_traversal 为 M2/M3 预留（状态机未实现前校验器会拒绝）。
    values_pool 可空：缺省时由 expected_ops 里的入操作值推导（无干扰项）。
    """
    __tablename__ = "operation_questions"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), nullable=True)
    structure_type = Column(String(16), nullable=False)
    title = Column(String(255), nullable=False)
    # 题面陈述（021）：明示完整操作序列/目标——模拟执行型题面消除"下一步靠猜"歧义
    description = Column(Text, nullable=True)
    initial_state = Column(_JSONB, nullable=False)
    expected_ops = Column(_JSONB, nullable=False)
    values_pool = Column(_JSONB, nullable=True)
    hint = Column(Text, nullable=True)
    difficulty = Column(SmallInteger, nullable=False, default=1, server_default="1")
    # M3 掌握度入账 / 卡点挂接用（红线 6：届时 normalize_name 挂基准图）
    kg_node_name = Column(String(128), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint(
            "structure_type IN ('stack','queue','linked_list','tree_traversal')",
            name="ck_operation_structure",
        ),
        Index("ix_operation_questions_enabled", "enabled"),
    )


class OperationRecord(Base):
    """操作题作答流水。

    action_log 是学生全量点击序列（含错步重试，按点击时序）；
    step_results 是服务端对全序列复算的逐步判定（不信前端标注）。
    同题可重做，三态统计取每题最新一条（与练习题卡同口径）。
    """
    __tablename__ = "operation_records"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False)
    question_id = Column(BigInteger, ForeignKey("operation_questions.id"), nullable=False)
    action_log = Column(_JSONB, nullable=False)
    step_results = Column(_JSONB, nullable=False)
    is_correct = Column(Boolean, nullable=False, default=False, server_default="false")
    # 首个出错步骤（0 基）；一次通过为 NULL（perfect = is_correct 且本列为空，不另设列）
    first_wrong_idx = Column(SmallInteger, nullable=True)
    # 判分时的图、知识点和题目版本；历史记录保持未知。
    learning_source = Column(JSON, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("ix_operation_records_stu_q", "stu_id", "question_id", "created_at"),
    )

"""教学运行时 P3 持久实体：回合、执行尝试与事件 outbox。

执行状态与正式学习账本分开：`learning_turns` / `learning_executions` 只保存
可查询、可恢复的运行时事实，不保存掌握度、答案或第二份业务回执。
"""
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)

from app.core.database import Base


class LearningConversation(Base):
    """本人课程下的独立教学会话，存放运行时状态和事件游标。"""

    __tablename__ = "learning_conversations"

    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    title = Column(String(120), nullable=False)
    archived_at = Column(DateTime, nullable=True)
    teaching_state = Column(JSON, nullable=True)
    teaching_version = Column(Integer, nullable=False, default=0, server_default="0")
    teaching_schema_version = Column(String(80), nullable=True)
    revision = Column(Integer, nullable=False, default=0, server_default="0")
    last_event_seq = Column(Integer, nullable=False, default=0, server_default="0")
    event_floor = Column(Integer, nullable=False, default=0, server_default="0")
    lease_owner = Column(String(80), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_learning_conversations_owner", "stu_id", "course_id", "updated_at"),
    )


class LearningTurn(Base):
    __tablename__ = "learning_turns"

    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    conversation_id = Column(String(64), nullable=False)
    request_id = Column(String(100), nullable=False)
    execution_site = Column(String(16), nullable=True)
    payload_hash = Column(String(64), nullable=False)
    kind = Column(String(24), nullable=False, default="message")
    status = Column(String(16), nullable=False, default="accepted")
    revision = Column(Integer, nullable=False, default=0)
    generation = Column(Integer, nullable=False, default=0)
    run_id = Column(String(64), nullable=True)
    goal_session_id = Column(String(64), nullable=True)
    attempt_id = Column(String(64), nullable=True)
    execution_id = Column(String(64), nullable=True)
    source_kind = Column(String(24), nullable=True)
    source_id = Column(String(64), nullable=True)
    input = Column(JSON, nullable=False, default=dict)
    result = Column(JSON, nullable=True)
    wait_id = Column(String(64), nullable=True)
    wait_kind = Column(String(16), nullable=True)
    wait_payload = Column(JSON, nullable=True)
    wait_status = Column(String(16), nullable=True)
    wait_expires_at = Column(DateTime, nullable=True)
    consumed_by_turn = Column(String(64), nullable=True)
    cancel_requested = Column(Boolean, nullable=False, default=False)
    lease_owner = Column(String(80), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    last_event_seq = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    started_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    finished_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("stu_id", "conversation_id", "request_id", name="uq_learning_turn_request"),
        CheckConstraint(
            "status IN ('accepted','running','waiting','finished','failed','cancelled')",
            name="ck_learning_turn_status",
        ),
        Index("ix_learning_turns_conversation_created", "conversation_id", "created_at"),
        Index("ix_learning_turns_stu_status", "stu_id", "status"),
        Index("ix_learning_turns_status_lease", "status", "lease_expires_at"),
        Index("ix_learning_turns_execution", "execution_id"),
        Index(
            "ux_learning_turns_wait",
            "wait_id",
            unique=True,
            postgresql_where=text("wait_id IS NOT NULL"),
            sqlite_where=text("wait_id IS NOT NULL"),
        ),
    )


class LearningExecution(Base):
    __tablename__ = "learning_executions"

    id = Column(String(64), primary_key=True)
    turn_id = Column(
        String(64), ForeignKey("learning_turns.id", ondelete="CASCADE"), nullable=False
    )
    attempt_no = Column(Integer, nullable=False, default=1)
    status = Column(String(16), nullable=False, default="running")
    generation = Column(Integer, nullable=False, default=0)
    snapshot = Column(JSON, nullable=True)
    schema_version = Column(String(80), nullable=True)
    checkpoint_ref = Column(String(160), nullable=True)
    lease_owner = Column(String(80), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)
    error_code = Column(String(80), nullable=True)
    error_message = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("turn_id", "attempt_no", name="uq_learning_execution_attempt"),
        CheckConstraint(
            "status IN ('running','suspended','completed','failed','cancelled')",
            name="ck_learning_execution_status",
        ),
        Index("ix_learning_executions_turn", "turn_id", "started_at"),
        Index("ix_learning_executions_status_lease", "status", "lease_expires_at"),
    )


class LearningEvent(Base):
    __tablename__ = "learning_events"

    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    conversation_id = Column(String(64), nullable=False)
    turn_id = Column(
        String(64), ForeignKey("learning_turns.id", ondelete="CASCADE"), nullable=True
    )
    execution_id = Column(String(64), nullable=True)
    seq = Column(Integer, nullable=False)
    type = Column(String(40), nullable=False)
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    published_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("conversation_id", "seq", name="uq_learning_event_seq"),
        Index("ix_learning_events_turn_seq", "turn_id", "seq"),
        Index("ix_learning_events_conversation_created", "conversation_id", "created_at"),
        Index(
            "ix_learning_events_unpublished",
            "published_at",
            postgresql_where=text("published_at IS NULL"),
            sqlite_where=text("published_at IS NULL"),
        ),
    )


class LearningTurnEffect(Base):
    """P5 正式命令效果账本：先预留，再调用原业务命令，最后落公开结果。

    `id` 同时作为原命令的 `request_id`，用于跨重启幂等。账本只保存状态和
    安全摘要，不保存题面、选项、答案或解析。
    """

    __tablename__ = "learning_turn_effects"

    id = Column(String(100), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    turn_id = Column(String(64), ForeignKey("learning_turns.id", ondelete="CASCADE"), nullable=False)
    execution_id = Column(String(64), nullable=True)
    action = Column(String(32), nullable=False)
    target_ref = Column(String(120), nullable=False, default="")
    request_hash = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="reserved")
    result = Column(JSON, nullable=True)
    error_code = Column(String(80), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("stu_id", "id", name="uq_learning_turn_effect_student"),
        CheckConstraint(
            "status IN ('reserved','applied','failed','unknown')",
            name="ck_learning_turn_effect_status",
        ),
        Index("ix_learning_turn_effects_turn", "turn_id", "created_at"),
        Index("ix_learning_turn_effects_student", "stu_id", "created_at"),
        Index("ix_learning_turn_effects_status", "status"),
    )


class LearningExpertCall(Base):
    """P4 专家调用审计：先预留、再执行、最后落结果；未知结果不补造。"""

    __tablename__ = "learning_expert_calls"

    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    conversation_id = Column(String(64), nullable=False)
    turn_id = Column(String(64), ForeignKey("learning_turns.id", ondelete="CASCADE"), nullable=False)
    execution_id = Column(String(64), nullable=True)
    step_no = Column(Integer, nullable=False, default=0)
    role = Column(String(24), nullable=False)
    purpose = Column(String(80), nullable=False)
    request_hash = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False, default="reserved")
    input_digest = Column(JSON, nullable=True)
    output = Column(JSON, nullable=True)
    usage = Column(JSON, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("turn_id", "step_no", "role", name="uq_learning_expert_call_step"),
        CheckConstraint(
            "status IN ('reserved','running','completed','failed','unknown')",
            name="ck_learning_expert_call_status",
        ),
        Index("ix_learning_expert_calls_stu_conversation", "stu_id", "conversation_id", "created_at"),
        Index("ix_learning_expert_calls_status", "status"),
    )

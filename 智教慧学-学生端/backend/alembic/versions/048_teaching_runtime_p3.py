"""教学运行时 P3：持久回合、执行尝试、事件 outbox 与课程会话租约。"""
from alembic import op
import sqlalchemy as sa

revision = "048"
down_revision = "047"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "learning_workspace_contexts",
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learning_workspace_contexts",
        sa.Column("last_event_seq", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learning_workspace_contexts",
        sa.Column("event_floor", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("learning_workspace_contexts", sa.Column("lease_owner", sa.String(80), nullable=True))
    op.add_column("learning_workspace_contexts", sa.Column("lease_expires_at", sa.DateTime(), nullable=True))
    op.add_column(
        "learning_workspace_contexts",
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "learning_turns",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generation", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("run_id", sa.String(64), nullable=True),
        sa.Column("goal_session_id", sa.String(64), nullable=True),
        sa.Column("attempt_id", sa.String(64), nullable=True),
        sa.Column("execution_id", sa.String(64), nullable=True),
        sa.Column("source_kind", sa.String(24), nullable=True),
        sa.Column("source_id", sa.String(64), nullable=True),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("wait_id", sa.String(64), nullable=True),
        sa.Column("wait_kind", sa.String(16), nullable=True),
        sa.Column("wait_payload", sa.JSON(), nullable=True),
        sa.Column("wait_status", sa.String(16), nullable=True),
        sa.Column("wait_expires_at", sa.DateTime(), nullable=True),
        sa.Column("consumed_by_turn", sa.String(64), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("lease_owner", sa.String(80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("last_event_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("stu_id", "conversation_id", "request_id", name="uq_learning_turn_request"),
        sa.CheckConstraint(
            "status IN ('accepted','running','waiting','finished','failed','cancelled')",
            name="ck_learning_turn_status",
        ),
    )
    op.create_index("ix_learning_turns_conversation_created", "learning_turns", ["conversation_id", "created_at"])
    op.create_index("ix_learning_turns_stu_status", "learning_turns", ["stu_id", "status"])
    op.create_index("ix_learning_turns_status_lease", "learning_turns", ["status", "lease_expires_at"])
    op.create_index("ix_learning_turns_execution", "learning_turns", ["execution_id"])
    op.create_index(
        "ux_learning_turns_wait",
        "learning_turns",
        ["wait_id"],
        unique=True,
        postgresql_where=sa.text("wait_id IS NOT NULL"),
        sqlite_where=sa.text("wait_id IS NOT NULL"),
    )

    op.create_table(
        "learning_executions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "turn_id",
            sa.String(64),
            sa.ForeignKey("learning_turns.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attempt_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("snapshot", sa.JSON(), nullable=True),
        sa.Column("schema_version", sa.String(80), nullable=True),
        sa.Column("checkpoint_ref", sa.String(160), nullable=True),
        sa.Column("lease_owner", sa.String(80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.UniqueConstraint("turn_id", "attempt_no", name="uq_learning_execution_attempt"),
        sa.CheckConstraint(
            "status IN ('running','suspended','completed','failed','cancelled')",
            name="ck_learning_execution_status",
        ),
    )
    op.create_index("ix_learning_executions_turn", "learning_executions", ["turn_id", "started_at"])
    op.create_index("ix_learning_executions_status_lease", "learning_executions", ["status", "lease_expires_at"])

    op.create_table(
        "learning_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(64), nullable=False),
        sa.Column(
            "turn_id",
            sa.String(64),
            sa.ForeignKey("learning_turns.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("execution_id", sa.String(64), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(40), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_learning_event_seq"),
    )
    op.create_index("ix_learning_events_turn_seq", "learning_events", ["turn_id", "seq"])
    op.create_index("ix_learning_events_conversation_created", "learning_events", ["conversation_id", "created_at"])
    op.create_index(
        "ix_learning_events_unpublished",
        "learning_events",
        ["published_at"],
        postgresql_where=sa.text("published_at IS NULL"),
        sqlite_where=sa.text("published_at IS NULL"),
    )


def downgrade():
    op.drop_index("ix_learning_events_unpublished", table_name="learning_events")
    op.drop_index("ix_learning_events_conversation_created", table_name="learning_events")
    op.drop_index("ix_learning_events_turn_seq", table_name="learning_events")
    op.drop_table("learning_events")

    op.drop_index("ix_learning_executions_status_lease", table_name="learning_executions")
    op.drop_index("ix_learning_executions_turn", table_name="learning_executions")
    op.drop_table("learning_executions")

    op.drop_index("ux_learning_turns_wait", table_name="learning_turns")
    op.drop_index("ix_learning_turns_execution", table_name="learning_turns")
    op.drop_index("ix_learning_turns_status_lease", table_name="learning_turns")
    op.drop_index("ix_learning_turns_stu_status", table_name="learning_turns")
    op.drop_index("ix_learning_turns_conversation_created", table_name="learning_turns")
    op.drop_table("learning_turns")

    op.drop_column("learning_workspace_contexts", "updated_at")
    op.drop_column("learning_workspace_contexts", "lease_expires_at")
    op.drop_column("learning_workspace_contexts", "lease_owner")
    op.drop_column("learning_workspace_contexts", "event_floor")
    op.drop_column("learning_workspace_contexts", "last_event_seq")
    op.drop_column("learning_workspace_contexts", "revision")

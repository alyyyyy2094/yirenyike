"""教学运行时 P4：跨回合教学状态与专家调用审计。

只增列/增表：教学状态挂在本人课程会话上下文，专家调用独立审计；
不改变 P3 回合/执行/事件表，降级可完整移除本迁移新增内容。
"""
from alembic import op
import sqlalchemy as sa

revision = "049"
down_revision = "048"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("learning_workspace_contexts", sa.Column("teaching_state", sa.JSON(), nullable=True))
    op.add_column(
        "learning_workspace_contexts",
        sa.Column("teaching_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "learning_workspace_contexts",
        sa.Column("teaching_schema_version", sa.String(80), nullable=True),
    )

    op.create_table(
        "learning_expert_calls",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(64), nullable=False),
        sa.Column("turn_id", sa.String(64), sa.ForeignKey("learning_turns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("execution_id", sa.String(64), nullable=True),
        sa.Column("step_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("purpose", sa.String(80), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="reserved"),
        sa.Column("input_digest", sa.JSON(), nullable=True),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("usage", sa.JSON(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('reserved','running','completed','failed','unknown')",
            name="ck_learning_expert_call_status",
        ),
        sa.UniqueConstraint("turn_id", "step_no", "role", name="uq_learning_expert_call_step"),
    )
    op.create_index(
        "ix_learning_expert_calls_stu_conversation",
        "learning_expert_calls",
        ["stu_id", "conversation_id", "created_at"],
    )
    op.create_index("ix_learning_expert_calls_status", "learning_expert_calls", ["status"])


def downgrade():
    op.drop_index("ix_learning_expert_calls_status", table_name="learning_expert_calls")
    op.drop_index("ix_learning_expert_calls_stu_conversation", table_name="learning_expert_calls")
    op.drop_table("learning_expert_calls")
    op.drop_column("learning_workspace_contexts", "teaching_schema_version")
    op.drop_column("learning_workspace_contexts", "teaching_version")
    op.drop_column("learning_workspace_contexts", "teaching_state")

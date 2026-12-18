"""学习过程事件与有效时间配置同步（迁移 063）。"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = "063"
down_revision = "062"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_process_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), nullable=True),
        sa.Column("kg_id", sa.BigInteger(), nullable=True),
        sa.Column("kg_node_uid", sa.String(36), nullable=True),
        sa.Column("kg_node_name", sa.String(128), nullable=True),
        sa.Column("source_type", sa.String(24), nullable=False),
        sa.Column("source_id", sa.String(64), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("client_event_id", sa.String(64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("server_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("payload", JSONB().with_variant(sa.JSON(), "sqlite"), nullable=True),
        sa.UniqueConstraint("stu_id", "client_event_id", name="uq_learning_process_event_client"),
        sa.CheckConstraint(
            "event_type IN ('question_opened','answer_changed','hint_viewed',"
            "'explanation_viewed','self_assessment','ability_check',"
            "'misconception_feedback','review_recalled','review_rated')",
            name="ck_learning_process_event_type",
        ),
        sa.CheckConstraint(
            "source_type IN ('practice','operation','review','runtime','study')",
            name="ck_learning_process_event_source",
        ),
    )
    op.create_index("ix_learning_process_events_stu_server", "learning_process_events", ["stu_id", "server_at"])
    op.create_index("ix_learning_process_events_stu_occurred", "learning_process_events", ["stu_id", "occurred_at"])
    op.create_index(
        "ix_learning_process_events_stu_course_node",
        "learning_process_events",
        ["stu_id", "course_id", "kg_node_uid", "occurred_at"],
    )
    op.add_column("study_time_log", sa.Column("question_id", sa.BigInteger(), nullable=True))
    op.add_column("study_time_log", sa.Column("effective_seconds", sa.Integer(), nullable=True))
    op.add_column(
        "study_time_log",
        sa.Column("effective_capped", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "user_preferences",
        sa.Column("process_recording_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )


def downgrade():
    op.drop_column("user_preferences", "process_recording_enabled")
    op.drop_column("study_time_log", "effective_capped")
    op.drop_column("study_time_log", "effective_seconds")
    op.drop_column("study_time_log", "question_id")
    op.drop_index("ix_learning_process_events_stu_course_node", table_name="learning_process_events")
    op.drop_index("ix_learning_process_events_stu_occurred", table_name="learning_process_events")
    op.drop_index("ix_learning_process_events_stu_server", table_name="learning_process_events")
    op.drop_table("learning_process_events")

"""教学运行时独立会话，保留原课程会话与历史回合。"""

from alembic import op
import sqlalchemy as sa

revision = "052"
down_revision = "051"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_conversations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("teaching_state", sa.JSON(), nullable=True),
        sa.Column("teaching_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("teaching_schema_version", sa.String(80), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_event_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("event_floor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_owner", sa.String(80), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_learning_conversations_owner", "learning_conversations", ["stu_id", "course_id", "updated_at"],
    )


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM learning_conversations LIMIT 1")).first():
        raise RuntimeError("独立会话表已有记录，请使用应用兼容回退并先保留数据")
    op.drop_index("ix_learning_conversations_owner", table_name="learning_conversations")
    op.drop_table("learning_conversations")

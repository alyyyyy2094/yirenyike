"""保存本人课程的开放讲解与变式自测。"""
from alembic import op
import sqlalchemy as sa

revision = "046"
down_revision = "045"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_discussion_turns",
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_learning_discussion_history", "learning_discussion_turns", ["stu_id", "course_id", "created_at"])


def downgrade():
    op.drop_table("learning_discussion_turns")

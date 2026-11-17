"""关联课程讨论、本人任务及回执，保存可续接的工具结果。"""
from alembic import op
import sqlalchemy as sa

revision = "047"
down_revision = "046"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_workspace_contexts",
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("goal_session_id", sa.String(64), sa.ForeignKey("learning_goal_sessions.id", ondelete="SET NULL")),
        sa.Column("run_id", sa.String(64), sa.ForeignKey("learning_runs.id", ondelete="SET NULL")),
        sa.Column("attempt_id", sa.String(64), sa.ForeignKey("learning_attempts.id", ondelete="SET NULL")),
        sa.Column("artifacts", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("learning_workspace_contexts")

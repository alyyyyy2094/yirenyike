"""SRL 交互式反思记录：任务前/中/后文本与确定性反馈。"""

from alembic import op
import sqlalchemy as sa

revision = "055"
down_revision = "054"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_reflections",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(64), nullable=True),
        sa.Column("section_uid", sa.String(160), nullable=True),
        sa.Column("phase", sa.String(16), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False, server_default=""),
        sa.Column("response", sa.Text(), nullable=False),
        sa.Column("feedback", sa.JSON(), nullable=False),
        sa.Column("self_rating", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("phase IN ('before','during','after')", name="ck_reflection_phase"),
        sa.CheckConstraint("self_rating IS NULL OR (self_rating >= 1 AND self_rating <= 5)",
                           name="ck_reflection_self_rating"),
    )
    op.create_index("ix_learning_reflections_owner", "learning_reflections",
                    ["stu_id", "course_id", "created_at"])
    op.create_index("ix_learning_reflections_run", "learning_reflections",
                    ["stu_id", "run_id", "created_at"])


def downgrade():
    op.drop_index("ix_learning_reflections_run", table_name="learning_reflections")
    op.drop_index("ix_learning_reflections_owner", table_name="learning_reflections")
    op.drop_table("learning_reflections")

"""每日画像 / 每日一题表 — 每日触达定时任务（STATUS 已知问题 1 收口）

前置：013。downgrade 按定义回滚。
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "daily_profiles",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("profile_date", sa.Date(), nullable=False),
        sa.Column("snapshot", JSONB().with_variant(sa.JSON(), "sqlite"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("stu_id", "profile_date", name="uq_daily_profile_stu_date"),
    )

    op.create_table(
        "daily_questions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("question_date", sa.Date(), nullable=False),
        sa.Column("course_id", sa.BigInteger(), sa.ForeignKey("courses.course_id"), nullable=False),
        sa.Column("question_id", sa.BigInteger(), sa.ForeignKey("questions.question_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("stu_id", "question_date", name="uq_daily_question_stu_date"),
    )


def downgrade() -> None:
    op.drop_table("daily_questions")
    op.drop_table("daily_profiles")

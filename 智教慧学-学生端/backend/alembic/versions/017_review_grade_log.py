"""SM-2 评分流水表 review_grade_log — 学习周报"复习完成数"数据源

前置：016。学习日历与周报（docs/plans/一人一课-学习日历与周报-纵向触达.md）：
评分行为在 ReviewService.grade 同事务写流水（非事后钩子）；2026-10-11 起积累
不回溯，此前日期的复习完成数如实为 0。不设 review_items 外键——删除复习项
不影响历史完成计数（分析日志语义）。
"""
from alembic import op
import sqlalchemy as sa

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_grade_log",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("review_item_id", sa.BigInteger(), nullable=False),
        sa.Column("target_type", sa.String(16), nullable=False),
        sa.Column("grade", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_review_grade_log_stu_time", "review_grade_log", ["stu_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_review_grade_log_stu_time", table_name="review_grade_log")
    op.drop_table("review_grade_log")

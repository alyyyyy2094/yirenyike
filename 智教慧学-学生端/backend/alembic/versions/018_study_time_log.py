"""学习时长流水表 study_time_log — time-on-task 埋点

前置：017。docs/plans/一人一课-学习时长埋点-time-on-task.md：
口径为"页面可见时长"近似（visibilitychange 时钟）；客户端单段 ≤30min 封顶、
服务端 clamp ≤3600s 双闸防虚增；上报失败安静丢弃，数据为下界非精确值。
自上线起积累，不回溯。
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_time_log",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False),
        sa.Column("scene", sa.String(16), nullable=False),  # practice/review/knowledge
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=False),
        sa.Column("meta", JSONB().with_variant(sa.JSON(), "sqlite"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("duration_seconds >= 0", name="ck_study_time_nonneg"),
    )
    op.create_index("ix_study_time_stu_time", "study_time_log", ["stu_id", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_study_time_stu_time", table_name="study_time_log")
    op.drop_table("study_time_log")

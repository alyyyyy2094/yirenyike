"""视频笔记表 — 视频导入（B 站链接 → 学习笔记，一期不做转写兜底）

前置：014。downgrade 按定义回滚。
"""
from alembic import op
import sqlalchemy as sa

revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "video_notes",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("stu_id", sa.BigInteger(), sa.ForeignKey("students.stu_id"), nullable=False, index=True),
        sa.Column("task_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),  # pending/processing/completed/failed
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("bvid", sa.String(32), nullable=True),
        sa.Column("p", sa.Integer(), nullable=True, server_default="1"),
        sa.Column("title", sa.String(512), nullable=True),
        sa.Column("uploader", sa.String(255), nullable=True),
        sa.Column("duration", sa.Integer(), nullable=True),
        sa.Column("url", sa.String(512), nullable=True),
        sa.Column("subtitle_track", sa.String(128), nullable=True),
        sa.Column("llm_calls", sa.Integer(), nullable=True),
        sa.Column("markdown", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("task_id", name="uq_video_notes_task_id"),
    )


def downgrade() -> None:
    op.drop_table("video_notes")

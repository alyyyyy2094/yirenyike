"""exam_papers 加 paper_text — 试卷纳入资料域（deep 指定试卷作答）

背景：试卷解析产出的 markdown 全文原先只在任务现场，确认落定后无处可取。
存列后 confirm 时可切片进检索域（source_type='exam'，默认教材检索排除、
仅 deep 指定该卷时检索），试卷由此成为 deep"资料范围"可选资料。

Revision ID: 009
Revises: 008
Create Date: 2026-10-08
"""
import sqlalchemy as sa
from alembic import op

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exam_papers", sa.Column("paper_text", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("exam_papers", "paper_text")

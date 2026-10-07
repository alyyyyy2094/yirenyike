"""questions 加 source_paper_id — 期末急救 M3（卷题入库可练）

背景：M3 把已确认试卷的题目入库题库参与练习判分（客观题自动判、简答复用
qa_score）。source_paper_id 记录题目来源试卷（exam_papers.id），NULL 表示
常规题库题；同卷重复入库按它幂等跳过。删试卷不级联删已入库题——
题目入库后即成题库资产，做题记录不受试卷生命周期影响。

Revision ID: 008
Revises: 007
Create Date: 2026-10-07
"""
import sqlalchemy as sa
from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column("source_paper_id", sa.BigInteger(), nullable=True),
    )
    op.create_index("ix_questions_source_paper_id", "questions", ["source_paper_id"])


def downgrade() -> None:
    op.drop_index("ix_questions_source_paper_id", table_name="questions")
    op.drop_column("questions", "source_paper_id")

"""创建试卷域两张表 — 期末急救 M1/M2（试卷解析与复习路径）

背景：期末急救以"刷往年卷"为入口（以练代学）。上传试卷 → LLM 结构化拆题
→ 按 kg_node_name 挂接基准图知识点（带置信度，低置信度人工确认）→ 单卷/多卷
统计 → ROI 复习路径。试卷不建图、不写 AGE：exam_questions 是考核证据，
挂接方式与 questions 表同规格（名字弱挂接 + uid 双写锚点）。

状态机：pending → processing → pending_confirm（拆完待确认）→ completed / failed。

Revision ID: 007
Revises: 006
Create Date: 2026-10-07
"""
import sqlalchemy as sa
from alembic import op

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_papers",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("original_filename", sa.String(length=256), nullable=False),
        sa.Column("file_path", sa.String(length=512), nullable=False),
        sa.Column("kg_graph_id", sa.BigInteger(), nullable=False, index=True),
        sa.Column("status", sa.String(length=20), server_default="pending"),
        sa.Column("error", sa.String(length=512), nullable=True),
        sa.Column("question_count", sa.Integer(), server_default="0"),
        sa.Column("total_score", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_table(
        "exam_questions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("paper_id", sa.BigInteger(), nullable=False, index=True),
        sa.Column("question_no", sa.String(length=32), nullable=False),
        sa.Column("question_type", sa.String(length=20), server_default="unknown"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("options", sa.Text(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("kg_node_name", sa.String(length=128), nullable=True),
        sa.Column("kg_node_uid", sa.String(length=36), nullable=True),
        sa.Column("match_type", sa.String(length=20), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("exam_questions")
    op.drop_table("exam_papers")

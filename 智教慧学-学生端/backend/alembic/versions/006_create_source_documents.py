"""创建 source_documents 表 — 合并资料的原文存档（查看原版 / deep 指定问答的地基）

背景：追加合并链路是"拆散吸收"——笔记抽取成节点/切片后，作为"一份资料"
的身份消失，前端无法查看原版，问答也无法圈定某一篇。本表给合并过的笔记
一个稳定身份（kg_graph_id + filename 唯一），filename 与
document_chunks.metadata->>'source' 对齐，作为检索过滤键。

存量已合并笔记无原文可补，列表自然不展示（诚实边界，不做切片重组假原文）。

Revision ID: 006
Revises: 005
Create Date: 2026-10-07
"""
import sqlalchemy as sa
from alembic import op

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_documents",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("kg_graph_id", sa.BigInteger(), nullable=False, index=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.UniqueConstraint("kg_graph_id", "filename", name="uq_source_doc_graph_filename"),
    )


def downgrade() -> None:
    op.drop_table("source_documents")

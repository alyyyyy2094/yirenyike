"""add kg_node_uid columns for stable node identity

为 questions 与 student_knowledge_mastery 增加稳定节点 UID 列（可空，双写过渡）。
UID 由 AI 引擎在节点首次入图时生成（uuid4），存于 AGE 节点 n.uid 属性；
名字挂接（kg_node_name）仍为现行主键链路，uid 用于将来基准图重建/别名迁移时锚定身份。

Revision ID: 004
Revises: e009f41224c9
Create Date: 2026-10-05
"""
from alembic import op
import sqlalchemy as sa

revision = "004"
down_revision = "e009f41224c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column("kg_node_uid", sa.String(length=36), nullable=True),
    )
    op.create_index("ix_questions_kg_node_uid", "questions", ["kg_node_uid"])
    op.add_column(
        "student_knowledge_mastery",
        sa.Column("kg_node_uid", sa.String(length=36), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("student_knowledge_mastery", "kg_node_uid")
    op.drop_index("ix_questions_kg_node_uid", table_name="questions")
    op.drop_column("questions", "kg_node_uid")

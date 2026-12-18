"""个人资料概念挂接标准知识点确认表。"""
import sqlalchemy as sa
from alembic import op

revision = "062"
down_revision = "061"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "personal_kg_attachments",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("owner_id", sa.BigInteger(), nullable=True),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("course_id", sa.BigInteger(), nullable=False),
        sa.Column("base_graph_id", sa.BigInteger(), nullable=False),
        sa.Column("base_node_uid", sa.String(36), nullable=True),
        sa.Column("base_node_name", sa.String(255), nullable=False),
        sa.Column("material_graph_id", sa.BigInteger(), nullable=False),
        sa.Column("source_document_id", sa.BigInteger(), nullable=True),
        sa.Column("chunk_id", sa.String(64), nullable=True),
        sa.Column("entity_text", sa.String(255), nullable=False),
        sa.Column("quote", sa.Text(), nullable=True),
        sa.Column("match_type", sa.String(32), nullable=False, server_default="exact_name"),
        sa.Column("match_score", sa.Float(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="suggested"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('suggested','confirmed','rejected','stale')",
            name="ck_personal_attachment_status",
        ),
        sa.CheckConstraint(
            "match_type IN ('uid','exact_name','alias','matched_by_name','manual')",
            name="ck_personal_attachment_match_type",
        ),
    )
    op.create_index("ix_personal_kg_attachments_owner_id", "personal_kg_attachments", ["owner_id"])
    op.create_index("ix_personal_kg_attachments_course_id", "personal_kg_attachments", ["course_id"])
    op.create_index("ix_personal_kg_attachments_material_graph_id", "personal_kg_attachments", ["material_graph_id"])
    op.create_index("ix_personal_kg_attachments_source_document_id", "personal_kg_attachments", ["source_document_id"])
    op.create_index(
        "ix_personal_attachments_owner_course", "personal_kg_attachments", ["owner_id", "course_id"]
    )
    op.create_index(
        "ix_personal_attachments_base_node", "personal_kg_attachments", ["base_graph_id", "base_node_uid"]
    )


def downgrade():
    op.drop_index("ix_personal_attachments_base_node", table_name="personal_kg_attachments")
    op.drop_index("ix_personal_attachments_owner_course", table_name="personal_kg_attachments")
    op.drop_index("ix_personal_kg_attachments_source_document_id", table_name="personal_kg_attachments")
    op.drop_index("ix_personal_kg_attachments_material_graph_id", table_name="personal_kg_attachments")
    op.drop_index("ix_personal_kg_attachments_course_id", table_name="personal_kg_attachments")
    op.drop_index("ix_personal_kg_attachments_owner_id", table_name="personal_kg_attachments")
    op.drop_table("personal_kg_attachments")

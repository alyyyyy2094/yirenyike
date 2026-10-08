"""document_chunks.embedding 调整为 vector(512)（BGE 轻量化 bge-small-zh-v1.5）

背景：003 迁移按原 BGE-M3（1024 维）建列；2026-10-05 嵌入服务轻量化切换为
bge-small-zh-v1.5（512 维，BGE_M3_DIM 已配置化），但列类型未随迁，写入即报
维度错误。当前 document_chunks 为空表，直接调整无数据转换。

Revision ID: 005
Revises: 004
Create Date: 2026-10-07
"""
from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None

_CREATE_HNSW = {
    "postgresql_using": "hnsw",
    "postgresql_with": {"m": 16, "ef_construction": 200},
    "postgresql_ops": {"embedding": "vector_cosine_ops"},
}


def upgrade() -> None:
    op.drop_index("idx_doc_chunks_embedding", table_name="document_chunks")
    op.execute("ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector(512)")
    op.create_index(
        "idx_doc_chunks_embedding", "document_chunks", ["embedding"], **_CREATE_HNSW
    )


def downgrade() -> None:
    # 要求表为空（512 维行数据与 1024 列不兼容）；数据可由补灌脚本重建
    op.drop_index("idx_doc_chunks_embedding", table_name="document_chunks")
    op.execute("ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector(1024)")
    op.create_index(
        "idx_doc_chunks_embedding", "document_chunks", ["embedding"], **_CREATE_HNSW
    )

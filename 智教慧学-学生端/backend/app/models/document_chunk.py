"""DocumentChunk 轻量 ORM 映射 — 供 backend 删除资料切片使用

document_chunks 由 ai 服务的 DocIngestion 写入（原始 SQL）；backend 侧只做
按资料删除（个人资料删除语义：删存档 + 删检索切片）。仅映射所需列，
embedding 等大列不映射，删除不会触碰。数据访问全程参数化构造。
"""
from sqlalchemy import BigInteger, Column, JSON, Text, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.core.ownership import OwnedResource


class DocumentChunkRow(OwnedResource, Base):
    __tablename__ = "document_chunks"

    id = Column(BigInteger, primary_key=True)
    kg_graph_id = Column(BigInteger, nullable=True, index=True)
    chunk_text = Column(Text, nullable=True)
    # 元数据（source/entities/chapter_path 等）；删除按 metadata->>'source' 对齐。
    # JSONB 在 SQLite 测试库回退普通 JSON（方言级 variant，PG 生产不受影响）
    chunk_metadata = Column("metadata", JSONB().with_variant(JSON(), "sqlite"), nullable=True)


async def delete_chunks_for_source(db: AsyncSession, kg_graph_id: int, source: str) -> int:
    """删除某基准图下指定来源（原始文件名）的全部检索切片

    与 ai DocIngestion 的 metadata.source 入库口径对齐（JSONB 路径参数化）。
    单篇笔记切片量级为百条内，逐行删除足够；返回删除行数。
    """
    rows = (
        await db.execute(
            select(DocumentChunkRow).where(
                DocumentChunkRow.kg_graph_id == kg_graph_id,
                DocumentChunkRow.chunk_metadata["source"].astext == source,
            )
        )
    ).scalars().all()
    for row in rows:
        await db.delete(row)
    return len(rows)

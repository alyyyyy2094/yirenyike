"""SourceDocument SQLAlchemy ORM 模型 — 合并资料的原文存档

让"合并进基准图的笔记"成为一等实体：原文可查看（前端"我的资料"）、
deep 问答可指定资料范围（检索按 filename 对齐 document_chunks.metadata.source）。
删除语义：删存档 + 删检索切片，已并入图谱的知识贡献不回抽。
"""
from sqlalchemy import BigInteger, Column, DateTime, String, Text, UniqueConstraint, func
from app.core.database import Base
from app.core.ownership import OwnedResource


class SourceDocument(OwnedResource, Base):
    __tablename__ = "source_documents"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    # 并入的目标基准图（kg_graphs.id）
    kg_graph_id = Column(BigInteger, nullable=False, index=True)
    # 原始文件名；与 document_chunks.metadata->>'source' 对齐，是指定问答的过滤键
    filename = Column(String(255), nullable=False)
    # 原文全文（文本类资料）；PDF/图片等二进制不存，NULL 表示不可在线预览
    content = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        # 同图同文件名视为同一份资料：重传刷新存档而非新增（与切片同源幂等对齐）
        UniqueConstraint("kg_graph_id", "filename", "owner_id", name="uq_source_doc_graph_filename_owner"),
    )

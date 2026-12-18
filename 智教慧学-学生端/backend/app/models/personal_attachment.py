"""个人资料概念到标准知识点的确认制挂接。"""
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    func,
)

from app.core.database import Base
from app.core.ownership import OwnedResource

_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class PersonalKgAttachment(OwnedResource, Base):
    __tablename__ = "personal_kg_attachments"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    course_id = Column(BigInteger, nullable=False, index=True)
    base_graph_id = Column(BigInteger, nullable=False)
    base_node_uid = Column(String(36), nullable=True)
    base_node_name = Column(String(255), nullable=False)
    material_graph_id = Column(BigInteger, nullable=False, index=True)
    source_document_id = Column(BigInteger, nullable=True, index=True)
    chunk_id = Column(String(64), nullable=True)
    entity_text = Column(String(255), nullable=False)
    quote = Column(Text, nullable=True)
    match_type = Column(String(32), nullable=False, default="exact_name")
    match_score = Column(Float, nullable=True)
    status = Column(String(16), nullable=False, default="suggested", server_default="suggested")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    confirmed_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('suggested','confirmed','rejected','stale')",
            name="ck_personal_attachment_status",
        ),
        CheckConstraint(
            "match_type IN ('uid','exact_name','alias','matched_by_name','manual')",
            name="ck_personal_attachment_match_type",
        ),
        Index("ix_personal_attachments_owner_course", "owner_id", "course_id"),
        Index("ix_personal_attachments_base_node", "base_graph_id", "base_node_uid"),
    )

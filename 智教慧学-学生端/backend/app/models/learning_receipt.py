"""原学习账本写入的幂等回执，保留当次结果供恢复。"""
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, JSON, String, func

from app.core.database import Base


class LearningReceipt(Base):
    __tablename__ = "learning_receipts"

    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True)
    request_id = Column(String(100), primary_key=True)
    kind = Column(String(24), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    result = Column(JSON, nullable=False)
    effects = Column(JSON, nullable=False)
    context = Column(JSON, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class LearningReviewExposure(Base):
    """独立于复习卡的曝光账本，删除卡片不能让旧题重新成为新题。"""
    __tablename__ = "learning_review_exposures"

    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True)
    resource_id = Column(String(64), ForeignKey("learning_resources.id"), primary_key=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

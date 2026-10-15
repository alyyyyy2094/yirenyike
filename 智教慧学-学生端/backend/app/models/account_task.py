"""异步任务归属注册；任务ID不可用作访问凭证。"""
from sqlalchemy import BigInteger, Column, DateTime, String, func
from app.core.database import Base


class AccountTask(Base):
    __tablename__ = 'account_tasks'
    kind = Column(String(24), primary_key=True)
    task_id = Column(String(128), primary_key=True)
    owner_id = Column(BigInteger, nullable=False, index=True)
    target_graph_id = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now())

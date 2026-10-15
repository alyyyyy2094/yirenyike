"""资源归属列；独立于认证依赖，避免模型导入循环。"""
from sqlalchemy import BigInteger, Boolean, Column


class OwnedResource:
    owner_id = Column(BigInteger, nullable=True, index=True)
    is_public = Column(Boolean, nullable=False, default=False, server_default='false')

"""KgGraph SQLAlchemy ORM 模型"""

from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, Integer, JSON, String, func

from app.core.database import Base
from app.core.ownership import OwnedResource

# SQLite（测试内存库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 生产不受影响
_PK_BIGINT = BigInteger().with_variant(Integer(), "sqlite")


class KgGraph(OwnedResource, Base):
    """知识图谱元数据表"""

    __tablename__ = "kg_graphs"

    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    graph_name = Column(String(128), nullable=False, unique=True)
    original_filename = Column(String(256), nullable=False)
    file_path = Column(String(512))
    course_id = Column(BigInteger, nullable=True, index=True)
    node_count = Column(Integer, default=0)
    edge_count = Column(Integer, default=0)
    chunk_count = Column(Integer, default=0)
    status = Column(String(20), default="pending")
    # 图谱分级（改善项 3）：base 基准图（合并目标、误删保护）/ material 资料图（可删可重建）
    scope = Column(String(16), nullable=False, default="material", server_default="material")
    # 构建质量报告（改善项 5）：构建完成回写 JSON（失败 chunk/剪枝/孤立点/章节覆盖率/耗时）
    quality_report = Column(JSON, nullable=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("scope IN ('base','material')", name="ck_kg_graph_scope"),
    )

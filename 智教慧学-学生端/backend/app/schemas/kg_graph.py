"""KgGraph Pydantic 校验模型"""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class KgGraphCreate(BaseModel):
    """创建图谱时的入参（内部使用）"""
    original_filename: str
    file_path: str
    graph_name: str
    course_id: int | None = None
    scope: str = "material"


class KgGraphScopeUpdate(BaseModel):
    """图谱分级标记修改（改善项 3）：base 基准图 / material 资料图"""
    scope: str


class KgGraphResponse(BaseModel):
    """返回给前端的图谱信息"""
    id: int
    graph_name: str
    original_filename: str
    course_id: int | None = None
    node_count: int
    edge_count: int
    chunk_count: int
    status: str
    scope: str = "material"
    is_public: bool = False
    quality_report: Optional[dict[str, Any]] = None
    created_at: datetime

    class Config:
        from_attributes = True

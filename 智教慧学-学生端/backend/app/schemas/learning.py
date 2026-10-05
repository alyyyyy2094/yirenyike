"""Learning Pydantic 请求/响应模型 — 掌握度"""
from datetime import datetime
from pydantic import BaseModel


class StudentCourseMasteryCreate(BaseModel):
    course_id: int
    course_degree: float


class StudentCourseMasteryResponse(BaseModel):
    stu_id: int
    course_id: int
    course_degree: float
    course_process: float | None = None
    updated_at: datetime
    class Config:
        from_attributes = True


class StudentKnowledgeMasteryCreate(BaseModel):
    course_id: int
    kg_node_name: str
    kg_degree: float


class StudentKnowledgeMasteryResponse(BaseModel):
    stu_id: int
    course_id: int
    kg_node_name: str
    kg_degree: float
    answered_count: int
    correct_count: int
    updated_at: datetime
    class Config:
        from_attributes = True


class MasteryBatchRequest(BaseModel):
    """批量掌握度查询请求：course_id 定位账本，node_names 过滤（不传=全部有记录节点）"""
    course_id: int
    node_names: list[str] | None = None


class MasteryBatchResponse(BaseModel):
    """批量掌握度查询响应：仅含**有做题记录**的节点——

    "未学过"（无记录）与"学过得 0 分"靠是否出现在 masteries 中区分，
    消费方（图谱染色灰档 / AI 读者画像）据此分级。
    """
    course_id: int
    masteries: dict[str, float]
    answered_counts: dict[str, int]

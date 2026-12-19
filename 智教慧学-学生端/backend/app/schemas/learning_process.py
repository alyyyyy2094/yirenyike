"""学习过程事件请求/响应模型（EP-1）。"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ProcessEventIn(BaseModel):
    event_type: str
    client_event_id: str
    occurred_at: datetime
    source_type: str
    source_id: Optional[str] = None
    course_id: Optional[int] = None
    kg_id: Optional[int] = None
    kg_node_uid: Optional[str] = None
    kg_node_name: Optional[str] = None
    payload: Optional[dict] = None


class ProcessEventBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[ProcessEventIn] = Field(min_length=1, max_length=50)


class ProcessEventBatchResponse(BaseModel):
    accepted: int
    ignored: int
    rejected: int


class ProcessSummaryResponse(BaseModel):
    course_id: Optional[int] = None
    total: int = 0
    by_event_type: dict[str, int] = Field(default_factory=dict)
    by_source_type: dict[str, int] = Field(default_factory=dict)
    last_event_at: Optional[datetime] = None

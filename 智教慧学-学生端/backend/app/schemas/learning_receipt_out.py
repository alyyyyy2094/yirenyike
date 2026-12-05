"""学习回执与复习自评卡的只读响应模型。

回执返回已保存的结果快照和效果状态；复习自评卡只返回回忆提示或已有参考，不写
评分或 SM-2 调度。参考内容保留为受控字典，兼容题目解析和卡片资料两种口径。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class LearningWriteReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    kind: str
    status: Literal["synced", "pending", "blocked"]
    effects: dict[str, str]
    reason: str | None = None


class LearningReceiptRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: dict[str, Any]
    receipt: LearningWriteReceipt


class ReviewStudyRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: int
    target_type: str
    prompt: str
    due_date: datetime
    stage: Literal["recall", "check", "reference_unavailable"]
    reference: dict[str, Any] | None = None

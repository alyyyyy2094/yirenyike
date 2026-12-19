"""写入回执公开字段。"""
from typing import Annotated, Literal

from fastapi import Header, HTTPException
from pydantic import BaseModel

ReceiptKey = Annotated[str | None, Header(alias="Idempotency-Key", min_length=8, max_length=100,
                                          pattern=r"^[a-zA-Z0-9._:-]+$")]


def require_write_receipt(request_id: str | None) -> str | None:
    """生产写入口默认必须带 Idempotency-Key；过渡开关只用于旧客户端。"""
    from app.core.config import settings
    if request_id is None and not settings.ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT:
        raise HTTPException(422, "缺少 Idempotency-Key；请使用稳定请求号重试，避免重复判分")
    return request_id
EffectStatus = Literal["success", "pending", "blocked", "not_applicable"]


class WriteReceiptOut(BaseModel):
    request_id: str
    kind: Literal["practice", "operation", "review_grade", "visual_review", "assistant", "assistant_probe"]
    status: Literal["synced", "pending", "blocked"]
    effects: dict[str, EffectStatus]
    reason: str | None = None

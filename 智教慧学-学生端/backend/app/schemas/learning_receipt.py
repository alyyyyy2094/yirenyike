"""写入回执公开字段。"""
from typing import Annotated, Literal

from fastapi import Header
from pydantic import BaseModel

ReceiptKey = Annotated[str | None, Header(alias="Idempotency-Key", min_length=8, max_length=100,
                                          pattern=r"^[a-zA-Z0-9._:-]+$")]
EffectStatus = Literal["success", "pending", "blocked", "not_applicable"]


class WriteReceiptOut(BaseModel):
    request_id: str
    kind: Literal["practice", "operation", "review_grade", "assistant", "assistant_probe"]
    status: Literal["synced", "pending", "blocked"]
    effects: dict[str, EffectStatus]
    reason: str | None = None

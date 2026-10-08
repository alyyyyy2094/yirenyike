"""引导练习请求；客户端状态仅用于交互，不是成绩证据。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator


class GuidedHistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class GuidedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: PositiveInt
    action: Literal["start", "attempt", "hint", "reveal", "confirm"]
    stage: Literal["guiding", "explained"] = "guiding"
    hint_level: int = Field(default=0, ge=0, le=3)
    attempt: str = Field(default="", max_length=2000)
    history: list[GuidedHistoryItem] = Field(default_factory=list, max_length=12)
    source_document_ids: list[PositiveInt] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "attempt" and not self.attempt.strip():
            raise ValueError("请先输入自己的尝试")
        if self.action != "attempt" and self.attempt:
            raise ValueError("只有attempt动作可传学生尝试")
        if self.action == "start" and (self.stage != "guiding" or self.hint_level or self.history):
            raise ValueError("start必须从空历史、零提示等级开始")
        if self.action in ("attempt", "hint") and self.stage != "guiding":
            raise ValueError("解析后请确认理解或开始新一轮")
        if self.action == "confirm" and self.stage != "explained":
            raise ValueError("请先查看解析再确认理解")
        return self

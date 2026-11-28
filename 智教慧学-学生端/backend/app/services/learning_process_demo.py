"""算法示意共用数据合同。只验证展示结构，不执行代码或判定算法结果。"""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


def text_field(length: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=length)


class ProcessLane(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    label: Annotated[str, text_field(24)]
    items: list[Annotated[str, text_field(48)]] = Field(max_length=14)
    highlight: list[Annotated[int, Field(ge=0)]] = Field(default_factory=list, max_length=14)

    @model_validator(mode="after")
    def valid_highlights(self):
        if any(index >= len(self.items) for index in self.highlight):
            raise ValueError("高亮位置超出当前状态")
        return self


class ProcessStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: Annotated[str, text_field(44)]
    detail: Annotated[str, text_field(260)]
    state: list[ProcessLane] = Field(default_factory=list, max_length=5)


class ProcessDemo(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: Annotated[str, text_field(84)]
    example: Annotated[str, text_field(280)]
    steps: list[ProcessStep] = Field(min_length=2, max_length=12)

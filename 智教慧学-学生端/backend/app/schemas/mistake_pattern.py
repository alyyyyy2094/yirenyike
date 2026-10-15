"""错题共性写入必须学生确认；图谱锚点由服务端核对（与卡点同纪律）。"""
from datetime import datetime
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Suggestion = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Evidence = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
NodeName = Annotated[str, StringConstraints(min_length=1, max_length=128)]
QuestionType = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class MistakePatternCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]                 # 确认制：AI 只出候选，学生确认后才落库
    description: Description                 # 共性误区
    suggestion: Suggestion = ""              # 补救动作
    evidence: Evidence = ""                  # 证据摘录（默认用当条错题统计摘要）
    question_type: QuestionType | None = None
    source: Literal["insight", "manual"] = "insight"
    kg_id: int | None = Field(default=None, gt=0)
    node_name: NodeName | None = None
    course_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="before")
    @classmethod
    def compatible_node_name(cls, value):
        if isinstance(value, dict) and "kg_node_name" in value:
            value = dict(value)
            name = value.pop("kg_node_name")
            if "node_name" in value and value["node_name"] != name:
                raise ValueError("两种名字字段必须一致")
            value["node_name"] = name
        return value

    @model_validator(mode="after")
    def paired_graph_node(self):
        if (self.kg_id is None) != (self.node_name is None):
            raise ValueError("kg_id与node_name必须同时提供或同时省略")
        return self


class MistakePatternPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: Description | None = None
    suggestion: Suggestion | None = None
    evidence: Evidence | None = None
    status: Literal["active", "resolved"] | None = None

    @model_validator(mode="after")
    def nonempty_patch(self):
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("至少提供一个修改字段，且不能为null")
        return self


class MistakePatternResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    course_id: int | None
    kg_id: int | None
    node_name: str | None
    kg_node_name: str | None
    kg_node_uid: str | None
    question_type: str | None
    description: str
    suggestion: str
    evidence: str
    source: Literal["insight", "manual"]
    status: Literal["active", "resolved"]
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class MistakePatternList(BaseModel):
    total: int
    items: list[MistakePatternResponse]

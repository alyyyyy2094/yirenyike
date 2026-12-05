"""示例目录、详情和随机示例的只读响应模型。

示例元数据稳定；图示/结构字段保留为结构化字典/列表，避免在契约层复制具体算法
图形协议。列表端点不返回预期答案。
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExampleSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    example_id: str
    title: str
    algorithm: str
    section_codes: list[str] = Field(default_factory=list)
    methods: list[str] = Field(default_factory=list)
    arguments: dict[str, Any] = Field(default_factory=dict)
    difficulty: str
    input_kind: str
    tags: list[str] = Field(default_factory=list)
    supports_practice: bool
    supports_demo: bool


class ExampleList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    examples: list[ExampleSummary] = Field(default_factory=list)
    count: int


class ExampleDetail(ExampleSummary):
    graph: dict[str, Any] | None = None
    diagram: dict[str, Any] | None = None
    nodes: list[Any] | None = None
    edges: list[Any] | None = None

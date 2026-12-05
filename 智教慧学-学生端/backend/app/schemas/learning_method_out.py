"""方法演示、评价目录、微知识点和诊断主题的只读目录模型。

目录端点只返回注册表/审核资源的结构化投影，不判定教学质量，也不写掌握度或
复习账本。方法步骤和图示保留为结构化字典，稳定目录项显式建模。
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MethodSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    section_code: str
    label: str
    diagram: str
    limitations: str


class MethodList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    methods: list[MethodSummary] = Field(default_factory=list)


class MethodDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    section_code: str
    label: str
    capability_id: str
    rule_id: str | None = None
    diagram_type: str
    limitations: str
    boundary_cases: list[str] = Field(default_factory=list)
    description: str
    summary: str
    steps: list[Any] = Field(default_factory=list)
    diagram: dict[str, Any] = Field(default_factory=dict)


class EvaluationMethod(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str
    label: str
    executor: str
    executor_version: str
    auto_judgement: str
    requires_manual_review: bool
    accepted_response: str
    boundaries: list[str] = Field(default_factory=list)


class EvaluationRubric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rubric_id: str
    section_code: str
    method: str
    mode: str
    min_matched: int
    note: str


class EvaluationCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    methods: list[EvaluationMethod] = Field(default_factory=list)
    rubrics: list[EvaluationRubric] = Field(default_factory=list)


class MicroTopicMisconception(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    claim: str


class MicroTopic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    section_code: str
    section_name: str
    capability_id: str
    method: str | None = None
    description: str
    misconceptions: list[MicroTopicMisconception] = Field(default_factory=list)
    can_teach: bool
    can_verify: bool
    verification_rule: str | None = None
    graph_links: list[dict[str, Any]] = Field(default_factory=list)


class MicroTopicDrill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    section_code: str
    verification_rule: str | None = None
    question_ids: list[str] = Field(default_factory=list)
    misconception_ids: list[str] = Field(default_factory=list)
    can_verify: bool
    basis: str


class MicroTopicCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topics: list[MicroTopic] = Field(default_factory=list)
    drills: list[MicroTopicDrill] = Field(default_factory=list)
    graph_link_status: str
    note: str


class DiagnosticTopic(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    section: str


class DiagnosticTopicList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topics: list[DiagnosticTopic] = Field(default_factory=list)

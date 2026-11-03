"""规划准备阶段的只读事实响应，不声明业务版本或资源教学准入。"""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class FactsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OwnedFacts(FactsModel):
    owner_id: int | None
    is_public: bool


class CourseFacts(OwnedFacts):
    course_id: int
    course_name: str
    kg_id: int | None


class GraphFacts(OwnedFacts):
    id: int
    status: str


class QuestionFacts(OwnedFacts):
    question_id: int
    course_id: int
    kg_id: int | None
    kg_node_uid: str | None


class MaterialFacts(OwnedFacts):
    id: int
    kg_graph_id: int
    content_available: bool


class ExerciseFacts(FactsModel):
    do_id: int
    question_id: int
    stu_id: int
    course_id: int | None
    assisted: bool | None


class HistoryFacts(FactsModel):
    student_id: int
    course_id: int
    coverage: Literal["submissions_only", "partial"]
    help_history_complete: Literal[False] = False
    records: list[ExerciseFacts]
    exposed_question_ids: list[int] = Field(default_factory=list)
    helped_question_ids: list[int] = Field(default_factory=list)


class PreferenceFacts(FactsModel):
    stu_id: int
    personalization: bool


class AgentFactsRows(FactsModel):
    based_on: None = None
    course: CourseFacts
    graph: GraphFacts
    preference: PreferenceFacts
    history: HistoryFacts
    binding: None = None
    questions: list[QuestionFacts]
    materials: list[MaterialFacts]
    metadata: list[dict] = Field(default_factory=list)


class ResourceBriefFacts(FactsModel):
    source_kind: Literal["question", "source_document"]
    source_id: int
    summary: str
    difficulty: int | None = None


class AgentFactsResponse(FactsModel):
    schema_version: Literal["learning-source.v0.1"] = "learning-source.v0.1"
    adoption_ready: Literal[False] = False
    rows: AgentFactsRows
    resource_briefs: list[ResourceBriefFacts]
    resource_page_limited: bool
    gaps: list[str]

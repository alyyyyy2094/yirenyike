"""后端既有字段的最小投影；不导入 ORM、连接数据库或携带答案与个人资料。"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Literal, TypeVar

from pydantic import Field, model_validator

from ..shared import Contract, Identifier, Mode, ProposalBasis

DatabaseId = Annotated[int, Field(ge=1, lt=2**63)]


class OwnedRow(Contract):
    owner_id: DatabaseId | None = None
    is_public: bool


class CourseRow(OwnedRow):
    course_id: DatabaseId
    course_name: str
    kg_id: DatabaseId | None = None


class GraphRow(OwnedRow):
    id: DatabaseId
    status: str


class QuestionRow(OwnedRow):
    question_id: DatabaseId
    course_id: DatabaseId
    kg_id: DatabaseId | None = None
    kg_node_uid: Identifier | None = None


class MaterialRow(OwnedRow):
    id: DatabaseId
    kg_graph_id: DatabaseId
    content_available: bool


class ExerciseRow(Contract):
    do_id: DatabaseId
    question_id: DatabaseId
    stu_id: DatabaseId
    course_id: DatabaseId | None = None
    assisted: bool | None = None


class PreferenceRow(Contract):
    stu_id: DatabaseId
    personalization: bool


Row = TypeVar("Row", bound=Contract)


def _value(row: object, name: str, default=None):
    return row.get(name, default) if isinstance(row, Mapping) else getattr(row, name, default)


def project_row(model: type[Row], row: object) -> Row:
    """仅提取声明字段，兼容 ORM 实例/查询映射；缺少必需字段时拒绝。"""
    missing = object()
    values = {}
    for name in model.model_fields:
        value = _value(row, name, missing)
        if value is not missing:
            values[name] = value
    return model.model_validate(values)


def project_material(row: object) -> MaterialRow:
    """正文只判定能否读取，不把资料正文复制到规划输入。"""
    content = _value(row, "content")
    return MaterialRow(
        id=_value(row, "id"), kg_graph_id=_value(row, "kg_graph_id"),
        owner_id=_value(row, "owner_id"), is_public=_value(row, "is_public"),
        content_available=isinstance(content, str) and bool(content.strip()),
    )


class HistoryRows(Contract):
    student_id: DatabaseId
    course_id: DatabaseId
    # complete 必须覆盖浏览/帮助等曝光，不能凭普通作答查询成功就声明完整。
    coverage: Literal["complete", "submissions_only", "partial", "unavailable"]
    help_history_complete: bool = False
    records: list[ExerciseRow] = Field(default_factory=list, max_length=1000)
    exposed_question_ids: list[DatabaseId] = Field(default_factory=list, max_length=1000)
    helped_question_ids: list[DatabaseId] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def check_records(self) -> HistoryRows:
        if len({item.do_id for item in self.records}) != len(self.records):
            raise ValueError("作答投影不能重复同一记录")
        if self.coverage == "unavailable" and (self.records or self.exposed_question_ids or self.helped_question_ids):
            raise ValueError("未取得历史时不能同时声明已有历史事实")
        return self


class ScopeBinding(Contract):
    """A 已核验的能力范围与当前图 UID；不以名字猜挂知识点。"""
    scope: Identifier
    kg_id: DatabaseId
    node_uids: list[Identifier] = Field(min_length=1, max_length=100)


class ResourceMetadata(Contract):
    """需由 A 补齐的资源准入元数据；没有值时不会用时间戳或默认值冒充。"""
    source_kind: Literal["question", "source_document"]
    source_id: DatabaseId
    scope: Identifier
    resource_version: Identifier | None = None
    reviewed: bool | None = None
    allowed_modes: list[Mode] | None = Field(default=None, max_length=3)
    tree_shape_id: Identifier | None = None
    estimated_minutes: Annotated[int, Field(ge=1, le=120)] | None = None


class BackendRows(Contract):
    # 缺少 A 的一致性版本时只能给缺口，不能从 TrustedContext 复制出伪版本。
    based_on: ProposalBasis | None = None
    course: CourseRow
    graph: GraphRow | None = None
    preference: PreferenceRow | None = None
    history: HistoryRows
    binding: ScopeBinding | None = None
    questions: list[QuestionRow] = Field(default_factory=list, max_length=100)
    materials: list[MaterialRow] = Field(default_factory=list, max_length=100)
    metadata: list[ResourceMetadata] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def check_unique_sources(self) -> BackendRows:
        if len(self.questions) + len(self.materials) > 100:
            raise ValueError("一次输入最多提供 100 项资源，不得静默截断")
        keys = [("question", item.question_id) for item in self.questions]
        keys += [("source_document", item.id) for item in self.materials]
        meta = [(item.source_kind, item.source_id) for item in self.metadata]
        if len(set(keys)) != len(keys) or len(set(meta)) != len(meta):
            raise ValueError("原始资源和准入元数据的引用必须分别唯一")
        if not set(meta).issubset(keys):
            raise ValueError("元数据必须关联本批实际读取的资源")
        return self


def resource_reference(kind: Literal["question", "source_document"], key: int) -> str:
    """B 内部可逆引用，不是新数据库主键或已冻结的跨服务 ID。"""
    return f"backend:{kind}:{key}"
